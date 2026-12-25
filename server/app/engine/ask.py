"""Turn a question such as 'top 5 products by profit in 2024' into a chart request, with no external AI."""
from __future__ import annotations

import datetime as dt
import re

import pandas as pd

from .charts import CATALOG
from .model import TIME_KINDS, all_fields, dimensions, explode, field, groupable, labels_of, measure, words, year_column
from .insights import fmt
from .situation import dated, read, row_nouns as nouns_of
from .wording import NOT as _NOT, NotUnderstood, limits, rephrase, stem as _stem, tokens as _tokens
from .query import apply_filters, default_grain, evaluate, matches, validate

_STOP = {"total", "average", "avg", "sum", "of", "count", "the", "value", "by", "per", "and", "a"}
_NUMBERS = {"three": 3, "five": 5, "ten": 10, "twenty": 20}
_MONTHS = "january february march april may june july august september october november december".split()
_ROLE_WORDS = {"revenue": r"\b(revenue|sales|turnover|income|sold|selling)\b", "profit": r"\b(profit(able|ability)?|loss(es)?|lose|loses|lost|losing (money|cash))\b", "quantity": r"\b(units|quantity|volume)\b", "orders": r"\borders?\b"}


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


# Words that carry no meaning of their own. Anything else must match the data, or the question is declined rather than half answered.
_FILLER = set(_tokens("""a an the and or of in on at for from to by per with within into as is are was were be been being am do does did done has have had having can could will would shall should
may might must i me my we us our ours you your they them their theirs it its he she his her this that these those there here what whats which booked book using anyone saw seen bill ever folk folks list everyone everybody send sends sent touch once who whom whose when where how much many
please show tell give list display find see get know want need like let look calculate compute chart graph plot table total totals sum overall altogether all every each any whole entire full
average avg mean typical typically usually number count amount amounts figure figures value values level data dataset file spreadsheet
top bottom best worst highest lowest high low largest smallest biggest big small most least more less greatest strongest weakest leading popular common busiest busy
sell sells selling sold make makes making made earn earns earned generate generates generated bring brings brought take takes took taken get gets got come comes came go goes went buy buys bought spend spends spent
pay pays paid cost costs do doing perform performs performed performing run runs contribute contributes contributed use uses used happen happened place placed
sale sales business company across between over during time so far ever different separate distinct unique individual various vs versus compare compared comparison against breakdown break broken split splitted down up grouped group
rank ranked ranking order ordered sort sorted trend trends timeline history not no also just only about around then than than out s t re ve ll
up single row rows record records whats hows but together combined collect collected taking takings receive received gave give given carry carried
included including everything based keep kept just exactly please quick roughly approximately say thanks hi hello pls plz if work worked made came went altogether both other someone people person"""))
_ROW_NOUNS = {"row", "record", "entry", "transaction", "sale", "purchase", "booking", "trip", "ride", "visit", "item", "line"}
_WHO = {"customer", "client", "user", "store", "shop", "employee", "agent", "person", "product", "patient", "member", "account", "driver", "rep", "company", "guest", "student"}
_PLAIN = {"used", "gb", "min", "time", "annual", "base", "issued", "taken", "monthly", "yearly", "gross", "net", "amount", "paid", "given"}
_GROUPERS = {"by", "per", "each", "acros", "across", "every"}
_BIG, _SMALL = r"\b(longest|largest|biggest|highest|maximum|max|greatest|most expensive)\b", r"\b(shortest|smallest|lowest|minimum|min|least expensive|cheapest)\b"
_MONTH_RX = "|".join(f"{n}|{n[:3]}" for n in _MONTHS) + "|sept"
_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "last": 4, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4}


def _month_no(name: str) -> int:
    return next(i + 1 for i, n in enumerate(_MONTHS) if n[:3] == name[:3])


def _periods_in(low: str, last: pd.Timestamp) -> list[dict]:
    """Every date, month, quarter or year named, in order, with where it sits in the text."""
    found: list[dict] = []

    def add(m, kind, year, make):
        if not any(m.start() < p["end"] and p["at"] < m.end() for p in found):
            found.append({"at": m.start(), "end": m.end(), "kind": kind, "year": int(year) if year else None, "make": make})

    day = lambda y, mo, d: (pd.Timestamp(y, mo, d),) * 2  # noqa: E731
    month = lambda y, mo: (pd.Timestamp(y, mo, 1), pd.Timestamp(y, mo, 1) + pd.offsets.MonthEnd(0))  # noqa: E731
    months_between = lambda a, b: (pd.Timestamp(a, 1, 1), pd.Timestamp(b, 12, 31))  # noqa: E731
    months = lambda y, a, b: (month(y, a)[0], month(y, b)[1])  # noqa: E731
    for m in re.finditer(r"\b((?:19|20)\d{2})-(\d{1,2})-(\d{1,2})\b", low):
        add(m, "day", m[1], lambda y, m=m: day(y, int(m[2]), int(m[3])))
    for m in re.finditer(r"\b(?:the )?((?:19|20)\d)0'?s\b", low):
        add(m, "decade", m[1] + "0", lambda y: months_between(y, y + 9))
    for m in re.finditer(rf"\b(?:the )?(?:week of )?({_MONTH_RX})\.? (\d{{1,2}})(?:st|nd|rd|th)?\s*(?:-|\u2013|to|through)\s*(\d{{1,2}})(?:st|nd|rd|th)?\b(?!-)(?:,? ((?:19|20)\d{{2}})\b)?", low):
        add(m, "span", m[4], lambda y, m=m: (pd.Timestamp(y, _month_no(m[1]), int(m[2])), pd.Timestamp(y, _month_no(m[1]), int(m[3]))))
    for m in re.finditer(r"\b(?:the )?(first|second|1st|2nd) half of ((?:19|20)\d{2})\b|\bh([12]) ((?:19|20)\d{2})\b", low):
        late = (m[1] or m[3]) in ("second", "2nd", "2")
        add(m, "span", m[2] or m[4], lambda y, late=late: months(y, 7 if late else 1, 12 if late else 6))
    for m in re.finditer(rf"\b({_MONTH_RX})\s*(?:-|\u2013|to|through)\s*({_MONTH_RX}) ((?:19|20)\d{{2}})\b", low):
        add(m, "span", m[3], lambda y, m=m: months(y, _month_no(m[1]), _month_no(m[2])))
    for m in re.finditer(rf"\b(?:the )?week of ({_MONTH_RX})\.? (\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? ((?:19|20)\d{{2}})\b)?", low):
        add(m, "week", m[3], lambda y, m=m: (pd.Timestamp(y, _month_no(m[1]), int(m[2])), pd.Timestamp(y, _month_no(m[1]), int(m[2])) + pd.Timedelta(days=6)))
    for m in re.finditer(rf"\b({_MONTH_RX})\.? (\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? ((?:19|20)\d{{2}})\b)?", low):
        add(m, "day", m[3], lambda y, m=m: day(y, _month_no(m[1]), int(m[2])))
    for m in re.finditer(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({_MONTH_RX})\b(?:,? ((?:19|20)\d{{2}})\b)?", low):
        add(m, "day", m[3], lambda y, m=m: day(y, _month_no(m[2]), int(m[1])))
    for m in re.finditer(rf"\b({_MONTH_RX})\b\.?(?:,?(?: of| in)? ((?:19|20)\d{{2}})\b)?", low):
        if m[1] != "may" or m[2] or re.search(r"\b(in|during|for|since|until|from|to|and|through) $", low[:m.start()]):
            add(m, "month", m[2], lambda y, m=m: month(y, _month_no(m[1])))
    for m in re.finditer(r"\bq([1-4])\b(?:,?(?: of| in)? ((?:19|20)\d{2})\b)?", low):
        add(m, "quarter", m[2], lambda y, m=m: months(y, int(m[1]) * 3 - 2, int(m[1]) * 3))
    for m in re.finditer(r"\b(first|second|third|fourth|last|1st|2nd|3rd|4th) (quarter|half)\b(?:,?(?: of| in)? ((?:19|20)\d{2})\b)?", low):
        if m[1] == "last" and not m[3]:
            continue
        size, k = (3, _ORDINALS[m[1]]) if m[2] == "quarter" else (6, 2 if m[1] == "last" else _ORDINALS[m[1]])
        if k * size <= 12:
            add(m, m[2], m[3], lambda y, k=k, size=size: months(y, (k - 1) * size + 1, k * size))
    for m in re.finditer(r"(?<![$€£₹\d.,])\b((?:19|20)\d{2})\b(?![.,]\d)", low):
        add(m, "year", m[1], lambda y: months(y, 1, 12))
    found.sort(key=lambda p: p["at"])
    for i, p in enumerate(found):
        later = next((x["year"] for x in found[i + 1:] if x["year"]), None) or next((x["year"] for x in reversed(found[:i]) if x["year"]), None)
        try:
            p["from"], p["to"] = p["make"](p["year"] or later or last.year)
        except ValueError:
            raise NotUnderstood("One of the dates in that question doesn't exist.") from None
    return found


def _spell_countries(text: str, df: pd.DataFrame, model: dict) -> str:
    """"US" and "UK" as the data writes them. In capitals only: "tell us" is not a country."""
    for rx, full, short in ((r"\bU\.?S\.?A\b\.?|\bU\.S\.|\bUS\b", "united states", ("us", "usa")), (r"\bU\.K\.|\bUK\b", "united kingdom", ("uk", "gb"))):
        if text.isupper() or not re.search(rx, text):
            continue
        named = next((str(v) for d in dimensions(model) if d["distinct"] <= 5000 for v in labels_of(df, model, d["name"])
                      if str(v).lower().replace(".", "") in short or str(v).lower().startswith(full)), None)
        text = re.sub(rx, named if named and len(named) > 3 else full.title().replace(" ", "") if not named else named, text)
    return text


def _join_split_words(toks: list[str], model: dict) -> list[str]:
    """"drop-off" and "picked up" for columns called dropoff and pickup."""
    names = {t for f in all_fields(model) for t in _tokens(f["name"])}
    out, i = [], 0
    while i < len(toks):
        if i + 1 < len(toks) and (hit := next((w + toks[i + 1] for w in (toks[i], re.sub(r"(p?ped|ed|ing)$", "", toks[i])) if w and w + toks[i + 1] in names), None)):
            out.append(hit)
            i += 2
        else:
            out.append(toks[i])
            i += 1
    return out


def _top_n(low: str):
    n = r"(\d+|three|five|ten|twenty)"
    if hit := re.search(rf"\b{n} (?:\w+ ){{1,3}}(?:with|that have|have|has) (?:the )?(?:longest|shortest|largest|highest|lowest|most|least|fewest|biggest|smallest|best|worst)\b", low):
        return hit
    if hit := re.search(rf"\b{n}\s+(?:most|least|longest|shortest|best|worst|highest|lowest|biggest|largest|smallest|cheapest|fewest|top)\b", low):
        return hit
    return re.search(rf"\b(?:top|bottom|best|worst|highest|lowest|first|biggest|largest|smallest)\s+{n}\b", low) or (
        re.search(rf"\b(?:which|what|the|our|show|list)\s+{n}\s+[a-z]", low) if re.search(r"\b(best|worst|most|least|fewest|highest|lowest|biggest|largest|smallest)\b", low) else None)


def _asks_amount(low: str) -> bool:
    """Whether the question asks for an amount, so a stray column word isn't its grouping."""
    return bool(re.search(r"\b(total|sum|average|avg|mean|how much|how many|number of)\b", low))


def _iso(lo, hi) -> dict:
    return {"from": lo.date().isoformat() if lo is not None else None, "to": hi.date().isoformat() if hi is not None else None}


def _span(f: dict) -> str:
    d = lambda s: dt.date.fromisoformat(s).strftime("%d %b %Y").lstrip("0")  # noqa: E731
    lo, hi = f.get("from"), f.get("to")
    if lo and hi and lo[4:] == "-01-01" and hi[4:] == "-12-31":
        return f"in {lo[:4]}" if lo[:4] == hi[:4] else f"from {lo[:4]} to {hi[:4]}"
    return f"on {d(lo)}" if lo and lo == hi else f"from {d(lo)} to {d(hi)}" if lo and hi else f"from {d(lo)}" if lo else f"up to {d(hi)}" if hi else ""


# Values that are also everyday words in a question, so they are never read as a filter on their own.
_NEVER_VALUES = set(_tokens("all any both each every other not none no yes and for from the with over under more less most least best worst top bottom total average"))


def _value_filters(low: str, toks: list[str], df: pd.DataFrame, model: dict, strict: bool, nouns: set[str] = frozenset()) -> tuple[dict, dict, set[int]]:
    """Values mentioned in the question: "sales in North", "profit without Tables". The longest match wins."""
    hits = []
    has = set(toks)
    amounts = {t for f in all_fields(model) if f["type"] in ("integer", "number") for t in _tokens(f["name"])}
    for d in groupable(model):
        if d["distinct"] > 30000 or d.get("derived") == "month":
            continue
        name = _tokens(d["name"])
        for v in labels_of(df, model, d["name"]):
            vt = _tokens(v)
            if not vt or vt[0] not in has:
                continue
            if d.get("label") and (len(vt) < 2 or all(t in _FILLER for t in vt)):
                continue        # a one-word title is too easily an ordinary word
            if strict and len(vt) == 1 and vt[0] in amounts and not {*_tokens(d["name"]), "tagged", "tag", "label", "with"} & has:
                continue        # "refunds in May" is the Refund column, not rows labelled refund
            if (len(vt) == 1 and (len(vt[0]) < 3 or vt[0] in _STOP or vt[0] in _NEVER_VALUES or (vt[0] in _FILLER and not re.search(rf"\b{re.escape(str(v).lower())}\b", low)))) or d.get("ordinal") and str(v).isdigit() or vt == name:
                continue
            i = _find(vt, toks)
            if i >= 0 and len(vt) == 1 and vt[0] in nouns and not set(name) & set(toks[max(0, i - 1):i + 2]):
                continue        # "people" are the rows here, unless it says "People department"
            if i >= 0:
                hits.append((len(vt), i, d["name"], str(v)))
    hits.sort(key=lambda h: (-h[0], h[1]))
    keep, drop, used, chosen, unsure = {}, {}, set(), [], []
    while hits:
        size, i, _, _ = hits[0]
        spot = set(range(i, i + size))
        same = [h for h in hits if h[0] == size and h[1] == i]
        hits = [h for h in hits if not spot & set(range(h[1], h[1] + h[0]))]
        if spot & used:
            continue
        columns = list(dict.fromkeys(h[2] for h in same))
        if len(columns) > 1:
            columns = _by_direction(columns, toks, i, size) or _closest(columns, [t for n, t in enumerate(toks) if n not in spot])
        used |= spot
        if len(columns) > 1 and strict:
            unsure.append((i, columns, same))
            continue
        chosen.append((i, columns[0], [v for _, _, c, v in same if c == columns[0]]))
    for i, columns, same in unsure:
        # Names listed together belong to one column, and a name found mostly in one column is read as that one.
        fits = [c for c in columns if any(c == x for _, x, _ in chosen)] or [c for c in columns if len(unsure) > 1 and all(c in cs for _, cs, _ in unsure)]
        if len(fits) != 1:
            rows = {c: int(matches(df, model, c, [v for _, _, x, v in same if x == c]).sum()) for c in columns}
            first, *rest = sorted(rows, key=rows.get, reverse=True)
            fits = [first] if rows[first] >= 3 * rows[rest[0]] else []
        if not fits:
            raise NotUnderstood(f"'{same[0][3]}' appears in both {columns[0]} and {columns[1]}. Say which one you mean, for example \"{columns[0]} {same[0][3]}\".")
        chosen.append((i, fits[0], [v for _, _, c, v in same if c == fits[0]]))
    for i, c, vals in sorted(chosen):
        (drop if _negated(toks, i, used) else keep).setdefault(c, []).extend(vals)
    return keep, drop, used


_START, _END = {"pickup", "origin", "from", "start", "source", "departure", "sender", "home"}, {"dropoff", "destination", "to", "end", "arrival", "delivery", "receiver", "away"}


def _by_direction(columns: list[str], toks: list[str], i: int, size: int) -> list[str]:
    """"from Manhattan to Brooklyn" and "started in Queens": which end of a trip a place belongs to."""
    near = toks[max(0, i - 3):i]
    lead = next((t for t in reversed(near) if t in {"from", "leaving", "started", "starting", "start", "to", "into", "ended", "ending", "end", "arriving", "going", "went", "outside"}), None)
    if lead == "outside":
        lead = next((t for t in reversed(toks[max(0, i - 5):i]) if t.startswith(("start", "end"))), None)
    return _of_side(columns, lead)


def _of_side(columns, lead) -> list[str]:
    side = _START if lead in {"from", "leaving", "started", "starting", "start"} else _END if lead in {"to", "into", "ended", "ending", "end", "arriving", "going", "went"} else set()
    return [c for c in columns if side & set(_tokens(c))][:1]


def _closest(columns: list[str], toks: list[str]) -> list[str]:
    """Of several columns that fit, the ones the question's other words point to: "picked up" points to Pickup Zone."""
    def near(c):
        return sum(any(t == n or (len(t) > 3 and len(n) > 3 and t[:4] == n[:4]) for t in toks) for n in _tokens(c))
    # "films by Coppola" are the ones they directed or wrote, not acted in
    made = [c for c in columns if set(_tokens(c)) & {"director", "author", "artist"}]
    if made and not {"written", "wrote", "writer", "creator", "created"} & set(toks):
        columns = [c for c in columns if not set(_tokens(c)) & {"creator", "writer"}]
    if "by" in toks and len(made) == 1 and not any(near(c) for c in columns):
        return made
    best = max(near(c) for c in columns)
    return [c for c in columns if near(c) == best]


def _negated(toks: list[str], i: int, used: set[int]) -> bool:
    for j in range(i - 1, max(-1, i - 9), -1):
        if toks[j] in _NOT | {"outside"} or (toks[j] == "than" and j and toks[j - 1] == "other") or (toks[j] == "from" and j and toks[j - 1] == "apart"):
            return True
        if j not in used and toks[j] not in {"and", "or", "the", "in", "from", "for", "of", "any", "including", "either", "by", "ha", "is", "wa", "are", "were", "that", "thing", "one", "started", "ended"} | _ROW_NOUNS:
            return False
    return False


def parse(question: str, df: pd.DataFrame, model: dict, strict: bool = True) -> tuple[dict, dict]:
    """Return (validated query, filters)."""
    return interpret(question, df, model, strict)[:2]


def _hide_names(low: str, model: dict, kept: dict) -> str:
    """"Monthly price" and "logins last 30 days" name columns, so they don't ask for months or the last 30 days."""
    hide = [re.sub(r"\s*\(.*", "", words(f["name"])) for f in model["fields"] if re.search(r"\b(?:monthly|annual|yearly|weekly|daily|quarterly|last)\b", words(f["name"]), re.I)]
    hide += [v for vals in kept.values() for v in vals if re.fullmatch(r"monthly|annual|yearly|weekly|daily|quarterly", v, re.I)]
    for name in hide:
        low = re.sub(rf"\b{re.escape(name.lower())}\b", lambda m: "x" * len(m[0]), low)
    return low


def _in_unit(span: dict, unit: str | None) -> dict:
    """Asked for days when the column is in hours, and the other way round."""
    if not unit or unit == {"min": "minute", "hr": "hour", "day": "day"}[span["unit"]]:
        return {}
    sizes = {"minute": 1, "min": 1, "hour": 60, "hr": 60, "day": 1440, "week": 10080}
    return {"kind": "unit", "times": sizes[span["unit"]] / sizes[unit], "unit": unit}


def _edge(df: pd.DataFrame, model: dict, filters: dict, edge: tuple[str, str], title: str | None) -> tuple[dict, dict, dict]:
    """"Our longest-serving employee" is whoever has the earliest start date."""
    column, end = edge
    d = apply_filters(df, model, filters)[column].dropna() if title else []
    if not len(d):
        raise NotUnderstood(_hint(model))
    day = (d.min() if end == "min" else d.max()).normalize()
    filters = {**filters, "date": column if column != model["date"] else None, **_iso(day, day)}
    return validate(model, {"chart": "bar", "measures": ["rows"], "dimension": title, "sort": "desc", "top": 25}), filters, {"kind": "edge", "column": column, "day": day.date().isoformat()}


def _people(model: dict) -> str | None:
    """The one column that names who did it."""
    hits = [f["name"] for f in dimensions(model) if re.search(r"\b(agent|handled by|assigned to|sales ?person|sales ?rep|rep|employee|driver|owner|staff)\b", words(f["name"]), re.I)]
    return hits[0] if len(hits) == 1 else None


def _measure_named(toks: list[str], model: dict) -> str | None:
    """The measure whose column these words name."""
    pool = [m for m in model["measures"] if m["kind"] in ("sum", "avg")]
    hit = next((m["id"] for m in sorted(pool, key=lambda m: -len(_tokens(m["column"]))) if _find(_tokens(m["column"]), toks) >= 0), None)
    core = [m["id"] for m in pool if (c := set(_tokens(m["column"])) - _STOP - _PLAIN) and c <= set(toks)]
    hit = hit or (core[0] if len(core) == 1 else None)
    text = " ".join(toks)
    return hit or next((model["roles"][r] for r, rx in _ROLE_WORDS.items() if model["roles"][r] and (re.search(rx, text) or re.search(rx, text + "s"))), None)


def _known_rates(text: str, model: dict) -> tuple[str, str | None]:
    """Cost per click, click-through rate, conversion rate and return on ad spend, when the file has both parts."""
    if any(re.search(r"\b(ctr|cpc|cpa|roas|rate|per click|return)\b", words(f["name"]), re.I) and f["role"] == "measure" for f in model["fields"]):
        return text, None        # the file has its own column for one of these: don't guess between them
    amounts = [f["name"] for f in model["fields"] if f["role"] == "measure" and f.get("agg") == "sum"]
    col = lambda rx: (lambda hits: hits[0] if len(hits) == 1 else None)([c for c in amounts if re.fullmatch(rx, re.sub(r"\s*\(.*", "", words(c)).lower())])  # noqa: E731
    spend, clicks, shown = col(r"(?:ad |media |total )?(?:spend|cost)"), col(r"(?:link )?clicks"), col(r"impressions|views")
    won, money = col(r"(?:total )?conversions"), col(r"(?:total )?revenue")
    for rx, a, b in ((r"(?:cost|spend) per clicks?|\bcpc", spend, clicks), (r"click[- ]?through[- ]rates?|\bctr", clicks, shown), (r"(?:cost|spend) per (?:conversion|acquisition)s?|\bcpa", spend, won),
                     (r"conversion rates?(?: from clicks)?", won, clicks), (r"return on (?:ad(?:vertising)? )?spend|\broas", money, spend)):
        if (m := re.search(rf"\b(?:average |overall )?(?:{rx})\b", text, re.I)) and a and b:
            text = f"{text[:m.start()]} {text[m.end():]}"
            # "(clicks divided by impressions)" says the same again
            return re.sub(r"\([^)]*(?:divided|/)[^)]*\)", " ", text), f"per:sum:{a}|sum:{b}"
    return text, None


def _ratio_named(text: str, model: dict, row_nouns: set[str]) -> tuple[str, str | None]:
    """"tips as a share of fares", "average sales per customer". Returns the text without it, and the ratio."""
    if (m := re.search(r"\b(\w+) divided by (?:the )?(?:number|count|amount) of (\w+)(?: (?:of|for|in) that \w+)?", text, re.I)) and _stem(m[2]) in row_nouns and (a := _measure_named(_tokens(m[1]), model)):
        return f"{text[:m.start()]} {text[m.end():]}", f"per:sum:{measure(model, a)['column']}|rows"
    known, found = _known_rates(text, model)
    if found:
        return known, found
    if m := re.search(r"\b(\w+(?: \w+)?) as (?:an? )?(?:share|percentage|percent|%|proportion|fraction|part) of (?:the |total |all )*(\w+(?: \w+)?)", text, re.I) or re.search(r"\bratio of (\w+(?: \w+)?) to (\w+(?: \w+)?)", text, re.I):
        a = _measure_named(_tokens(m[1])[-1:], model) or _measure_named(_tokens(m[1]), model)
        b = _measure_named(_tokens(m[2])[:1], model) or _measure_named(_tokens(m[2]), model)
        if not b and (m3 := re.match(r" (\w+)", text[m.end():])):       # "of total base salaries"
            b = _measure_named(_tokens(f"{m[2]} {m3[1]}"), model)
        if a and b and a != b:
            a, b = (f"sum:{measure(model, x)['column']}" if x.startswith("avg:") else x for x in (a, b))
            rest = " ".join(m[2].split()[1:])
            return f"{text[:m.start()]} {rest} {text[m.end():]}", f"per:{a}|{b}"
    if (m := re.search(r"\b(?:average|avg|mean|how much|what(?:'s| is| was))\b(.*?)\b(?:per|for each|for every)\s+(\w+)\b(?! by\b)", text, re.I)) and not re.search(r"\bby\b", m[1]):
        toks, unit = _tokens(m[1]), _tokens(m[2])
        a = _measure_named(toks, model)
        under = next((x["id"] for x in model["measures"] if x["kind"] == "distinct" and _tokens(x["name"])[:-1] == unit), None) or ("rows" if unit[0] in row_nouns else None)
        if not under and re.search(r"\bper\b", m[0], re.I) and unit[0] in _WHO:      # "average sales per customer" divides by customers; "per region" lists the regions
            under = next((f"distinct:{f['name']}" for f in groupable(model) if [t for t in _tokens(f["name"]) if t not in ("name", "id")] == unit and not f.get("list")), None)
        if a and under and measure(model, a)["kind"] == "sum":
            aov = model["roles"]["aov"]
            same = aov and (measure(model, aov)["num"], measure(model, aov)["den"]) == (a, under)
            name = _tokens(measure(model, a)["column"]) if measure(model, a).get("column") else []
            kept = " ".join(w for w in m[1].split() if _stem(w) not in name)
            return f"{text[:m.start()]} {kept} {text[m.end():]}", aov if same else f"avg:{measure(model, a)['column']}" if under == "rows" else f"per:{a}|{under}"
    return text, None


def _other_measures(toks: list[str], known: set[int], m: dict, model: dict) -> list[str]:
    """More figures named in the same question: "sales and profit by region"."""
    free = [t if i not in known else "" for i, t in enumerate(toks)]
    mine = set(_tokens(m["name"])) | set(_tokens(m.get("column", "")))
    out = []
    for x in model["measures"]:
        if x["kind"] not in ("sum", "avg") or x["id"] == m["id"]:
            continue
        name = _tokens(x["column"])
        if _find(name, free) >= 0 and not set(name) <= mine:
            out.append(x["id"])
    for r, rx in _ROLE_WORDS.items():
        i = model["roles"][r]
        if i and i != m["id"] and i not in out and any(t and t not in mine and (re.search(rx, t) or re.search(rx, t + "s")) for t in free) and r != "revenue":
            out.append(i)
    return out[:3]


def found_measure(toks: list[str], per: str, used: set[int]) -> bool:
    """Whether anything is asked for beyond the orders or customers a limit is about."""
    about = set(_tokens(per)) | _FILLER | _ROW_NOUNS
    asks = {"average", "avg", "mean", "much", "top", "best", "worst", "highest", "lowest", "most", "least", "total", "typical", "sale", "sales", "spend", "cost", "percent", "percentage", "share"}
    return any(t in asks or t not in about for i, t in enumerate(toks) if i not in used)


def interpret(question: str, df: pd.DataFrame, model: dict, strict: bool = True, called: str = "") -> tuple[dict, dict, dict]:
    """Read the whole question. If that fails only because of a remark after it, read it without the remark."""
    try:
        return _interpret(question, df, model, strict, called)
    except NotUnderstood:
        first, _, rest = question.strip().partition(next((x for x in ("? ", ". ", ": ") if x in question), "? "))
        said = set(_tokens(rest))
        ours = {t for f in all_fields(model) for t in _tokens(f["name"])} | _NOT | {t for f in groupable(model) if f["distinct"] <= 2000 for v in labels_of(df, model, f["name"]) for t in _tokens(v)}
        said -= set(_tokens(first)) | _ROW_NOUNS        # "An order can have several lines." adds nothing new
        # A remark that brings in other data, a number or something to leave out is part of the question.
        if not rest or "?" in rest or said & ours or re.search(r"\d", rest):
            raise
        return _interpret(first, df, model, strict, called)


def _interpret(question: str, df: pd.DataFrame, model: dict, strict: bool = True, called: str = "") -> tuple[dict, dict, dict]:
    """Return (validated query, filters, what else to work out for the written answer).

    With strict on, a question with a word that matches nothing in the data is declined: half an answer looks just like a right one.
    """
    text = re.sub(r"[\u2018\u2019]", "'", question.strip()[:300])
    text = _spell_countries(text, df, model)
    nouns = nouns_of(df, model)
    text, about = read(text, df, model, nouns) if strict else (text, {"values": {}, "blank": [], "date": None})
    base_model, model = model, dated(model, about["date"], df)
    everyday = _FILLER | _NOT | _ROW_NOUNS | nouns | {_stem(m) for m in _MONTHS} | {n[:3] for n in _MONTHS}
    text = rephrase(text, df, model, called, everyday - {"cost", "date", "day"} if strict else set(everyday))
    row_nouns = _ROW_NOUNS | nouns | {t for t in _tokens(called) if len(t) > 3 and t not in _FILLER and not t.isdigit()} - {t for f in model["fields"] for t in _tokens(f["name"]) if t not in nouns}
    text, found_limits = limits(text, df, model, strict, row_nouns)
    for c, vals in about["values"].items():
        found_limits["values"].setdefault(c, []).extend(vals)
    text, ratio = _ratio_named(text, model, row_nouns)
    low = text.lower()
    toks = _join_split_words(_tokens(text), model)
    has = set(toks)
    kept, dropped, used = _value_filters(low, toks, df, model, strict, nouns)
    where, groups = found_limits["where"], found_limits["groups"]
    for part, into in (("values", kept), ("exclude", dropped)):
        for c, vals in found_limits[part].items():
            into.setdefault(c, []).extend(vals)
    filters: dict = {"values": kept, "exclude": dropped, "where": where, "groups": groups, "blank": about["blank"] + found_limits["blank"], "date": about["date"], "all": {}, "from": None, "to": None}
    if re.search(r"\bboth\b|\b(?:knows?|speaks?|has|have|having|with|tagged|labell?ed)\b(?: \w+){1,3} and\b", low):      # "tagged with both refund and escalated"
        for c in [c for c, v in kept.items() if len(v) > 1 and field(model, c).get("list")]:
            filters["all"][c] = kept.pop(c)
    if strict and not dropped and not about["blank"] and not any(w["op"] == "<>" for w in where) and has & (_NOT - {"not", "minus"}):
        raise NotUnderstood("I couldn't tell what to leave out. Name it as it's written in your data.")
    known = set(used)       # positions of words that were understood
    if dropped:
        known |= {i for i, t in enumerate(toks) if t in _NOT | {"other", "apart", "outside"}}

    # "How many customers" counts customers; it doesn't list them.
    wants_count = bool(re.search(r"\b(how many|number of|count of)\b", low))
    noun = None
    if wants_count:
        at = next(i for i in range(len(toks)) if toks[i:i + 2] in (["how", "many"], ["number", "of"], ["count", "of"])) + 2
        while at < len(toks) and toks[at] in {"different", "separate", "distinct", "unique", "individual", "total", "of", "the", "our", "my"}:
            at += 1
        noun = at if at < len(toks) and at not in used else None
        while noun is None and at in used:      # "how many follow-up visits" is about visits
            at += 1
            if at < len(toks) and at not in used and toks[at] in row_nouns:
                noun = at
        if noun is None and at in used:         # "how many comedies" counts rows
            wants_count = True

    # Grouping: a column name in the question, preferring one after "by", "per", "which" or "each".
    found: list[tuple[float, int, str, set[int]]] = []
    also: list[tuple[int, str]] = []    # columns named in full after a joining word: "by region and category"
    counted = None
    for d in groupable(model):
        dt_ = _tokens(d["name"])
        if d.get("derived") and _find(dt_, toks) < 0:
            continue
        if strict and set(dt_) - {"name", "full"} <= nouns and not re.search(rf"\bwho\b|\b(?:by|per|each|which)\s+(?:{'|'.join(nouns)})|{_BIG}|{_SMALL}|\b(?:best|worst|top|most|least)\b", low):
            continue            # "joiners" are counted, not listed by name
        if len(dt_) == 1 and dt_[0] in {"month", "year", "day", "date"} and model["date"]:
            continue
        i, size, spot = _find(dt_, toks), float(len(dt_)), set()
        if i >= 0:
            spot = set(range(i, i + len(dt_)))
        elif len(dt_) > 1:
            size = 0.5
            i = _find(dt_[:1], toks) if dt_[0] not in _STOP else -1
            i = i if i >= 0 else _find(dt_[-1:], toks) if dt_[-1] not in {"name", "type"} | _STOP else -1
            if model["date"] and i >= 0 and toks[i] in {"month", "year", "day", "date"}:
                continue
            spot = {i}
            # Part of a name is enough after "by" or "which". Elsewhere "rides picked up in Queens" isn't about pickup zones.
            if strict and i >= 0 and (_tokens(model["date"] or "") == [toks[i]] or ((kept or where or _asks_amount(low)) and not {"by", "per", "which", "each", "what", "acros", "across", "every", "who", "and", "for"} & set(toks[max(0, i - 3):i])
                                                                                      and not _top_n(low) and not re.search(rf"{_BIG}|{_SMALL}|\b(best|worst|top|most|least|fewest)\b", low))):
                continue
            if strict and "for" in toks[max(0, i - 1):i] and not _top_n(low):
                continue
        if i < 0 or (size >= 1 and spot & used and not spot - used) or (size < 1 and i in used):
            continue
        if noun is not None and i == noun and not {"by", "per", "each", "which"} & set(toks[max(0, i - 1):i]):
            counted = counted or d["name"]
            known |= spot
            continue
        lead = toks[max(0, i - 2):i]
        score = size + (2 if {"by", "per", "which", "each", "what", "acros", "across"} & set(lead) else 0) + (0.5 if re.search(r"top|best|worst|bottom|biggest|largest", low) else 0)
        if size >= 1 and {"by", "per", "and", "acros", "across", "each", "to", "v"} & set(toks[max(0, i - 1):i]):
            also.append((i, d["name"]))
        found.append((score, i, d["name"], spot))
    dim = None
    if found:
        best = max(f[0] for f in found)
        tied = [f for f in found if f[0] == best]
        names = [f[2] for f in tied]
        if len(tied) > 1 and len({f[1] for f in tied}) == 1 and best % 1 == 0.5:
            names = _closest(names, [t for n, t in enumerate(toks) if n != tied[0][1]])
            if len(names) > 1 and strict and toks[tied[0][1]] == _tokens(names[0])[-1]:
                raise NotUnderstood(f"That could mean {names[0]} or {names[1]}. Say which one.")
        dim = names[0]
        for f in found:
            if f[2] == dim or f[2] in {n for _, n in also}:
                known |= f[3]
    known |= {i for i, t in enumerate(toks) if t in {"type", "kind", "method", "name"} and i - 1 in known}
    if any(set(_tokens(c)) & (_START | _END) for c in [*kept, *dropped]):
        known |= {i for i, t in enumerate(toks) if t in {"started", "starting", "start", "ended", "ending", "end", "leaving", "arriving"}}
    if dim in filters["all"]:
        dim = None
    superlative = bool(_top_n(low) or re.search(rf"{_BIG}|{_SMALL}|\b(best|worst|top|most|least|fewest)\b", low))
    title = next((f["name"] for f in groupable(model) if set(_tokens(f["name"])) & ({"name", "title"} | row_nouns) and f["distinct"] >= 0.8 * len(df)), None)
    if (not dim or dim in kept) and title and superlative and (has & (row_nouns | {"title", "name", "one"}) or "earner" in question.lower()) and not re.search(r"\b(year|month|day|week|quarter)\b", low):
        dim = title         # "the longest movie" asks which one
    relative = re.search(rf"\b(?:{'|'.join(map(re.escape, row_nouns | _WHO))})s? who\b", low)      # "customers who left"
    if strict and "who" in has and not relative and not dim and not kept:
        dim = _people(model) or (title if superlative else None)
        if not dim:
            raise NotUnderstood("I couldn't find a column with people's names that fits that question.")

    # Measure. Words that belong to the grouping don't count: "profit by discount band" is about profit.
    wants_avg = bool(re.search(r"\b(average|avg|mean|typical|typically)\b", low))
    dim_full = next((f[3] for f in found if f[2] == dim and f[0] >= 1 and len(f[3]) == len(_tokens(dim))), set()) if dim else set()
    free = [t for i, t in enumerate(toks) if i not in used | dim_full]
    pool = [m for m in model["measures"] if m["kind"] not in TIME_KINDS]
    pool += [measure(model, f"avg:{f['name']}") for f in model.get("derived", []) if f["role"] == "measure"]
    chosen, mbest = None, 0.0
    for m in pool:
        mt = [t for t in _tokens(m["name"]) if t not in _STOP]
        ct = [t for t in _tokens(m.get("column", "")) if t not in _STOP]
        hit = max(sum(t in free for t in s) / len(s) + 0.1 * sum(t in free for t in s) if s else 0 for s in (mt, ct))
        if m["id"] == "rows":
            hit = 0.4 if wants_count or "row" in free else 0
        elif strict and m["id"] == model["roles"]["aov"] and not wants_avg and not {"value", "size", "worth"} & has:
            continue            # "orders on weekends" is how many, not what they were worth
        elif (hit <= 0.5 and not (core := set(ct) - _PLAIN) <= set(free) or hit <= 0.5 and not core) or (strict and m["kind"] == "ratio" and "margin" not in free and not (wants_avg and m["id"] == model["roles"]["aov"]) and not all(t in free for t in mt)):
            continue
        hit += 0.5 if ct != _tokens(m.get("column", "")) and _find(_tokens(m.get("column", "")), free) >= 0 else 0        # Rating Count, not Rating Value
        hit += 0.5 if m["kind"] == "distinct" and wants_count else -0.3 if m["kind"] == "distinct" else 0
        hit += 0.3 if m["id"] == model["roles"]["margin"] and "margin" in free else 0
        hit += 0.3 if wants_avg and (m["kind"] == "avg" or m["id"] == model["roles"]["aov"]) else 0
        if hit > mbest:
            chosen, mbest = m["id"], hit
    role = None
    if not chosen or chosen == "rows":
        # "sold the fewest units" is about units, although "sold" alone means sales
        order = sorted(_ROLE_WORDS, key=lambda r: r != "quantity") if re.search(r"\b(units|quantity)\b", low) and not re.search(r"\b(sales|revenue|turnover|profit\w*)\b", low) else list(_ROLE_WORDS)
        role = next((r for r, rx in ((r, _ROLE_WORDS[r]) for r in order) if re.search(rx, low) and model["roles"][r]), None)
        chosen = model["roles"][role] if role else chosen
    if ratio:
        chosen, noun = ratio, None
    if not chosen and re.search(r"\b(pay|pays|paid|spend|spends|spent|collect|collected|takings|earn|earned|brought in|bring in|charged)\b", low) and model["roles"]["revenue"]:
        chosen = model["roles"]["revenue"]
    spans = [f for f in model.get("derived", []) if f["role"] == "measure" and all(set(_tokens(words(f[k]))) - {"date", "time"} <= has for k in ("source", "source2"))]
    if len(spans) == 1 and "between" in has and has & {"day", "minute", "hour", "long", "time"}:
        chosen, noun = f"avg:{spans[0]['name']}", None
        dim = dim if dim_full else None     # "ship" and "order" name the dates here, not Ship Mode
    if chosen and any(f["name"] == measure(model, chosen).get("column") for f in model.get("derived", [])):
        known |= {i for i, t in enumerate(toks) if t in {"pass", "take", "long", "day", "minute"}}
    if not chosen and model.get("derived") and re.search(r"\b(take|takes|pass|between|long)\b", low) and has & {"day", "minute", "long", "hour"}:
        spans = [f for f in model["derived"] if f["role"] == "measure"]
        ends = [f for f in spans if set(_tokens(words(f["source"]))) - {"date"} <= has and set(_tokens(words(f["source2"]))) - {"date"} <= has]
        if len(ends or spans) == 1:
            f = (ends or spans)[0]
            chosen = f"avg:{f['name']}"
            known |= {i for i, t in enumerate(toks) if t in set(_tokens(f["name"])) | {"pass", "long", "day", "minute", "take"}}
    extra: dict = {}
    if len(spans) == 1 and chosen == f"avg:{spans[0]['name']}" and not dim and not re.search(r"\b(by|per|each)\b", low) and (unit := re.search(r"\b(day|hour|minute|week)s\b", low)):
        extra = _in_unit(spans[0], unit[1])
    if about.get("edge"):
        return _edge(df, base_model, filters, about["edge"], title)
    if about.get("span"):
        chosen, noun = f"avg:{about['span']['name']}", None
        extra = _in_unit(about["span"], about["unit"])
        if about["order"] and not dim and "who" in has:
            dim = _people(model)
        if any(w["column"] == about["span"]["name"] for w in where):       # "resolved within 24 hours" is about how many
            chosen, extra = "rows", {}
    if noun is not None:
        counts = next((m["id"] for m in pool if m["kind"] == "distinct" and toks[noun] in _tokens(m["name"])[:-1]), None)
        if counts:
            chosen = counts
        elif counted:
            chosen, extra = model["roles"]["primary"], {"kind": "distinct", "column": counted}
        elif toks[noun] in ("unit", "quantity") and model["roles"]["quantity"]:
            chosen = model["roles"]["quantity"]
        elif toks[noun] in row_nouns:
            chosen = "rows"
            known.add(noun)
    if not chosen and has & (row_nouns - {"item", "line", "sale"}):
        chosen = "rows"
    if not chosen and re.search(r"%|\b(percent|percentage|share|proportion|fraction|portion)\b", low) and has & row_nouns:
        chosen = "rows"
    if hit := re.search(r"\b(?:longest|shortest)\b", low) if not chosen or chosen == "rows" else None:
        spans = [f["name"] for f in all_fields(model) if f["type"] in ("integer", "number") and re.search(r"\b(duration|run ?time|length|minutes|distance|days from|minutes from)\b", words(f["name"]), re.I)]
        if spans:
            chosen = next((m["id"] for m in pool if m.get("column") == spans[0]), f"avg:{spans[0]}")
    # "the most pickups", for a file with a pickup time, counts rows
    if not chosen and model["date"] and (hit := re.search(r"\b(?:most|fewest|least|many|number of) (\w+)", low)) and _stem(hit[1]) in _tokens(model["date"]):
        chosen = "rows"
    if groups and not dim and "each" in has:
        dim = groups[0]["per"]
    if groups and re.search(r"^\W*(list|show|which|what are)\b", low) and not re.search(r"\b(average|avg|total)\b", low):
        chosen, dim = groups[0]["measure"], groups[0]["per"]
        known |= {i for i, t in enumerate(toks) if t in _tokens(dim)}
    elif groups and not found_measure(toks, groups[0]["per"], used):      # "orders over $1000" on its own asks how many there are
        chosen = next((m["id"] for m in pool if m["kind"] == "distinct" and m["column"] == groups[0]["per"]), chosen)
        if not measure(model, chosen or "rows")["kind"] == "distinct":
            chosen, extra = groups[0]["measure"], {"kind": "distinct", "column": groups[0]["per"]}
        known |= {i for i, t in enumerate(toks) if t in _tokens(groups[0]["per"])}
        dim = None
    big, small = bool(re.search(_BIG, low)), bool(re.search(_SMALL, low))
    if chosen and measure(model, chosen)["kind"] == "distinct" and dim and not wants_count and set(_tokens(measure(model, chosen)["name"])[:-1]) & set(_tokens(dim)):
        chosen = "rows" if strict and has & nouns - set(_tokens(dim)) else model["roles"]["primary"]      # "our biggest customer" is about how much they buy
    if not chosen and strict and (has & {"busiest", "quietest"} or not model["roles"]["revenue"] and re.search(r"\b(?:used|common|frequent)\b", low)):
        chosen = model["roles"]["orders"] or "rows"

    # Time
    grain, note = None, None
    year_col = year_column(model)
    low = low.replace("month of year", "moy")
    asked, low = low, _hide_names(low, model, kept)
    several = re.search(r"\b(?:top|best|worst|bottom|highest|lowest|busiest|quietest|biggest|strongest|weakest)\s+(?:\w+\s+)?(day|week|month|quarter|year)s\b|\b(?:which|what)\s+(?:\w+\s+)?(day|week|month|quarter|year)s?\b", low) if model["date"] else None
    if model["date"] or (year_col and (_periods_in(low, pd.Timestamp("2000-12-31")) or re.search(r"\b(last|this|latest) year\b", low))):
        for g, rx in () if not model["date"] else (("week", r"weekly|per week|by week|each week|every week|and week|week by week|week over week|(which|what|best|worst|top|busiest|quietest) week"),
                      ("quarter", r"quarterly|per quarter|by quarter|each quarter|every quarter|and quarter|quarter by quarter|quarter over quarter|(which|what|best|worst|top|busiest) quarter"),
                      ("day", r"daily|and day|per day|by day|each day|(which|what|best|worst|top|busiest|quietest) day|day by day"),
                      ("month", r"monthly|and month|per month|by month|each month|every month|month over month|month by month|(which|what|best|worst|top|busiest|quietest) month"),
                      ("year", r"yearly|and year|annual|annually|per year|by year|each year|every year|year over year|year by year|(which|what|best|worst|top|busiest) year")):
            if hit := re.search(rf"\b({rx})\b", low):
                grain = g
                known |= {i for i, t in enumerate(toks) if t in _tokens(hit[0]) + ["quietest"]}
                break
        else:
            if several:
                grain = several[1] or several[2]
                known |= {i for i, t in enumerate(toks) if t == grain or t in {"quietest", "strongest", "weakest"}}
            if model["date"] and not grain and re.search(r"\b(trends?|over time|timeline|growth|history)\b", low):
                grain = default_grain(model)
                known |= {i for i, t in enumerate(toks) if t == "growth"}
        last = pd.Timestamp(model["span"]["max"]) if model["date"] else pd.Timestamp(int(pd.to_numeric(df[year_col].astype(str), errors="coerce").max()), 12, 31)
        periods = _periods_in(low, last)
        if not model["date"]:
            if any(p["kind"] not in ("year", "decade") for p in periods):
                raise NotUnderstood(f"This data only has years, in {year_col}, not exact dates.")
            known |= {i for i, t in enumerate(toks) if t in _tokens(year_col)} if dim != year_col else set()
        if len(periods) == 1 and periods[0]["kind"] == "month" and not periods[0]["year"] and any(v.lower()[:3] == low[periods[0]["at"]:][:3] for vs in kept.values() for v in vs):
            periods = []        # the data has its own month column, so "in December" means every December
        elif periods:           # a month named as part of a date isn't also a filter on the month column
            for c in [c for c, vs in kept.items() if all(v.lower() in _MONTHS or v.lower() in {n[:3] for n in _MONTHS} for v in vs)]:
                del kept[c]
        lo = hi = None
        grew = re.search(r"\b(grow|grew|grown|growth|increased?|decreased?|changed?|rise|rose|risen|fall|fell|fallen|drop|dropped|jump|jumped|improved?)\b", low)
        for p in periods:
            known |= {i for i, t in enumerate(toks) if t in _tokens(low[p["at"]:p["end"]])}
        if len(periods) == 2:
            a, b = periods
            known |= {i for i, t in enumerate(toks) if t in {"through", "until", "till"} or grew and t in {"percent", "percentage"}}
            joined = re.sub(r"\b(year|month|quarter|week|of|in|the|for)\b", "", low[a["end"]:b["at"]]).strip(" ,")
            before = low[:a["at"]]
            than = joined == "than" and re.search(r"\b(how many more|how much more|how many fewer|how much less)\b", low)
            if grew:
                extra = {"kind": "change", "before": _iso(a["from"], a["to"]), "after": _iso(b["from"], b["to"])}
                if a["from"] > b["from"]:
                    extra["before"], extra["after"] = extra["after"], extra["before"]
                lo, hi, grain = max(a["from"], b["from"]), max(a["to"], b["to"]), None
            elif joined in ("to", "through", "until", "till", "-", "\u2013", "up to") or (joined in ("and", "and the") and re.search(r"\bbetween(?: the)? $", before)):
                lo, hi = min(a["from"], b["from"]), max(a["to"], b["to"])
            elif joined in ("and", "vs", "versus", "vs.", "or", "with", "against", "compared to", "compared with", *(["than"] if than else [])) and a["kind"] == b["kind"] and a["kind"] in ("year", "month", "quarter", "week", "span"):
                first, second_ = sorted((a, b), key=lambda p: p["from"])
                extra = {"kind": "change", "before": _iso(first["from"], first["to"]), "after": _iso(second_["from"], second_["to"])}
                if than:
                    extra["more"] = a["from"] == first["from"]
                lo, hi, grain = second_["from"], second_["to"], None
            elif strict:
                raise NotUnderstood("I couldn't tell how those two dates belong together. Try \"from January 2024 to March 2024\".")
        elif len(periods) > 2 and all(p["kind"] == "year" for p in periods) and len({p["year"] for p in periods}) == max(p["year"] for p in periods) - min(p["year"] for p in periods) + 1:
            lo, hi, grain = min(p["from"] for p in periods), max(p["to"] for p in periods), "year" if model["date"] else None
            dim = dim or (None if model["date"] else year_col)
        elif len(periods) > 2 and strict:
            raise NotUnderstood("That names more than two dates. Ask about one or two periods at a time.")
        elif periods:
            p, before = periods[0], low[:periods[0]["at"]]
            lo, hi = p["from"], p["to"]
            if model["date"] and p["kind"] not in ("year", "decade") and not p["year"]:
                years = sorted(df[model["date"]].dropna()[lambda d: d.dt.month.between(p["from"].month, p["to"].month)].dt.year.unique())
                if len(years) > 1:
                    note = f"Your data has this period in {len(years)} different years. This is {lo.year}; add a year to see another one."
            open_ended = r"since|starting|starting in|from the start of" + ("" if p["kind"] == "decade" or not model["date"] and not re.search(r"\bon(wards?)?\b", low[p["end"]:]) else "|from")
            if re.search(rf"\b({open_ended})(?: the)? $", before) and not re.search(r"\bcome\w* from $", before):
                hi = last
                known |= {i for i, t in enumerate(toks) if t in {"since", "starting", "start", "onward", "on"}}
            elif re.search(r"\bafter(?: the)? $", before):
                lo, hi = p["to"] + pd.Timedelta(days=1), last
                known |= {i for i, t in enumerate(toks) if t == "after"}
            elif re.search(r"\bbefore(?: the)? $", before):
                lo, hi = None, p["from"] - pd.Timedelta(days=1)
                known |= {i for i, t in enumerate(toks) if t == "before"}
            elif re.search(r"\b(until|till|up to)(?: the)? $", before):
                lo = None
                known |= {i for i, t in enumerate(toks) if t in {"until", "till"}}
            elif grew and p["kind"] in ("year", "month", "quarter", "half"):
                back = pd.DateOffset(years=1)
                extra = {"kind": "change", "before": _iso(lo - back, (hi - back) + (pd.offsets.MonthEnd(0) if p["kind"] != "day" else pd.Timedelta(0))), "after": _iso(lo, hi)}
                grain = None
        elif m := re.search(r"\b(?:last|past|previous) (\d+) (day|week|month|year)s?\b", low):
            n = min(int(m[1]), 1000)
            hi = last
            lo = last - pd.DateOffset(**{m[2] + "s": n}) + pd.Timedelta(days=1)
            known |= {i for i, t in enumerate(toks) if t in _tokens(m[0])}
        elif m := re.search(r"\b(last|previous|this|latest|current) (week|month|quarter|year)\b", low):
            code = {"week": "W", "month": "M", "quarter": "Q", "year": "Y"}[m[2]]
            now = last.to_period(code)
            back = m[1] in ("last", "previous")
            lo, hi = (now - 1 if back else now).start_time, (now - 1).end_time.normalize() if back else last
            known |= {i for i, t in enumerate(toks) if t in _tokens(m[0])}
            if grew:
                prior = (now - 2 if back else now - 1)
                extra = {"kind": "change", "before": _iso(prior.start_time, prior.end_time), "after": _iso(lo, hi)}
                grain = None
        filters.update(_iso(lo, hi))
        if extra.get("kind") == "change":
            known |= {i for i, t in enumerate(toks) if grew and t in _tokens(grew[0])}
            dim = None if dim == year_col else dim
            if dim and dim not in kept:
                extra["by"] = dim

    low = asked
    if dim in kept:
        if len(kept[dim]) == 1:
            dim = None
    elif not dim and not grain and not extra:
        dim = next((c for c, v in kept.items() if len(v) > 1 and c not in found_limits["values"]), None)
        if dim and re.search(r"\b(together|combined|in total|altogether)\b", low):
            dim = None
        elif dim and "and" in has and not re.search(r"\b(compare|versus|vs|or|which|what)\b", low):
            extra = {"kind": "together"}
        elif dim and len(kept[dim]) == 2 and "than" in has and re.search(r"\bhow (?:much|many) (?:more|less|fewer|higher|lower)\b", low):
            extra = {"kind": "gap", "column": dim, "values": list(kept[dim]), "less": bool(re.search(r"\b(?:less|fewer|lower)\b", low))}
    if not chosen:
        if not (dim or grain or kept or dropped or re.search(r"\b(best|top|worst|highest|lowest)\b", low)):
            raise NotUnderstood(_hint(model))
        chosen = "rows" if strict and where else model["roles"]["primary"]     # "salary above 100000 by office" counts them
        if strict and (big or small) and not dim and not grain:
            raise NotUnderstood(_hint(model))

    # Averages and extremes of a column that normally gets added up.
    m = measure(model, chosen)
    if dim == title and title and title not in (found[0][2] if found else ""):
        known |= {i for i, t in enumerate(toks) if t in row_nouns | {"title", "name", "one"}}
    if strict and m["kind"] in ("sum", "avg"):
        if m["kind"] == "avg" and re.search(r"\b(total|sum of|altogether|combined|in all)\b", low) and not wants_avg:
            chosen = f"sum:{m['column']}"
        elif re.search(r"\bmedian\b", low):
            chosen = f"median:{m['column']}"
        elif m["kind"] == "sum" and wants_avg:
            chosen = f"avg:{m['column']}"
        elif (big or small) and not grain and not dim and not extra and not wants_avg:
            chosen = f"{'max' if big else 'min'}:{m['column']}"
    elif strict and (big or small) and not grain and not dim and m["kind"] == "distinct":
        raise NotUnderstood(_hint(model))
    m = measure(model, chosen)

    # Shares: "what percentage of sales comes from Technology", "share of profit by region".
    share = re.search(r"%|\b(percent|percentage|share|proportion|fraction|portion)\b", low)
    part = about.get("part") or (next((c for c in reversed(kept) if c not in about["values"]), None) if len(kept) > 1 and re.search(r"\b(?:is|are|was|were)\s+(?:\w+\s+)?\w+\W*$", low) else None)
    if about.get("rate") and dim and (part or len(kept) == 1) and m["kind"] == "count":
        known |= {i for i, t in enumerate(toks) if t == "percentage"}
        extra = {"kind": "rate", "part": part or next(iter(kept)), "by": dim, "low": small or bool(re.search(r"\b(?:least|worst|bottom)\b", low)), "winner": bool(superlative)}
        grain = None
    elif about.get("rate") and about["date"]:
        raise NotUnderstood("A rate for one period depends on who counts as there at the start of it. Ask how many left in that period, or for the overall rate.")
    elif share and strict and part and m["kind"] in ("count", "distinct") and not extra and not dim and not grain:
        known |= {i for i, t in enumerate(toks) if t in {"percent", "percentage", "share", "proportion", "fraction", "portion"}}
        extra = {"kind": "portion", "part": part}
    elif share and (where or groups) and m["kind"] in ("count", "distinct") and not extra and not dim and not grain:
        known |= {i for i, t in enumerate(toks) if t in {"percent", "percentage", "share", "proportion", "fraction", "portion"}}
        extra = {"kind": "portion"}
    elif share and m["kind"] not in ("ratio", "avg", "max", "min") and not extra and (kept or dim):
        known |= {i for i, t in enumerate(toks) if t in {"percent", "percentage", "share", "proportion", "fraction", "portion"}}
        part = dim if dim else next(iter(kept)) if len(kept) == 1 else None
        if not part and strict:
            raise NotUnderstood("I can work out a share for one thing at a time, such as the share of sales from one region.")
        if part:
            extra = {"kind": "share", "column": part, "values": kept.pop(part, [])}
            dim, grain = part, None

    more = _other_measures(toks, known | dim_full, m, model) if strict and not extra and not ratio and "and" in has else []
    if more:
        known |= {i for i, t in enumerate(toks) if any(t in _tokens(measure(model, x)["name"]) + _tokens(measure(model, x).get("column", "")) for x in more)}

    if strict and _top_n(low) and m["kind"] not in ("count", "distinct") and not (dim or grain or extra or groups):
        raise NotUnderstood(_hint(model))       # "top 5" of what?
    if strict:
        _check_understood(toks, known, low, df, model, m, role, dim, grain, kept, extra, row_nouns, [*dropped, *(w["column"] for w in where), *(g["per"] for g in groups)])

    top, every = _top_n(low), None
    asc = about.get("order") == "asc" or bool(re.search(r"\b(bottom|worst|lowest|least|weakest|smallest|fewest|quietest|shortest|loss(es)?|lose|lost|loses|losing (money|cash))\b", low))
    if not top and dim and strict and (field(model, dim)["distinct"] <= 25 or any(g["per"] == dim for g in groups)):
        every = "25"      # few enough to show every one
    second = next((n for _, n in sorted(also) if n != dim and n not in kept), None)
    q: dict = {"measures": [chosen], "sort": "asc" if asc else "desc"}
    kind = _chart_named(low)
    if kind and not extra:
        return _as_chart(kind, df, model, {**q, "top": (_count(top) if top or not every else 25)}, dim, second, grain), filters, {}
    if more:
        if dim or grain:
            q.update(chart="table", measures=[chosen, *more][:4], dimension=None if grain else dim, grain=grain, top=(_count(top) if top or not every else 25))
            return validate(model, q), filters, {}
        return validate(model, {**q, "chart": "kpi"}), filters, {"kind": "several", "measures": [chosen, *more]}
    if extra.get("kind") == "distinct":
        q.update(chart="bar", dimension=extra["column"])
    elif grain and dim:
        q.update(chart="stacked" if m["additive"] else "multiline", grain=grain, series=dim)
    elif grain:
        q.update(chart="line", grain=grain)
    elif dim and second:
        q.update(chart="stacked", dimension=dim, series=second, top=(_count(top) if top or not every else 25))
    elif dim:
        q.update(chart="bar", dimension=dim, top=(_count(top) if top or not every else 25))
    else:
        q.update(chart="kpi")
    if extra.get("by"):
        q.update(chart="bar", dimension=extra["by"], grain=None, top=(_count(top) if top or not every else 25))
        extra["lowest"] = asc or bool(re.search(r"\b(fell|fall|drop|dropped|decline|declined|decreased?|shrank)\b", low))
    if top and grain and not dim and not extra:
        extra = {"kind": "winner", "lowest": asc, "n": (_count(top) if top or not every else 25)}
    if not extra and (dim or grain) and not second and not (dim and grain) and not top and re.search(
            r"\b(which|what|who|best|worst|most|least|fewest|highest|lowest|biggest|largest|smallest|busiest|quietest|top)\b", low) and re.search(
            r"\b(best|worst|most|least|fewest|highest|lowest|biggest|largest|smallest|busiest|quietest|top|loses?|losing)\b", low):
        extra = {"kind": "winner", "lowest": asc}
    if about["date"]:
        q["date"] = about["date"]
    return validate(base_model, q), filters, extra or ({"kind": "note", "text": note} if note else {})


def _hint(model: dict) -> str:
    group = (dimensions(model) or [{"name": "month"}])[0]["name"]
    return f"I couldn't match that to your columns. Try naming a measure and a grouping, for example \"{measure(model, model['roles']['primary'])['name']} by {group}\"."


def _check_understood(toks, known, low, df, model, m, role, dim, grain, kept, extra, row_nouns, used_columns):
    """Decline when part of the question was ignored."""
    ours = set(_tokens(m["name"])) | set(_tokens(m.get("column", "")))
    columns = {t for f in all_fields(model) for t in _tokens(f["name"])}
    roles = {t for i, t in enumerate(toks) for rx in _ROLE_WORDS.values() if (re.search(rx, t) or re.search(rx, t + "s"))
             and (role or m["kind"] == "ratio" or re.search(rx, m["name"].lower()))}
    chart_words = set(_tokens(" ".join([*_ALIASES, "treemap sunburst sankey heatmap heat map waterfall box plot violin histogram scatter pareto lollipop dumbbell gantt candlestick waffle marimekko mekko "
                                        "word cloud multiples pivot matrix chord forecast predict running cumulative yoy correlation butterfly tornado world"]))) if _chart_named(low) else set()
    top = _top_n(low)
    fine = _FILLER | row_nouns | ours | roles | chart_words | ({top[1], "first"} if top else set()) | {"quietest", "fewest", "maximum", "minimum", "max", "min", "money", "cash", "lose", "losing", "losse", "typical", "median", "cheapest", "expensive", "longest", "shortest", "lost"}
    missing = [t for i, t in enumerate(toks) if i not in known and t not in fine]
    if any(t in ("hour", "hourly", "time") for t in missing) and not any(f["derived"] == "hour" for f in model.get("derived", [])):
        raise NotUnderstood("This data has no times of day.")
    if model["date"] and any(t in ("week", "weekly", "weekday") for t in missing):
        raise NotUnderstood("I couldn't tell how to use the week there. Try \"sales by week\" or \"sales by weekday\".")
    # "shipped" next to a filter on Ship Mode
    near = {t for c in [dim, model["date"], *kept, *used_columns] if c for t in _tokens(c) if len(t) > 3}
    missing = [t for t in missing if not any(t.startswith(n) for n in near)]
    if model["date"]:
        missing = [t for t in missing if t != "date"]
    named = _tokens(m.get("column", ""))
    units = {t for t in ("minute", "hour", "day") if t in named or t[:3] in named}
    if m["kind"] in ("count", "distinct"):
        units |= {"booked"}
        units |= {"start", "starting", "starting", "begin", "beginning"} if any(f.get("clock") and f["name"] in used_columns for f in model.get("derived", [])) else set()
    missing = [t for t in missing if t not in units]       # "the median wait in minutes"
    odd = [t for t in missing if t not in columns]
    if odd:
        raise NotUnderstood(f"I couldn't find '{_as_typed(odd[0], low)}' in this data, so I haven't answered rather than guess. {_hint(model).split('. ', 1)[1]}")
    # A column was named, but nothing was grouped or filtered by it.
    if missing and not kept and not extra:
        raise NotUnderstood(f"I found '{_as_typed(missing[0], low)}' in your columns but can't use it that way. {_hint(model).split('. ', 1)[1]}")
    for i, t in enumerate(toks[:-1]):
        if t in _GROUPERS and not dim and not grain and not extra and m["kind"] not in ("ratio", "max", "min") and toks[i + 1] in ours:
            raise NotUnderstood(f"I can't group by '{_as_typed(toks[i + 1], low)}', because it's a number column.")


def _as_typed(stem: str, low: str) -> str:
    return next((w for w in re.findall(r"[^\W_]+", low) if _stem(w) == stem), stem)


def _without(filters: dict, part: str | None) -> dict:
    """The filters for the whole that a share is part of."""
    if not part:
        return {**filters, "where": [], "groups": []}
    return {**filters, "values": {c: v for c, v in filters["values"].items() if c != part}, "blank": [b for b in filters["blank"] if b["column"] != part]}


def answer(extra: dict, q: dict, filters: dict, df: pd.DataFrame, model: dict, data: dict) -> tuple[str | None, float | None]:
    """One written sentence for questions a chart alone doesn't answer, and its number. All computed from the data."""
    if not extra:
        return None, None
    if extra["kind"] == "note":
        return extra["text"], None
    model = dated(model, filters.get("date"), df)
    m = measure(model, q["measures"][0])
    if extra["kind"] == "edge":
        who = [str(r["label"]) for r in data.get("rows", [])]
        return f"{' and '.join(who[:3])}{f' and {len(who) - 3} more' if len(who) > 3 else ''}: {extra['column']} is {extra['day']}.", None
    if extra["kind"] == "unit":
        v = data.get("value")
        return (f"{v * extra['times']:,.2f} {extra['unit']}s on average.", v * extra["times"]) if v is not None else (None, None)
    show = lambda v: fmt(v, m["format"])  # noqa: E731
    sub = apply_filters(df, model, filters)
    if extra["kind"] == "several":
        found = [(measure(model, i), evaluate(sub, model, i)) for i in extra["measures"]]
        return ", ".join(f"{x['name']}: {fmt(v, x['format'])}" for x, v in found) + ".", None
    if extra["kind"] == "rate":
        whole = apply_filters(df, model, _without(filters, extra["part"]))
        n, all_ = sub[extra["by"]].value_counts(), whole[extra["by"]].value_counts()
        rates = {str(k): float(n.get(k, 0) / v) for k, v in all_.items() if v}
        rows = sorted(rates.items(), key=lambda x: x[1], reverse=not extra["low"])
        if not rows:
            return None, None
        data["rows"] = [{"label": k, "m0": v} for k, v in rows]
        if data.get("measures"):
            data["measures"][0].update(name="Rate", format={"style": "percent", "decimals": 1})
        return (f"{rows[0][0]}, at {rows[0][1]:.1%}.", rows[0][1]) if extra["winner"] else (", ".join(f"{k} {v:.1%}" for k, v in rows[:6]) + ".", None)
    if extra["kind"] == "portion":
        whole = evaluate(apply_filters(df, model, _without(filters, extra.get("part"))), model, m["id"])
        if not whole:
            return None, None
        v = (evaluate(sub, model, m["id"]) or 0) / whole
        return f"{v:.1%}: {show(evaluate(sub, model, m['id']) or 0)} of {show(whole)}.", v
    if extra["kind"] == "distinct":
        n = int(explode(sub, model, extra["column"])[extra["column"]].nunique())
        return f"{n:,} different {words(extra['column'])} value{'' if n == 1 else 's'}.", float(n)
    if extra["kind"] == "gap":
        a, b = (evaluate(apply_filters(df, model, {**filters, "values": {**filters["values"], extra["column"]: [v]}}), model, m["id"]) or 0 for v in extra["values"])
        d = b - a if extra["less"] else a - b
        return f"{show(abs(d))} {'less' if (d >= 0) == extra['less'] else 'more'}: {extra['values'][0]} {show(a)}, {extra['values'][1]} {show(b)}.", float(d)
    if extra["kind"] == "together":
        v = evaluate(sub, model, m["id"])
        return (f"Together: {show(v)}." if m["additive"] else f"Taken together: {show(v)}."), v
    if extra["kind"] == "winner":
        rows = [(r["label"], r["m0"]) for r in data.get("rows", []) if r.get("m0") is not None]
        if not rows:
            return None, None
        if extra.get("n"):
            best = sorted(rows, key=lambda r: r[1], reverse=not extra["lowest"])[: extra["n"]]
            return f"{'Lowest' if extra['lowest'] else 'Highest'} {len(best)} by {m['name']}: " + ", ".join(f"{k} ({show(v)})" for k, v in best) + ".", None
        label, v = (min if extra["lowest"] else max)(rows, key=lambda r: r[1])
        return f"{label}, with {m['name']} of {show(v)}.", v
    if extra["kind"] == "share":
        whole = evaluate(sub, model, m["id"])
        if not whole:
            return None, None
        c, vals = extra["column"], extra["values"]
        if vals:
            v = (evaluate(sub[matches(sub, model, c, vals)], model, m["id"]) or 0) / whole
            return f"{' and '.join(vals)}: {v:.1%} of {m['name']}.", v
        each = explode(sub, model, c)
        by = (evaluate(each, model, m["id"], [each[c]]) / whole).sort_values(ascending=False)
        if data.get("rows") and data.get("measures"):       # draw the shares that were asked for
            for r in data["rows"]:
                r["m0"] = float(by.get(r["label"], 0))
            data["measures"][0].update(name=f"Share of {m['name']}", format={"style": "percent", "decimals": 1})
        return f"Share of {m['name']}: " + ", ".join(f"{k} {v:.1%}" for k, v in by.head(8).items()) + (", and more." if len(by) > 8 else "."), None
    if extra.get("by"):
        parts = [explode(apply_filters(df, model, {**filters, **extra[k]}), model, extra["by"]) for k in ("before", "after")]
        a, b = (evaluate(p, model, m["id"], [p[extra["by"]]]) for p in parts)
        change = ((b - a) / a.abs()).replace([float("inf"), float("-inf")], float("nan")).dropna().sort_values(ascending=extra.get("lowest", False))
        if change.empty:
            return "No group has data in both periods.", None
        listed = ", ".join(f"{k} {'+' if v >= 0 else ''}{v:.1%}" for k, v in change.head(8).items())
        return f"Change in {m['name']} {_span(extra['after'])} against {_span(extra['before']).removeprefix('in ')}: {listed}{', and more' if len(change) > 8 else ''}.", None
    a, b = (evaluate(apply_filters(df, model, {**filters, **extra[k]}), model, m["id"]) for k in ("before", "after"))
    spans = [_span(extra[k]) for k in ("before", "after")]
    if a is None or b is None:
        return f"There is no data {spans[0] if a is None else spans[1]}, so the two can't be compared.", None
    if "more" in extra:
        d = (a - b) if extra["more"] else (b - a)
        return f"{show(abs(d))} {'more' if d >= 0 else 'fewer'}: {show(a)} {spans[0]}, {show(b)} {spans[1]}.", float(d)
    v = (b - a) / abs(a) if a else None
    moved = "was unchanged" if b == a else f"{'rose' if b > a else 'fell'}" + (f" {abs(v):.1%}" if v is not None else "")
    days = lambda x, y: (dt.date.fromisoformat(x) - dt.date.fromisoformat(y)).days  # noqa: E731
    partly = model["date"] and (days(model["span"]["min"], extra["before"]["from"]) > 7 or days(extra["after"]["to"], model["span"]["max"]) > 7)
    return f"{m['name']} {moved}: {show(a)} {spans[0]}, {show(b)} {spans[1]}." + (" Your data doesn't cover all of both periods." if partly else ""), v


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
    for c, v in filters.get("exclude", {}).items():
        parts.append(f"where {c} is not {' or '.join(v[:5])}")
    for w in filters.get("where", []):
        said = {">": "more than", ">=": "at least", "<": "less than", "<=": "at most", "=": "exactly", "<>": "not"}[w["op"]]
        parts.append(f"where {w['column']} is {said} {w['other'] if 'other' in w else format(w['value'], ',.6g')}")
    for g in filters.get("groups", []):
        said = {">": "more than", ">=": "at least", "<": "less than", "<=": "at most", "=": "exactly", "<>": "not"}[g["op"]]
        parts.append(f"for each {g['per']} with {measure(model, g['measure'])['name']} of {said} {g['value']:,.6g}")
    for c, v in filters.get("all", {}).items():
        parts.append(f"where {c} has {' and '.join(v)}")
    for b in filters.get("blank", []):
        parts.append(f"where {b['column']} is {'empty' if b['is'] else 'filled in'}")
    if filters.get("date"):
        parts.append(f"going by {filters['date']}")
    if span := _span(filters):
        parts.append(span)
    return " ".join(parts)
