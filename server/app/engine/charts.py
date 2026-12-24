"""Every chart type the app can draw: what it is for, and what it needs from the data."""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import pandas as pd

from .model import measure, words

GROUPS = ("Key figures and tables", "Comparison", "Change over time", "Parts of a whole", "Spread and relationships", "Flow and structure", "Maps")
CATALOG: dict[str, dict] = {}
_COUNTRIES: dict[str, str] = json.loads((Path(__file__).parent / "countries.json").read_text())


def _add(group: int, kind: str, label: str, about: str, x: str | None = None, series: bool = False, n: tuple = (1, 1), needs: str = "", rows: bool = False, wide: bool = False):
    """x: what the chart is laid out by ('dim', 'time', 'any' or 'maybe'). n: how many measures. rows: plots single rows, not totals.
    needs: 'total' adds up and can't be negative, 'sum' adds up, 'same' measures share a unit."""
    CATALOG[kind] = {"label": label, "group": GROUPS[group], "about": about, "x": x, "series": series, "n": n, "needs": needs, "rows": rows, "wide": wide}


_add(0, "kpi", "Single number", "One headline figure with its latest change")
_add(0, "gauge", "Gauge", "Progress towards a target")
_add(0, "table", "Table", "Exact figures, several measures side by side", "any", n=(1, 4))
_add(0, "matrix", "Pivot table", "Two groupings crossed, with every value shown", "any", True, wide=True)

_add(1, "bar", "Bars", "Rank groups, easiest with long names", "any")
_add(1, "column", "Columns", "Compare a handful of groups", "any")
_add(1, "grouped", "Clustered columns", "Compare groups side by side within each category", "any", True, wide=True)
_add(1, "stacked", "Stacked columns", "Totals and what they are made of", "any", True)
_add(1, "stacked_bar", "Stacked bars", "Totals and make-up, with long names", "dim", True, needs="sum")
_add(1, "lollipop", "Lollipop", "A lighter bar chart for many similar values", "dim")
_add(1, "bullet", "Bullet", "A result against a second figure, such as cost or budget", "dim", n=(2, 2), needs="same")
_add(1, "dumbbell", "Dumbbell", "The gap between two measures for each group", "dim", n=(2, 2), needs="same")
_add(1, "butterfly", "Butterfly", "Two measures back to back", "dim", n=(2, 2))
_add(1, "pareto", "Pareto", "Which few groups make up most of the total", "dim", needs="total")
_add(1, "radar", "Radar", "The profile of three to ten groups", "dim")
_add(1, "rose", "Rose", "Compare groups around a circle", "dim", needs="total")
_add(1, "radial", "Radial bars", "Bars bent around a circle", "dim", needs="total")
_add(1, "combo", "Columns and line", "Two measures over the same time or groups", "any", n=(2, 2), wide=True)

_add(2, "line", "Line", "How a measure moves over time", "time", n=(1, 4), wide=True)
_add(2, "area", "Area", "A trend where the amount matters", "time", wide=True)
_add(2, "step", "Step line", "Values that hold, then jump", "time", wide=True)
_add(2, "multiline", "Several lines", "One line per group", "time", True, wide=True)
_add(2, "multiples", "Small multiples", "A small trend for each group", "time", True, wide=True)
_add(2, "stacked_area", "Stacked area", "A total over time and its parts", "time", True, needs="total", wide=True)
_add(2, "area100", "100% area", "How the mix shifts over time", "time", True, needs="total", wide=True)
_add(2, "stream", "Stream", "The flow of many groups over time", "time", True, needs="total", wide=True)
_add(2, "bump", "Ranking over time", "Who overtakes whom", "time", True, wide=True)
_add(2, "slope", "Slope", "First period against the last", "time", True)
_add(2, "cumulative", "Running total", "How the total builds up", "time", needs="sum", wide=True)
_add(2, "yoy", "Year on year", "Each year as a line, month by month", "time", wide=True)
_add(2, "forecast", "Forecast", "Where the trend points next, with a likely range", "time", wide=True)
_add(2, "waterfall", "Waterfall", "What pushed the total up or down", "any", needs="sum", wide=True)
_add(2, "calendar", "Calendar", "Every day as a coloured square", "time", wide=True)
_add(2, "candlestick", "Candlestick", "Open, high, low and close prices", "time", n=(0, 0), wide=True)
_add(2, "gantt", "Timeline (Gantt)", "Start and end dates as bars", "dim", n=(0, 0), wide=True)

_add(3, "donut", "Donut", "Shares of a total, up to five groups", "dim", needs="total")
_add(3, "pie", "Pie", "Shares of a total, up to five groups", "dim", needs="total")
_add(3, "waffle", "Waffle", "Shares as 100 squares", "dim", needs="total")
_add(3, "treemap", "Treemap", "Shares when there are many groups", "dim", needs="total")
_add(3, "sunburst", "Sunburst", "Shares on two levels", "dim", True, needs="total")
_add(3, "stacked100", "100% stacked columns", "Compare the mix between groups", "any", True, needs="total")
_add(3, "marimekko", "Marimekko", "Size and mix in one picture", "dim", True, needs="total", wide=True)
_add(3, "funnel", "Funnel", "How many remain at each stage", "dim", needs="total")

_add(4, "histogram", "Histogram", "Which values are common", rows=True)
_add(4, "density", "Density curve", "A smooth view of common values", rows=True)
_add(4, "boxplot", "Box plot", "Typical range and outliers for each group", "maybe", rows=True)
_add(4, "violin", "Violin", "The full shape of the spread for each group", "maybe", rows=True)
_add(4, "strip", "Dot strip", "Single rows as dots for each group", "maybe", rows=True)
_add(4, "scatter", "Scatter", "Whether two columns move together", n=(2, 2), rows=True)
_add(4, "hexbin", "Density grid", "A scatter for thousands of rows", n=(2, 2), rows=True)
_add(4, "bubble", "Bubble", "Three measures for each group", "dim", n=(3, 3))
_add(4, "correlation", "Correlation grid", "How strongly every number column is linked", n=(0, 0))
_add(4, "parallel", "Parallel lines", "Compare groups on several measures at once", "dim", n=(3, 4), wide=True)
_add(4, "heatmap", "Heatmap", "Hot spots where two groupings cross", "any", True, wide=True)

_add(5, "sankey", "Sankey", "How amounts flow from one grouping to another", "dim", True, needs="total", wide=True)
_add(5, "chord", "Chord", "Links between two groupings in a circle", "dim", True, needs="total")
_add(5, "network", "Network", "Which groups connect, and how strongly", "dim", True, needs="total")
_add(5, "tree", "Breakdown tree", "A total split into branches", "dim", True, needs="total")
_add(5, "wordcloud", "Word cloud", "Bigger words for bigger values", "dim", needs="total")

_add(6, "map", "World map", "Countries shaded by value", "dim", wide=True)
_add(6, "points", "Point map", "Rows placed by latitude and longitude", n=(0, 0), wide=True)


def is_wide(q: dict) -> bool:
    return CATALOG[q["chart"]]["wide"] or (q["chart"] == "stacked" and bool(q["grain"]))


def country_id(value: str) -> str | None:
    s = unicodedata.normalize("NFD", str(value).lower())
    s = "".join(c for c in s if not unicodedata.combining(c)).replace("&", "and")
    return _COUNTRIES.get(re.sub(r"[^a-z0-9]+", " ", s).strip())


def is_country(df: pd.DataFrame, f: dict) -> bool:
    """Short codes such as IN or DE only count when the column says it holds countries."""
    if f["distinct"] > 300:
        return False
    vals = [str(v) for v in df[f["name"]].cat.categories if str(v) not in ("(blank)", "Unknown")]
    named = bool(re.search(r"\b(country|countries|nation|market)\b", words(f["name"]), re.I))
    hits = sum(bool(country_id(v)) and (named or len(v) > 3) for v in vals)
    return hits >= 2 and hits >= 0.6 * len(vals)


def _column(model: dict, rx: str, types: tuple, names: set | None = None) -> str | None:
    return next((f["name"] for f in model["fields"] if f["type"] in types and (names is None or f["name"] in names) and re.search(rx, words(f["name"]), re.I)), None)


def lat_lon(model: dict) -> list[str] | None:
    got = [_column(model, rx, ("integer", "number")) for rx in (r"\b(lat|latitude)\b", r"\b(lon|lng|long|longitude)\b")]
    return got if all(got) else None


def ohlc(model: dict) -> list[str] | None:
    got = [_column(model, rf"\b{w}\b", ("integer", "number")) for w in ("open", "high", "low", "close")]
    held = {f["name"] for f in model["fields"] if f["role"] == "measure"}
    return got if model["date"] and all(got) and len(set(got)) == 4 and set(got) <= held else None


def start_end(model: dict) -> list[str] | None:
    got = [_column(model, rx, ("date",)) for rx in (r"\b(start|begin|begins|from|opened|created|order|hire|check in)\b", r"\b(end|ends|finish|due|to|closed|completed|deadline|ship|shipped|delivery|delivered|check out)\b")]
    return got if all(got) and got[0] != got[1] else None


def title(model: dict, q: dict) -> str:
    k = q["chart"]
    names = [measure(model, m)["name"] for m in q["measures"]]
    if k == "correlation":
        return "How the numbers are linked"
    if k == "points":
        return "Where the rows are"
    if k == "candlestick":
        return f"Price range by {q['grain']}"
    if k == "gantt":
        return f"Timeline by {q['dimension']}"
    if k == "kpi":
        return names[0]
    if k == "gauge":
        return f"{names[0]} against target"
    if k in ("scatter", "hexbin"):
        a, b = (measure(model, m)["column"] for m in q["measures"])
        return f"{b} against {a}"
    if CATALOG[k]["rows"]:
        return f"Spread of {measure(model, q['measures'][0])['column']}" + (f" by {q['dimension']}" if q["dimension"] else "")
    by = f"by {q['grain']}" if q.get("grain") else f"by {q['dimension']}"
    text = (", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]) + f" {by}" + (f" and {q['series']}" if q.get("series") else "")
    if q["sort"] == "asc" and q["dimension"] and not q["series"] and CATALOG[k]["n"][1] == 1:
        text = f"Lowest {text}"
    lead = {"forecast": f"{names[0]} forecast {by}", "cumulative": f"{names[0]} running total", "yoy": f"{names[0]} year on year", "calendar": f"{names[0]} day by day"}
    if k == "bump":
        return f"{q['series']} ranking by {names[0]}"
    if k == "slope":
        return f"{names[0]} by {q['series']}, first and last {q['grain']}"
    if k == "waterfall" and q["grain"]:
        return f"What changed {names[0]} each {q['grain']}"
    return lead.get(k, text)


def raw_columns(model: dict, q: dict) -> list[str]:
    """Columns shown as they are, for the charts that don't use measures."""
    k = q["chart"]
    if k == "points":
        return lat_lon(model)
    if k == "candlestick":
        return [model["date"], *ohlc(model)]
    if k == "gantt":
        return [q["dimension"], *start_end(model)]
    if k == "correlation":
        return number_columns(model)
    return list(dict.fromkeys(([q["dimension"]] if q["dimension"] else []) + [measure(model, m)["column"] for m in q["measures"]]))


def number_columns(model: dict) -> list[str]:
    return [f["name"] for f in model["fields"] if f["role"] == "measure" and not f.get("flag") and f["distinct"] > 2][:10]


def is_stage(f: dict) -> bool:
    return bool(re.search(r"\b(stage|status|step|phase|funnel)\b", words(f["name"]), re.I))
