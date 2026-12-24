"""Turn a question such as 'top 5 products by profit in 2024' into a chart request, with no external AI."""
from __future__ import annotations

import datetime as dt
import re

import pandas as pd

from .charts import CATALOG
from .model import TIME_KINDS, dimensions, measure, words
from .query import default_grain, validate

_STOP = {"total", "average", "avg", "sum", "of", "count", "the", "value", "by", "per", "and", "a"}
_NUMBERS = {"three": 3, "five": 5, "ten": 10, "twenty": 20}
_MONTHS = "january february march april may june july august september october november december".split()
_ROLE_WORDS = {"revenue": r"\b(revenue|sales|turnover|income|sold|selling)\b", "profit": r"\b(profit(able|ability)?|loss(es)?|lose|loses|losing (money|cash))\b", "quantity": r"\b(units|quantity|volume)\b", "orders": r"\borders?\b"}


class NotUnderstood(ValueError):
    pass


def _stem(w: str) -> str:
    w = w.lower()
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and re.search(r"(ss|x|ch|sh)es$", w):
        return w[:-2]
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _tokens(text: str) -> list[str]:
    return [_stem(t) for t in re.findall(r"[^\W_]+", words(text))]


def _find(needle: list[str], hay: list[str]) -> int:
    n = len(needle)
    return next((i for i in range(len(hay) - n + 1) if hay[i:i + n] == needle), -1) if n else -1


def mentioned(text: str, model: dict) -> tuple[list[str], list[str]]:
    """Every measure and grouping named in a longer text, in the order they come up."""
    toks, low = _tokens(text), text.lower()
    ms, ds = [], []
    for m in model["measures"]:
        need = [t for t in _tokens(m["name"]) if t not in _STOP or m["kind"] == "ratio"]
        if m["kind"] in TIME_KINDS or m["id"] == "rows" or not need:
            continue
        if (i := _find(need, toks)) >= 0:
            ms.append((i, -len(need), m["id"]))
    for role, rx in _ROLE_WORDS.items():
        if model["roles"][role] and (hit := re.search(rx, low)):
            ms.append((len(_tokens(text[:hit.start()])), 0, model["roles"][role]))
    for d in dimensions(model):
        if (i := _find(_tokens(d["name"]), toks)) >= 0:
            ds.append((i, d["name"]))
    return list(dict.fromkeys(m for _, _, m in sorted(ms))), list(dict.fromkeys(d for _, d in sorted(ds)))


def _count(top) -> int:
    return int(_NUMBERS.get(top[1], top[1])) if top else 10


# Names people use that differ from ours. Everyday words only count next to "chart", "graph" or "as a".
_ALIASES = {"pie": "pie", "doughnut": "donut", "donut": "donut", "bar": "bar", "column": "column", "line": "line", "area": "area", "stacked bar": "stacked_bar", "stacked column": "stacked",
            "stacked": "stacked", "clustered column": "grouped", "grouped bar": "grouped", "clustered bar": "grouped", "ribbon": "bump", "bubble": "bubble", "radar": "radar", "spider": "radar",
            "network": "network", "tree": "tree", "stream": "stream", "step": "step", "slope": "slope", "rose": "rose", "strip": "strip", "calendar": "calendar", "bullet": "bullet",
            "funnel": "funnel", "gauge": "gauge", "map": "map", "table": "table", "combo": "combo", "scatter": "scatter", "timeline": "gantt", "radial": "radial", "word": "wordcloud"}
_DISTINCT = {r"tree ?map": "treemap", r"sun ?burst": "sunburst", r"sankey": "sankey", r"heat ?map": "heatmap", r"waterfall": "waterfall", r"box ?(and whisker )?plot": "boxplot", r"violin": "violin",
             r"histogram": "histogram", r"scatter ?plot": "scatter", r"pareto": "pareto", r"lollipop": "lollipop", r"dumbbell": "dumbbell", r"gantt": "gantt", r"candlestick": "candlestick", r"waffle": "waffle",
             r"mari?mekko|mekko": "marimekko", r"word ?cloud": "wordcloud", r"small multiples": "multiples", r"pivot( table)?|matrix": "matrix", r"chord": "chord", r"forecast|predict": "forecast",
             r"running total|cumulative": "cumulative", r"year on year|yoy": "yoy", r"correlation": "correlation", r"butterfly|tornado": "butterfly", r"world map": "map"}


def _chart_named(low: str) -> str | None:
    for rx, kind in _DISTINCT.items():
        if re.search(rf"\b({rx})s?\b", low):
            return kind
    for name in sorted(_ALIASES, key=len, reverse=True):
        if re.search(rf"\b{name}s? (chart|graph|plot|diagram)|\b(as|in) an? {name}\b", low):
            return _ALIASES[name]
    return None


def _as_chart(kind: str, df: pd.DataFrame, model: dict, q: dict, dim: str | None, second: str | None, grain: str | None) -> dict:
    """The chart asked for by name, with anything the question left out filled in."""
    from .dashboard import Picks

    spec, p = CATALOG[kind], Picks(df, model)
    why = p.missing(kind)
    if why:
        raise NotUnderstood(f"{spec['label']}: {why[0].lower() + why[1:]}.")
    kw: dict = {"sort": q["sort"], "top": q["top"]}
    if spec["n"][1] == 1 and not (spec["rows"] and measure(model, q["measures"][0])["kind"] not in ("sum", "avg")):
        kw["measures"] = q["measures"]
    elif not spec["rows"] and spec["n"][1] > 1:
        kw["measures"] = [*q["measures"], *(m for m in p.query(kind)["measures"] if m not in q["measures"])][: max(spec["n"][0], 1)]
    if spec["x"] == "time":
        kw["grain"] = grain or p.grain
        if spec["series"] and dim:
            kw["series"] = dim
    elif dim or grain:
        kw["grain"] = grain if spec["x"] == "any" else None
        kw["dimension"] = None if kw["grain"] else dim
        if spec["series"]:
            other = dim if kw["grain"] else second
            kw["series"] = other or next((f["name"] for f in p.small + p.dims if f["name"] != dim), None)
    try:
        return p.query(kind, **kw)
    except ValueError as e:
        raise NotUnderstood(str(e)) from None


def parse(question: str, df: pd.DataFrame, model: dict) -> tuple[dict, dict]:
    """Return (validated query, filters)."""
    text = question.strip()[:300]
    low = text.lower()
    toks = _tokens(text)
    filters: dict = {"values": {}, "from": None, "to": None}
    used: set[int] = set()

    # Values mentioned in the question become filters: "sales in North".
    for d in dimensions(model):
        if d["distinct"] > 5000:
            continue
        for v in df[d["name"]].cat.categories:
            vt = _tokens(str(v))
            if not vt or (len(vt) == 1 and (len(vt[0]) < 3 or vt[0] in _STOP)) or d.get("ordinal") and str(v).isdigit():
                continue
            i = _find(vt, toks)
            if i >= 0 and vt != _tokens(d["name"]) and not used & set(range(i, i + len(vt))):
                filters["values"].setdefault(d["name"], []).append(str(v))
                used |= set(range(i, i + len(vt)))

    # Grouping: a column name in the question, preferring one after "by", "per", "which" or "each".
    dim, best = None, 0.0
    also: list[tuple[int, str]] = []    # columns named in full after a joining word: "by region and category"
    for d in dimensions(model):
        dt_ = _tokens(d["name"])
        i = _find(dt_, toks)
        size = len(dt_)
        if i < 0 and len(dt_) > 1:
            i = _find(dt_[:1], toks) if dt_[0] not in _STOP else -1
            i = i if i >= 0 else _find(dt_[-1:], toks) if dt_[-1] not in {"name", "type"} | _STOP else -1
            size = 0.5
        if i < 0 or i in used:
            continue
        lead = toks[max(0, i - 2):i]
        score = size + (2 if {"by", "per", "which", "each", "what", "acros", "across"} & set(lead) else 0) + (0.5 if re.search(r"top|best|worst|bottom", low) else 0)
        if size >= 1 and {"by", "per", "and", "acros", "across", "each", "to", "v"} & set(toks[max(0, i - 1):i]):
            also.append((i, d["name"]))
        if score > best:
            dim, best = d["name"], score

    # Measure
    wants_avg = bool(re.search(r"\b(average|avg|mean|typical)\b", low))
    wants_count = bool(re.search(r"\b(how many|number of|count)\b", low))
    pool = [m for m in model["measures"] if m["kind"] not in TIME_KINDS]
    chosen, mbest = None, 0.0
    for m in pool:
        mt = [t for t in _tokens(m["name"]) if t not in _STOP]
        ct = [t for t in _tokens(m.get("column", "")) if t not in _STOP]
        hit = max(sum(t in toks for t in s) / len(s) + 0.1 * sum(t in toks for t in s) if s else 0 for s in (mt, ct))
        if m["id"] == "rows":
            hit = 0.4 if wants_count or "row" in toks else 0
        elif hit <= 0.5:
            continue
        hit += 0.5 if m["kind"] == "distinct" and wants_count else -0.3 if m["kind"] == "distinct" else 0
        hit += 0.3 if m["id"] == model["roles"]["margin"] and "margin" in toks else 0
        hit += 0.3 if wants_avg and (m["kind"] == "avg" or m["id"] == model["roles"]["aov"]) else 0
        if hit > mbest:
            chosen, mbest = m["id"], hit
    if not chosen or chosen == "rows":
        chosen = next((model["roles"][r] for r, rx in _ROLE_WORDS.items() if re.search(rx, low) and model["roles"][r]), chosen)

    # Time
    grain = None
    if model["date"]:
        if re.search(r"\b(daily|per day|by day|each day)\b", low):
            grain = "day"
        elif re.search(r"\b(monthly|per month|by month|each month|month over month|which month)\b", low):
            grain = "month"
        elif re.search(r"\b(yearly|annual|annually|per year|by year|each year|year over year|which year)\b", low):
            grain = "year"
        elif re.search(r"\b(trends?|over time|timeline|growth|history)\b", low):
            grain = default_grain(model)
        year = re.search(r"\b(19|20)\d{2}\b", low)
        last = pd.Timestamp(model["span"]["max"])
        y = int(year.group()) if year else last.year
        month = next((i + 1 for i, n in enumerate(_MONTHS) if re.search(rf"\b({n}|{n[:3]})\b", low) and (n != "may" or re.search(r"\bin may\b|\bmay \d", low))), None)
        lo = hi = None
        if month:
            lo = pd.Timestamp(y, month, 1)
            hi = lo + pd.offsets.MonthEnd(0)
        elif year:
            lo, hi = pd.Timestamp(y, 1, 1), pd.Timestamp(y, 12, 31)
        elif m := re.search(r"\blast (\d+) (day|month|year)s?\b", low):
            n = min(int(m[1]), 1000)
            hi = last
            lo = last - pd.DateOffset(**{m[2] + "s": n}) + pd.Timedelta(days=1)
        elif re.search(r"\blast month\b", low):
            lo = (last.to_period("M") - 1).to_timestamp()
            hi = lo + pd.offsets.MonthEnd(0)
        elif re.search(r"\b(this|latest|current) month\b", low):
            lo, hi = last.to_period("M").to_timestamp(), last
        elif re.search(r"\blast year\b", low):
            lo, hi = pd.Timestamp(last.year - 1, 1, 1), pd.Timestamp(last.year - 1, 12, 31)
        elif re.search(r"\b(this|latest|current) year\b", low):
            lo, hi = pd.Timestamp(last.year, 1, 1), last
        if lo is not None:
            filters["from"], filters["to"] = lo.date().isoformat(), hi.date().isoformat()

    if dim in filters["values"]:
        if len(filters["values"][dim]) == 1:
            dim = None
    elif not dim and not grain:
        dim = next((c for c, v in filters["values"].items() if len(v) > 1), None)
    if not chosen:
        if not (dim or grain or filters["values"] or re.search(r"\b(best|top|worst|highest|lowest)\b", low)):
            raise NotUnderstood("I couldn't match that to your columns. Try naming a measure and a grouping, for example "
                                f"\"{measure(model, model['roles']['primary'])['name']} by {(dimensions(model) or [{'name': 'month'}])[0]['name']}\".")
        chosen = model["roles"]["primary"]

    top = re.search(r"\b(?:top|bottom|best|worst|highest|lowest|first)\s+(\d+|three|five|ten|twenty)\b", low)
    asc = bool(re.search(r"\b(bottom|worst|lowest|least|weakest|smallest|loss(es)?|lose|loses|losing (money|cash))\b", low))
    second = next((n for _, n in sorted(also) if n != dim and n not in filters["values"]), None)
    q: dict = {"measures": [chosen], "sort": "asc" if asc else "desc"}
    kind = _chart_named(low)
    if kind:
        return _as_chart(kind, df, model, {**q, "top": _count(top)}, dim, second, grain), filters
    if grain and dim:
        q.update(chart="stacked", grain=grain, series=dim)
        if not measure(model, chosen)["additive"]:
            q.update(chart="line", series=None)
    elif grain:
        q.update(chart="line", grain=grain)
    elif dim and second:
        q.update(chart="stacked", dimension=dim, series=second, top=_count(top))
    elif dim:
        q.update(chart="bar", dimension=dim, top=_count(top))
    else:
        q.update(chart="kpi")
    return validate(model, q), filters


def describe(q: dict, filters: dict, model: dict) -> str:
    """Say back how the question was read, so a misreading is visible."""
    parts = [" and ".join(measure(model, m)["name"] for m in q["measures"]) or "Your data"]
    if q.get("dimension"):
        parts.append(f"by {q['dimension']}")
    if q.get("grain"):
        parts.append(f"by {q['grain']}")
    if q.get("series"):
        parts.append(f"split by {q['series']}")
    if q["chart"] not in ("kpi", "bar", "line", "stacked"):
        parts.append(f"as a {CATALOG[q['chart']]['label'].lower()} chart".replace("chart chart", "chart"))
    for c, v in filters["values"].items():
        parts.append(f"where {c} is {' or '.join(v[:5])}")
    if filters["from"]:
        d = lambda s: dt.date.fromisoformat(s).strftime("%d %b %Y").lstrip("0")  # noqa: E731
        parts.append(f"from {d(filters['from'])} to {d(filters['to'])}")
    return " ".join(parts)
