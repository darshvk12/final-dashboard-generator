"""Choose the charts: automatically, or from what the person said they need."""
from __future__ import annotations

import re

import pandas as pd

from . import ask
from .charts import CATALOG, is_country, is_stage, is_wide, lat_lon, number_columns, ohlc, start_end, title
from .model import TIME_KINDS, dimensions, field, measure, words
from .query import default_grain, evaluate, full_months, query_dax, run, validate

tile_title = title

# id, question, what it leads to, words that suggest it
QUESTIONS = (
    ("now", "How are we doing right now?", "Key figures with their latest change", r"\b(kpis?|overview|status|performance|performing|doing|health|summary|snapshot|target|goal)\b"),
    ("trend", "How is it changing over time?", "Trends by day, month or year", r"\b(trends?|over time|growth|growing|grow|monthly|weekly|daily|yearly|season\w*|history|declin\w*|increas\w*|decreas\w*)\b"),
    ("best", "Who or what is best and worst?", "Rankings of your groups", r"\b(best|worst|top|bottom|rank\w*|highest|lowest|leading|which|compar\w*|perform(er|ers)|los(e|es|ing))\b"),
    ("share", "What makes up the total?", "Shares and mix", r"\b(share|mix|breakdown|break down|split|proportion|percentage of|composition|made up|contribut\w*)\b"),
    ("change", "What pushed the numbers up or down?", "What moved between periods", r"\b(why|cause\w*|driv(e|es|er|ers|ing)|reason\w*|chang(e|es|ed)|drop\w*|spike\w*|impact)\b"),
    ("unusual", "What looks normal, and what doesn't?", "Typical ranges and outliers", r"\b(outliers?|unusual|anomal\w*|abnormal|spread|distribut\w*|typical|varia\w*|range|risk|fraud)\b"),
    ("related", "What is connected to what?", "Links between figures and groups", r"\b(relat\w*|correlat\w*|connect\w*|depend\w*|affect\w*|influenc\w*|link\w*)\b"),
    ("next", "Where is it heading?", "A forecast with a likely range", r"\b(forecast\w*|head(ing|ed)|predict\w*|next (month|quarter|year)|future|plan|planning|budget\w*|project(ed|ion|ions)|expect\w*)\b"),
    ("flow", "How do things move between groups?", "Flows, stages and structure", r"\b(flow\w*|funnel|pipeline|stages?|conver\w*|journey|path)\b"),
    ("where", "Where is it happening?", "Maps", r"\b(where in|map|countr\w*|geograph\w*|locations?|regional)\b"),
    ("detail", "What are the exact figures?", "Tables to look numbers up in", r"\b(tables?|exact|details?|detailed|list|figures|pivot)\b"),
)
USES = {"track": ["now", "trend", "best", "share"], "problems": ["now", "change", "best", "unusual"], "report": ["now", "trend", "share", "detail"],
        "explore": ["now", "related", "unusual", "best", "trend"], "plan": ["now", "trend", "next", "best"]}
SIZES = {"short": (3, 4), "standard": (5, 8), "detailed": (6, 14)}


def _dimension_score(df: pd.DataFrame, model: dict, f: dict, mid: str) -> float:
    """Prefer groupings with a readable number of values that really differ from each other."""
    s = evaluate(df, model, mid, [df[f["name"]]]).dropna().abs()
    if len(s) < 2 or not s.sum():
        return -1
    share = s / s.sum()
    spread = float(share.std() / share.mean()) if share.mean() else 0
    n = f["distinct"]
    size = 1.0 if 3 <= n <= 12 else 0.75 if n <= 30 else 0.55 if n <= 2000 else 0.2
    unknown = f["missing"] / max(1, model["rows"])
    return size + 0.3 * min(spread, 1.5) - unknown


def focused(model: dict, goals: dict | None) -> dict:
    """The model with the person's most important measure in the lead."""
    usable = {m["id"] for m in model["measures"] if m["kind"] not in TIME_KINDS}
    first = next((m for m in (goals or {}).get("measures", []) if m in usable), None)
    return {**model, "roles": {**model["roles"], "primary": first}} if first else model


class Picks:
    """The measures and groupings to draw from, most relevant first."""

    def __init__(self, df: pd.DataFrame, model: dict, goals: dict | None = None):
        goals = goals or {}
        self.df, self.model = df, focused(model, goals)
        r = self.model["roles"]
        self.additive = [m["id"] for m in model["measures"] if m["kind"] == "sum"]
        self.averages = [m["id"] for m in model["measures"] if m["kind"] == "avg"]
        usable = {m["id"] for m in model["measures"] if m["kind"] not in TIME_KINDS}
        self.chosen = [m for m in goals.get("measures", []) if m in usable]
        order = [*self.chosen, r["primary"], r["revenue"], r["profit"], r["margin"], r["orders"], r["aov"], r["quantity"], *self.additive, *self.averages, "rows"]
        self.measures = list(dict.fromkeys(m for m in order if m))
        self.primary = self.measures[0]
        self.adds = next(m for m in self.measures if measure(model, m)["additive"] and self._never_negative(m))
        self.sums = next(m for m in self.measures if measure(model, m)["additive"])
        scored = sorted(((_dimension_score(df, model, f, self.primary), f) for f in dimensions(model)), key=lambda x: -x[0])
        liked = goals.get("dimensions", [])
        good = [f for s, f in scored if s > 0]
        self.dims = sorted((f for f in good), key=lambda f: liked.index(f["name"]) if f["name"] in liked else len(liked))
        self.chosen_dims = [f["name"] for f in self.dims if f["name"] in liked]
        self.small = [f for f in self.dims if 2 <= f["distinct"] <= 6]
        self.grain = default_grain(model) if model["date"] else None
        self.countries = [f for f in self.dims if is_country(df, f)]
        self.stages = [f for f in self.dims if is_stage(f)]
        t = goals.get("target")
        self.target = {"value": t["value"], "per": t["per"]} if t else None
        self.target_on = t.get("measure") if t and t.get("measure") in usable else self.primary

    def _never_negative(self, mid: str) -> bool:
        m = measure(self.model, mid)
        return m["kind"] in ("count", "distinct") or m["kind"] == "sum" and not (self.df[m["column"]] < 0).any()

    def pair(self) -> list[str] | None:
        """The two number columns that move together the most."""
        cols = [m for m in self.additive + self.averages if not field(self.model, measure(self.model, m)["column"]).get("flag")]
        if len(cols) < 2:
            return None
        frame = self.df[[measure(self.model, m)["column"] for m in cols[:12]]]
        corr = frame.corr(min_periods=30).abs()
        pairs = [(corr.iat[i, j], cols[i], cols[j]) for i in range(len(corr)) for j in range(i) if 0.3 < corr.iat[i, j] < 0.995]
        return [max(pairs)[2], max(pairs)[1]] if pairs else None

    def same_unit(self) -> list[str] | None:
        look = lambda m: (measure(self.model, m)["format"]["style"], measure(self.model, m)["format"].get("symbol"))  # noqa: E731
        for i, a in enumerate(self.measures):
            for b in self.measures[i + 1:]:
                if look(a) == look(b) and measure(self.model, a)["additive"] == measure(self.model, b)["additive"]:
                    return [a, b]
        return None

    def query(self, kind: str, **kw) -> dict:
        """A sensible version of any chart type for this data, or QueryError saying what is missing."""
        spec, r = CATALOG[kind], self.model["roles"]
        rows = [m for m in self.measures if m in self.additive + self.averages]
        lo = spec["n"][0]
        base = {"total": self.adds, "sum": self.sums}.get(spec["needs"], self.primary)
        ms = [base] if lo == 1 else (self.same_unit() or [base]) if spec["needs"] == "same" else self.measures[:lo]
        if kind == "table":
            ms = self.measures[:4]
        if spec["rows"]:
            ms = (self.pair() or rows[:2]) if lo == 2 else rows[:1]
        if kind == "combo" and r["margin"] and r["margin"] not in ms:
            ms = [self.measures[0], r["margin"]]
        if kind == "bubble":    # the size reads best as an amount
            ms = [*ms[:2], next((m for m in self.measures if m not in ms[:2] and measure(self.model, m)["additive"]), ms[-1])]
        if kind == "bullet" and len(ms) == 2:
            ms = sorted(ms, key=lambda m: evaluate(self.df, self.model, m) or 0)    # the smaller figure sits inside the larger
        q: dict = {"chart": kind, "measures": ms}
        names = [f["name"] for f in self.dims]
        few = [f["name"] for f in self.small] or names
        if spec["x"] == "time" or (spec["x"] == "any" and self.grain and kind in ("stacked", "waterfall", "combo")):
            q["grain"] = self.grain
        elif spec["x"] in ("dim", "any") and names:
            q["dimension"] = names[0]
        if kind == "map" and self.countries:
            q["dimension"] = self.countries[0]["name"]
        if kind == "funnel" and self.stages:
            q["dimension"] = self.stages[0]["name"]
        if kind in ("donut", "pie", "waffle") and few:
            q["dimension"] = few[0]
        if spec["x"] == "maybe" and few:
            q["dimension"] = few[0]
        if spec["series"] and names:
            others = [n for n in few + names if n != q.get("dimension")]
            crossed = others if kind in ("tree", "sunburst") else [n for n in others if not self._inside(q.get("dimension"), n)]
            q["series"] = next(iter(crossed + others), None)
        if kind == "gauge":
            q["target"] = self.target or self._stretch()
            q["measures"] = [self.target_on]
        return validate(self.model, {**q, **kw})

    def _inside(self, a: str | None, b: str) -> bool:
        """Whether one column only repeats the other at a different level, such as products within categories."""
        if not a:
            return False
        pairs = self.df.groupby([a, b], observed=True).ngroups
        return pairs <= 1.05 * max(field(self.model, a)["distinct"], field(self.model, b)["distinct"])

    def _stretch(self) -> dict | None:
        """A stand-in target: a tenth above the current figure."""
        v = evaluate(self.df, self.model, self.target_on)
        return {"value": float(f"{v * 1.1:.2g}"), "per": "all"} if v and v > 0 else None

    def missing(self, kind: str) -> str | None:
        """Why this data can't make this chart, in words. None when it can."""
        spec, m = CATALOG[kind], self.model
        if kind == "map" and not self.countries:
            return "Needs a column of country names"
        if kind == "points" and not lat_lon(m):
            return "Needs latitude and longitude columns"
        if kind == "candlestick" and not ohlc(m):
            return "Needs a date with open, high, low and close"
        if kind == "gantt" and not start_end(m):
            return "Needs a start date and an end date"
        if (spec["x"] == "time") and not self.grain:
            return "Needs a date column"
        if spec["x"] == "dim" and not self.dims:
            return "Needs a column to group by"
        if spec["x"] == "any" and not (self.dims or self.grain):
            return "Needs a column to group by"
        if spec["series"] and len(self.dims) < (1 if self.grain and spec["x"] != "dim" else 2):
            return "Needs one more column to group by"
        if kind == "correlation" and len(number_columns(m)) < 2 or spec["rows"] and spec["n"][0] == 2 and len(self.additive + self.averages) < 2:
            return "Needs two number columns"
        if spec["rows"] and not self.additive + self.averages:
            return "Needs a number column"
        if spec["needs"] == "same" and not self.same_unit():
            return "Needs two measures in the same unit"
        if spec["n"][0] > len(self.measures):
            return f"Needs {spec['n'][0]} measures"
        if kind == "forecast":
            n = len(full_months(self.df, m)) if self.grain == "month" else m["span"]["days"] / (365 if self.grain == "year" else 1)
            if n < 6:
                return "Needs at least 6 full periods"
        if kind in ("yoy", "waterfall") and self.grain and spec["x"] == "time" and m["span"]["min"][:4] == m["span"]["max"][:4]:
            return "Needs dates in more than one year"
        return None


def catalogue(df: pd.DataFrame, model: dict, goals: dict | None = None) -> dict:
    """Everything the chart picker and the questions step need to know about this dataset."""
    p = Picks(df, model, goals)
    ok = _answerable(p)
    charts = []
    for kind, spec in CATALOG.items():
        why, q = p.missing(kind), None
        if not why:
            try:
                q = p.query(kind)
            except ValueError as e:
                why = str(e)
        charts.append({"id": kind, "label": spec["label"], "group": spec["group"], "about": spec["about"], "x": spec["x"], "series": spec["series"],
                       "measures": list(spec["n"]), "needs": spec["needs"], "rows": spec["rows"], "missing": why, "query": q})
    ok = _answerable(p)
    goals = goals or {}
    level = {"simple": 0, "mixed": 1, "advanced": 2}[goals.get("style", "mixed")]
    works = {c["id"] for c in charts if c["query"]}
    wanted = [w for w in goals.get("questions") or USES[goals.get("use", "track")] if w in ok]
    suggested = list(dict.fromkeys(k for w in wanted for lv, k, _ in _options(p, w) if lv <= level and k in works))
    return {"suggested": suggested[:12], "charts": charts, "questions": [{"id": i, "label": label, "about": about} for i, label, about, _ in QUESTIONS if i in ok], "uses": USES,
            "measures": p.measures, "dimensions": [f["name"] for f in p.dims], "grain": p.grain}


def _answerable(p: Picks) -> set[str]:
    ok = {"now", "detail"} if p.dims or p.grain else {"now"}
    if p.grain:
        ok |= {"trend"}
        if not p.missing("waterfall"):
            ok.add("change")
        if not p.missing("forecast"):
            ok.add("next")
    if p.dims:
        ok |= {"best", "share"}
    if p.additive + p.averages:
        ok.add("unusual")
    if len(p.additive + p.averages) > 1 or len(p.dims) > 1:
        ok.add("related")
    if len(p.dims) > 1 or p.stages:
        ok.add("flow")
    if p.countries or lat_lon(p.model):
        ok.add("where")
    return ok


def _clauses(text: str) -> list[str]:
    verbs = r"(?:how|which|what|where|who|when|why|show|see|compare|track|top|find|spot|forecast|predict|know|understand)\b"
    parts = re.split(rf"[.?!;:\n]+|,\s*(?=(?:and\s+)?{verbs})|\band\s+(?={verbs})", text, flags=re.I)
    return [c.strip(" ,") for c in parts if c and len(c.split()) >= 2][:12]


def read_goal(text: str, df: pd.DataFrame, model: dict) -> dict:
    """What a sentence about the dashboard's purpose says it should contain."""
    p = Picks(df, model)
    ok, low = _answerable(p), text.lower()
    found = [i for i, _, _, rx in QUESTIONS if i in ok and re.search(rx, low)]
    measures, dims = ask.mentioned(text, model)
    asked, unread = [], []
    for clause in _clauses(text):
        try:
            q, f = ask.parse(clause, df, model, strict=False)
        except ValueError:
            if not any(re.search(rx, clause.lower()) for *_, rx in QUESTIONS) and re.match(r"(how|which|what|where|who|when|why|show|see|compare|track)\b", clause, re.I):
                unread.append(clause[:120])
            continue
        measures += q["measures"]
        dims += [d for d in (q["dimension"], q["series"]) if d]
        if q["dimension"] or q["grain"]:
            asked.append({"query": q, "clause": clause[:120], "filtered": bool(f["values"] or f["exclude"] or f["where"] or f["from"] or f["to"])})
    return {"questions": found, "measures": list(dict.fromkeys(measures))[:4], "dimensions": list(dict.fromkeys(dims))[:4], "asked": asked, "unread": unread}


def _same(a: dict, b: dict, model: dict) -> bool:
    """Also true for one ranking and its reverse, when both show every group anyway."""
    if a["chart"] in ("bar", "column") and a["dimension"] and field(model, a["dimension"])["distinct"] <= min(a["top"], b["top"]):
        a, b = {**a, "sort": "", "top": 0}, {**b, "sort": "", "top": 0}
    return a == b


def _options(p: Picks, question: str) -> list[tuple[int, str, dict]]:
    """Charts that answer a question, best first. The number is how familiar the chart is: 0 everyone, 1 most people, 2 specialists."""
    names = [f["name"] for f in p.dims]
    a, b = (names + [None, None])[:2]
    second = next((m for m in p.measures if m != p.primary), p.primary)
    big = next((f["name"] for f in p.dims if f["distinct"] > 6), a)
    months = "month" if p.grain in ("day", "month") and p.model["span"]["days"] > 45 else p.grain
    pair = p.pair()
    aim = [(0, "gauge", {})] if p.target else []
    return {
        "now": [*aim, (0, "bar", {"dimension": a})],
        "trend": [(0, "line", {}), (0, "stacked", {"grain": p.grain}), (0, "line", {"measures": [second]}), (1, "yoy", {}), (1, "multiples", {"series": a}), (1, "cumulative", {}),
                  (2, "calendar", {}), (2, "bump", {"series": a}), (2, "stream", {})],
        "best": [(0, "bar", {"dimension": a}), (0, "bar", {"dimension": b}), (0, "bar", {"dimension": a, "measures": [second]}), (1, "pareto", {"dimension": big}), (1, "bullet", {"dimension": a}),
                 (2, "dumbbell", {"dimension": b or a}), (2, "bump", {"series": a}), (1, "lollipop", {"dimension": big})],
        "share": [(0, "donut", {}), (0, "treemap", {"dimension": big}), (0, "stacked100", {"grain": p.grain} if p.grain else {}), (1, "area100", {}), (1, "waffle", {}), (2, "marimekko", {}), (2, "sunburst", {})],
        "change": [(0, "waterfall", {}), *([(0, "combo", {"measures": p.same_unit()})] if p.same_unit() else []), (1, "heatmap", {"grain": months, "series": a}), (1, "slope", {"series": a}), (1, "grouped", {}), (2, "bump", {"series": a})],
        "unusual": [(0, "histogram", {}), (1, "boxplot", {}), (1, "calendar", {}), (2, "strip", {}), (2, "violin", {}), (1, "density", {})],
        "related": [(0, "scatter", {"measures": pair} if pair else {"measures": []}), (0, "heatmap", {}), (1, "bubble", {}), (1, "correlation", {}), (2, "parallel", {}), (2, "hexbin", {"measures": pair or []}), (2, "chord", {})],
        "next": [(0, "forecast", {}), (0, "cumulative", {}), (1, "yoy", {})],
        "flow": [*([(0, "funnel", {})] if p.stages else []), (0, "sankey", {}), (1, "tree", {}), (2, "chord", {}), (2, "network", {})],
        "where": [(0, "map", {}), (0, "points", {}), *([(0, "bar", {"dimension": p.countries[0]["name"]})] if p.countries else [])],
        "detail": [(0, "table", {}), (0, "matrix", {}), (0, "table", {"dimension": b, "grain": None})],
    }[question]


def plan(df: pd.DataFrame, model: dict, goals: dict) -> tuple[list[dict], list[str]]:
    """Build the dashboard from the person's answers. Returns the tiles and anything they should be told."""
    p = Picks(df, model, goals)
    model = p.model
    numbers, room = SIZES[goals["size"]]
    level = {"simple": 0, "mixed": 1, "advanced": 2}[goals["style"]]
    tiles: list[dict] = []
    notes: list[str] = []

    def add(q: dict | None, why: str) -> bool:
        if q is None or any(_same(t["query"], q, model) for t in tiles):
            return False
        try:
            data = run(df, model, q)
        except ValueError:
            return False
        if q["chart"] not in ("kpi", "gauge") and len(data["rows"]) < (3 if q["chart"] == "radar" else 2):
            return False
        tiles.append({"id": f"t{len(tiles) + 1}", "title": title(model, q), "query": q, "wide": is_wide(q), "why": why})
        return True

    def make(kind: str, kw: dict) -> dict | None:
        try:
            return None if p.missing(kind) else p.query(kind, **kw)
        except ValueError:
            return None

    lead = [*p.chosen, *([p.target_on] if p.target else []), *p.measures]
    for mid in list(dict.fromkeys(lead))[: max(numbers, len(p.chosen))]:
        aim = p.target if p.target and mid == p.target_on else None
        add(validate(model, {"chart": "kpi", "measures": [mid], "target": aim}), "You said this figure matters" if mid in p.chosen or aim else "A headline figure in your file")

    text = read_goal(goals["problem"], df, model) if goals["problem"] else {"asked": [], "unread": []}
    first = len(tiles)
    for a in text["asked"][:6]:

        if add(a["query"], f"You asked: {a['clause']}") and a["filtered"]:
            notes.append(f"\"{a['clause']}\" names a period or group. The chart shows everything, so use the filters to narrow it.")
    for c in text["unread"][:3]:
        notes.append(f"I couldn't match \"{c}\" to a column in this file.")
    for kind in goals["charts"]:
        if kind not in CATALOG or any(t["query"]["chart"] == kind for t in tiles):
            continue
        if not add(make(kind, {}), "You picked this chart type"):
            reason = p.missing(kind)
            notes.append(f"{CATALOG[kind]['label']} was left out. {reason + '.' if reason else 'This data does not suit it.'}")

    ok = _answerable(p)
    wanted = [w for w in goals["questions"] if w in ok] or [w for w in USES[goals["use"]] if w in ok]
    labels = {i: label for i, label, _, _ in QUESTIONS}
    queues = {}
    for w in wanted:
        opts = _options(p, w)
        fit = [o for o in opts if o[0] <= level]
        if level == 2:
            fit = sorted(fit, key=lambda o: o[0] == 0)[:3] + sorted(fit, key=lambda o: o[0])
        queues[w] = fit or opts[:1]
    served = dict.fromkeys(wanted, 0)
    while len(tiles) - first < room and any(queues.values()):
        for w in wanted:
            while queues[w] and len(tiles) - first < room:
                _, kind, kw = queues[w].pop(0)
                if sum(t["query"]["chart"] == kind for t in tiles) >= (3 if kind == "bar" else 2):
                    continue
                if add(make(kind, kw), labels[w]):
                    served[w] += 1
                    break
    for w in wanted:
        if not served[w] and w != "now":
            covered = any(t["query"]["chart"] in [k for _, k, _ in _options(p, w)] for t in tiles)
            if not covered:
                notes.append(f"\"{labels[w]}\" has no chart yet. Choose a more detailed dashboard to include it.")
    return _pack(tiles), notes


def _pack(tiles: list[dict]) -> list[dict]:
    """Bring the next half-width chart forward when one would otherwise sit alone on its row."""
    left, out, open_ = list(tiles), [], False
    while left:
        t = next((x for x in left if not x["wide"] and x["query"]["chart"] != "kpi"), left[0]) if open_ else left[0]
        left.remove(t)
        out.append(t)
        if t["query"]["chart"] != "kpi":
            open_ = not t["wide"] and not open_
    return out


def build_dashboard(df: pd.DataFrame, model: dict) -> list[dict]:
    """The dashboard used when no questions were answered."""
    p = Picks(df, model)
    roles, primary, additive, averages, dims, grain = model["roles"], p.primary, p.additive, p.averages, p.dims, p.grain
    tiles: list[dict] = []

    def add(chart, measures, **kw):
        q = validate(model, {"chart": chart, "measures": measures, **kw})
        if any(t["query"] == q for t in tiles):
            return
        tiles.append({"id": f"t{len(tiles) + 1}", "title": title(model, q), "query": q, "wide": is_wide(q)})

    kpis = [primary, roles["profit"], roles["margin"], roles["orders"], roles["aov"], roles["quantity"], *additive, *averages, "rows"]
    for mid in list(dict.fromkeys(k for k in kpis if k))[:5]:
        add("kpi", [mid])
    if grain:
        add("line", [primary], grain=grain)
    for f in dims[:4]:
        add("bar", [primary], dimension=f["name"])
    small = [f for f in dims if 2 <= f["distinct"] <= 5]
    if small and measure(model, primary)["additive"]:
        if grain in ("month", "year"):
            add("stacked", [primary], grain=grain, series=small[0]["name"])
        elif len(dims) > 1:
            other = next(f for f in dims if f is not small[0])
            add("stacked", [primary], dimension=other["name"], series=small[0]["name"])
    second = roles["margin"] or next((m for m in averages if m != primary), None)
    if second and dims:
        add("bar", [second], dimension=dims[0]["name"])
    if roles["profit"] and roles["profit"] != primary and len(dims) > 1:
        add("bar", [roles["profit"]], dimension=dims[1]["name"])
    if p.pair():
        add("scatter", p.pair())
    if not dims:
        for m in (additive + averages)[:4]:
            if not field(model, measure(model, m)["column"]).get("flag"):
                add("histogram", [m])
    return tiles


def compute(df: pd.DataFrame, model: dict, tiles: list[dict], filters: dict) -> list[dict]:
    out = []
    for t in tiles:
        data, error, dax = None, None, ""
        try:
            q = validate(model, t["query"])
            dax = query_dax(model, q, filters)
            data = run(df, model, q)
        except ValueError as e:
            q, error = t["query"], str(e)
        out.append({**t, "query": q, "data": data, "error": error, "dax": dax})
    return out
