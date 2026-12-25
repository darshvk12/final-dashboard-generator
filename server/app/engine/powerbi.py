"""Export the dataset as a Power BI project: cleaned data, Date table, relationship, measures and report pages."""
from __future__ import annotations

import io
import json
import re
import uuid
import zipfile

import pandas as pd

from .charts import CATALOG
from .model import DATE_KEY, derived_dax, TABLE, date_table_dax, format_string, measure, measure_dax, with_column_measures

_NS = uuid.UUID("6f0f5f0e-6a8b-4d0e-9d1c-0d6a4a0f7b11")


def _id(*parts: str) -> str:
    return str(uuid.uuid5(_NS, "/".join(parts)))


def _q(name: str) -> str:
    """TMDL object name."""
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) else "'" + name.replace("'", "''") + "'"


def _m_text(v: str) -> str:
    return '"' + v.replace('"', '""').replace("#(", "#(#)(") + '"'


def _indent(text: str, tabs: int) -> str:
    return "\n".join("\t" * tabs + line if line else "" for line in text.split("\n"))


def export_frame(df: pd.DataFrame, model: dict) -> pd.DataFrame:
    out = df.copy()
    for f in model["fields"]:
        if f["type"] == "date":
            out[f["name"]] = out[f["name"]].dt.strftime("%Y-%m-%dT%H:%M:%S" if f.get("has_time") else "%Y-%m-%d")
    if model["date"]:
        out[DATE_KEY] = df[model["date"]].dt.strftime("%Y-%m-%d")
    return out


def _columns(model: dict) -> list[tuple[str, str, dict | None]]:
    kinds = {"integer": "int64", "number": "double", "text": "string"}
    cols = [(f["name"], kinds.get(f["type"], "dateTime"), f) for f in model["fields"]]
    return cols + ([(DATE_KEY, "dateTime", None)] if model["date"] else [])


def _data_tmdl(model: dict, seed: str) -> str:
    lines = [f"table {TABLE}", f"\tlineageTag: {_id(seed, 'table')}", ""]
    for m in model["measures"]:
        dax = measure_dax(model, m)
        lines += [f"\t/// {m['description']}"]
        if "\n" in dax:
            lines += [f"\tmeasure {_q(m['name'])} =", _indent(dax, 3)]
        else:
            lines += [f"\tmeasure {_q(m['name'])} = {dax}"]
        lines += [f"\t\tformatString: {format_string(m['format'])}", f"\t\tlineageTag: {_id(seed, 'm', m['id'])}", ""]
    for name, kind, f in _columns(model):
        lines += [f"\tcolumn {_q(name)}", f"\t\tdataType: {kind}"]
        if name == DATE_KEY:
            lines += ["\t\tisHidden"]
        if kind == "dateTime":
            lines += ["\t\tformatString: General Date" if f and f.get("has_time") else "\t\tformatString: Short Date"]
        lines += [f"\t\tlineageTag: {_id(seed, 'c', name)}", "\t\tsummarizeBy: none", f"\t\tsourceColumn: {name}", ""]
    for f in model.get("derived_used", []):
        kind = {"integer": "int64", "number": "double"}.get(f["type"], "string")
        lines += [f"\tcolumn {_q(f['name'])} = {derived_dax(f)}", f"\t\tdataType: {kind}", f"\t\tlineageTag: {_id(seed, 'c', f['name'])}", "\t\tsummarizeBy: none", ""]
    mtypes = {"int64": "Int64.Type", "double": "type number", "string": "type text", "dateTime": "type datetime"}
    cols = _columns(model)
    pairs = ", ".join(f"{{{_m_text(n)}, {'type date' if n == DATE_KEY else mtypes[k]}}}" for n, k, _ in cols)
    lines += [
        f"\tpartition {TABLE} = m", "\t\tmode: import", "\t\tsource =", _indent(
            "let\n"
            f"    Source = Csv.Document(File.Contents(DataFile), [Delimiter = \",\", Columns = {len(cols)}, Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),\n"
            "    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),\n"
            "    Blanks = Table.ReplaceValue(Headers, \"\", null, Replacer.ReplaceValue, Table.ColumnNames(Headers)),\n"
            f"    Typed = Table.TransformColumnTypes(Blanks, {{{pairs}}}, \"en-US\")\nin\n    Typed", 4), ""]
    return "\n".join(lines)


def _date_tmdl(model: dict, seed: str) -> str:
    lines = ["table Date", f"\tlineageTag: {_id(seed, 'date')}", "\tdataCategory: Time", ""]
    for name, kind, extra in (("Date", "dateTime", ["isKey", "formatString: Short Date"]), ("Year", "int64", ["formatString: 0"]), ("Quarter", "string", []),
                              ("Month Number", "int64", ["isHidden", "formatString: 0"]), ("Month", "string", ["sortByColumn: 'Month Number'"]),
                              ("Year Month", "string", []), ("Year Quarter", "string", []), ("Week Start", "dateTime", ["formatString: Short Date"]), ("Weekday", "string", [])):
        flags = [x for x in extra if x.startswith("is")]
        props = [x for x in extra if not x.startswith("is")]
        lines += [f"\tcolumn {_q(name)}", f"\t\tdataType: {kind}", *(f"\t\t{x}" for x in flags), *(f"\t\t{x}" for x in props if x.startswith("format")),
                  f"\t\tlineageTag: {_id(seed, 'd', name)}", "\t\tsummarizeBy: none", "\t\tisNameInferred", "\t\tisDataTypeInferred" if name != "Date" else "",
                  f"\t\tsourceColumn: [{name}]", *(f"\t\t{x}" for x in props if x.startswith("sort")), ""]
    lines = [x for i, x in enumerate(lines) if x or (i and lines[i - 1])]
    lines += ["\tpartition Date = calculated", "\t\tmode: import", "\t\tsource =", _indent(date_table_dax(model), 4), ""]
    return "\n".join(lines)


def _visual(name: str, kind: str, x: int, y: int, w: int, h: int, z: int, query: dict | None, title: str | None, sort: dict | None = None) -> dict:
    v: dict = {"visualType": kind, "drillFilterOtherVisuals": True}
    if query:
        v["query"] = {"queryState": query, **({"sortDefinition": sort} if sort else {})}
    if title:
        lit = lambda s: {"expr": {"Literal": {"Value": s}}}  # noqa: E731
        v["visualContainerObjects"] = {"title": [{"properties": {"show": lit("true"), "text": lit("'" + title.replace("'", "''") + "'")}}]}
    return {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.0.0/schema.json",
            "name": name, "position": {"x": x, "y": y, "z": z, "width": w, "height": h, "tabOrder": z}, "visual": v}


# The Power BI visual for each chart, and whether it draws the same thing or only the closest match.
VISUALS = {
    "bar": ("clusteredBarChart", True), "column": ("clusteredColumnChart", True), "grouped": ("clusteredColumnChart", True), "stacked": ("columnChart", True), "stacked_bar": ("barChart", True),
    "stacked100": ("hundredPercentStackedColumnChart", True), "line": ("lineChart", True), "multiline": ("lineChart", True), "area": ("areaChart", True), "stacked_area": ("stackedAreaChart", True),
    "area100": ("hundredPercentStackedAreaChart", True), "donut": ("donutChart", True), "pie": ("pieChart", True), "treemap": ("treemap", True), "funnel": ("funnel", True), "table": ("tableEx", True),
    "matrix": ("pivotTable", True), "bubble": ("scatterChart", True), "combo": ("lineClusteredColumnComboChart", True), "map": ("filledMap", True), "tree": ("decompositionTreeVisual", True),
    "gauge": ("gauge", False), "bump": ("ribbonChart", False), "heatmap": ("pivotTable", False), "sunburst": ("treemap", False), "marimekko": ("hundredPercentStackedColumnChart", False),
    "lollipop": ("clusteredBarChart", False), "bullet": ("clusteredBarChart", False), "dumbbell": ("clusteredBarChart", False), "butterfly": ("clusteredBarChart", False), "pareto": ("clusteredColumnChart", False),
    "radar": ("clusteredColumnChart", False), "rose": ("clusteredColumnChart", False), "radial": ("clusteredBarChart", False), "parallel": ("tableEx", False), "wordcloud": ("treemap", False),
    "waffle": ("donutChart", False), "step": ("lineChart", False), "multiples": ("lineChart", False), "slope": ("lineChart", False), "stream": ("stackedAreaChart", False), "cumulative": ("lineChart", False),
    "yoy": ("lineChart", False), "forecast": ("lineChart", False), "calendar": ("lineChart", False), "waterfall": ("clusteredColumnChart", False), "sankey": ("pivotTable", False), "chord": ("pivotTable", False),
    "network": ("pivotTable", False)}


def _chart_notes(tiles: list[dict]) -> str:
    """Tell the person which charts look different in Power BI, instead of letting them find out."""
    kinds = list(dict.fromkeys(t["query"]["chart"] for t in tiles if t["query"]["chart"] != "kpi"))
    near = [CATALOG[k]["label"] for k in kinds if k in VISUALS and not VISUALS[k][1]]
    none = [CATALOG[k]["label"] for k in kinds if k not in VISUALS]
    out = ""
    if near:
        out += "\nPower BI has no exact match for these, so the closest visual shows the same measure:\n- " + "\n- ".join(near) + "\n"
    if none:
        out += "\nThese are only in the web dashboard, because Power BI has no built-in visual for them:\n- " + "\n- ".join(none) + "\n"
    if len([t for t in tiles if t["query"]["chart"] in VISUALS]) > 20:
        out += "\nThe report page holds the first 20 charts.\n"
    return out


def _report(model: dict, tiles: list[dict], put) -> None:
    """One page with the same charts as the web dashboard."""
    def m_field(mid):
        n = measure(model, mid)["name"]
        return {"field": {"Measure": {"Expression": {"SourceRef": {"Entity": TABLE}}, "Property": n}}, "queryRef": f"{TABLE}.{n}", "nativeQueryRef": n}

    def c_field(table, col):
        return {"field": {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": col}}, "queryRef": f"{table}.{col}", "nativeQueryRef": col, "active": True}

    grains = {"day": "Date", "week": "Week Start", "quarter": "Year Quarter", "month": "Year Month", "year": "Year"}
    visuals = []
    kpis = [t for t in tiles if t["query"]["chart"] == "kpi"][:5]
    charts = [t for t in tiles if t["query"]["chart"] in VISUALS][:20]
    gap, width = 16, 1280
    if kpis:
        w = (width - gap * (len(kpis) + 1)) // len(kpis)
        for i, t in enumerate(kpis):
            visuals.append(_visual(f"kpi{i}", "card", gap + i * (w + gap), gap, w, 110, i, {"Values": {"projections": [m_field(t["query"]["measures"][0])]}}, None))
    y = 142 if kpis else gap
    col = 0
    for i, t in enumerate(charts):
        q = t["query"]
        w = width - 2 * gap if t["wide"] else (width - 3 * gap) // 2
        if t["wide"] and col:
            y, col = y + 296, 0
        visual, same = VISUALS[q["chart"]]
        axis = c_field("Date", grains[q["grain"]]) if q["grain"] else c_field(TABLE, q["dimension"]) if q["dimension"] else None
        ms = [m_field(m) for m in q["measures"]]
        split = [c_field(TABLE, q["series"])] if q["series"] else []
        roles = {"tableEx": {"Values": [axis, *ms]}, "pivotTable": {"Rows": [axis], "Columns": split, "Values": ms}, "treemap": {"Group": [axis], "Details": split, "Values": ms},
                 "scatterChart": {"Category": [axis], "X": ms[:1], "Y": ms[1:2], "Size": ms[2:3]}, "lineClusteredColumnComboChart": {"Category": [axis], "Y": ms[:1], "Y2": ms[1:]},
                 "gauge": {"Y": ms}, "decompositionTreeVisual": {"Analyze": ms, "ExplainBy": [axis, *split]},
                 "filledMap": {"Category": [axis], "Size": ms}}.get(visual, {"Category": [axis], "Series": split, "Y": ms})
        state = {k: {"projections": v} for k, v in roles.items() if v}
        name = t["title"] if same else " and ".join(measure(model, m)["name"] for m in q["measures"]) + (f" by {q['grain'] or q['dimension']}" if axis else "") + (f" and {q['series']}" if split else "")
        sort = None if visual in ("gauge", "decompositionTreeVisual", "filledMap", "pivotTable") else {"sort": [
            {"field": axis["field"] if q["grain"] else ms[0]["field"], "direction": "Ascending" if q["grain"] or q["sort"] == "asc" else "Descending"}]}
        visuals.append(_visual(f"chart{i}", visual, gap + col * (w + gap), y, w, 280, 10 + i, state, name, sort))
        if t["wide"] or col:
            y, col = y + 296, 0
        else:
            col = 1
    height = max(720, y + (296 if col else 0))
    base = "Dashboard.Report/definition/"
    root = "https://developer.microsoft.com/json-schemas/fabric/item/report/"
    put("Dashboard.Report/definition.pbir", {"$schema": root + "definitionProperties/2.0.0/schema.json", "version": "4.0",
                                             "datasetReference": {"byPath": {"path": "../Dashboard.SemanticModel"}}})
    put(base + "version.json", {"$schema": root + "definition/versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    put(base + "report.json", {"$schema": root + "definition/report/2.0.0/schema.json", "themeCollection": {}})
    put(base + "pages/pages.json", {"$schema": root + "definition/pagesMetadata/1.0.0/schema.json", "pageOrder": ["dashboard"], "activePageName": "dashboard"})
    put(base + "pages/dashboard/page.json", {"$schema": root + "definition/page/2.0.0/schema.json", "name": "dashboard", "displayName": "Dashboard",
                                             "displayOption": "FitToWidth", "height": height, "width": width})
    for v in visuals:
        put(f"{base}pages/dashboard/visuals/{v['name']}/visual.json", v)


def measures_script(model: dict) -> str:
    """All measures as one script for DAX query view."""
    out = ["DEFINE"]
    for m in model["measures"]:
        out += [f"    // {m['description']}", f"    MEASURE '{TABLE}'[{m['name']}] =", _indent(measure_dax(model, m), 0).replace("\n", "\n        ").join(["        ", ""]), ""]
    names = [m["name"] for m in model["measures"] if m["kind"] not in ("ytd", "prev_month", "mom", "prev_year", "yoy")]
    return "\n".join(out) + "\nEVALUATE\nROW (\n" + ",\n".join(f'    "{n}", [{n}]' for n in names) + "\n)\n"


README = """{name}: Power BI project

1. Extract the whole ZIP to a folder. Don't open it from inside the ZIP.
2. Open Dashboard.pbip in Power BI Desktop (a recent version is needed).
3. Choose Transform data > Edit parameters, and set DataFile to the full path of
   Data.csv in the folder you extracted, for example C:\\Reports\\{slug}\\Data.csv
4. Select Apply changes, or Refresh.

What's inside
- Data.csv               your cleaned data
- Dashboard.pbip         opens the project
- Dashboard.SemanticModel  tables, relationship and {n} DAX measures
- Dashboard.Report       a report page with your charts
- measures.dax           every measure as text, to paste into DAX query view
"""


def build_zip(name: str, df: pd.DataFrame, model: dict, tiles: list[dict]) -> bytes:
    model = with_column_measures(model, [t["query"] for t in tiles])
    seed = name
    slug = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-") or "dashboard"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def put(path, content):
            z.writestr(path, json.dumps(content, indent=2, ensure_ascii=False) if isinstance(content, dict) else content)

        def platform(kind):
            return {"$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
                    "metadata": {"type": kind, "displayName": name[:100]}, "config": {"version": "2.0", "logicalId": _id(seed, kind)}}

        put("Data.csv", "\ufeff" + export_frame(df, model).to_csv(index=False))
        put("measures.dax", measures_script(model))
        put("README.txt", README.format(name=name, slug=slug, n=len(model["measures"])) + _chart_notes(tiles))
        put("Dashboard.pbip", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json", "version": "1.0",
                               "artifacts": [{"report": {"path": "Dashboard.Report"}}], "settings": {"enableAutoRecovery": True}})
        sm = "Dashboard.SemanticModel/"
        put(sm + ".platform", platform("SemanticModel"))
        put(sm + "definition.pbism", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json", "version": "4.2", "settings": {}})
        put(sm + "definition/database.tmdl", "database\n\tcompatibilityLevel: 1600\n")
        refs = f"ref table {TABLE}\n" + ("ref table Date\n" if model["date"] else "")
        put(sm + "definition/model.tmdl", "model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n\tsourceQueryCulture: en-US\n\n"
            "annotation __PBI_TimeIntelligenceEnabled = 0\n\n" + refs)
        put(sm + "definition/expressions.tmdl", f"/// Full path of Data.csv on your computer\nexpression DataFile = \"C:\\\\Reports\\\\{slug}\\\\Data.csv\" meta [IsParameterQuery=true, Type=\"Text\", IsParameterQueryRequired=true]\n".replace("\\\\", "\\")
            + f"\tlineageTag: {_id(seed, 'param')}\n")
        put(sm + f"definition/tables/{TABLE}.tmdl", _data_tmdl(model, seed))
        if model["date"]:
            put(sm + "definition/tables/Date.tmdl", _date_tmdl(model, seed))
            put(sm + "definition/relationships.tmdl", f"relationship {_id(seed, 'rel')}\n\tfromColumn: {TABLE}.{DATE_KEY}\n\ttoColumn: Date.Date\n")
        put("Dashboard.Report/.platform", platform("Report"))
        _report(model, tiles, put)
    return buf.getvalue()
