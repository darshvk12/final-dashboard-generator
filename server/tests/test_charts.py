"""Every chart type, and dashboards built from the person's answers."""
import io
import json
import zipfile

import numpy as np
import pandas as pd
import pytest

from app.engine import ask
from app.engine.charts import CATALOG
from app.engine.dashboard import Picks, build_dashboard, catalogue, compute, plan, read_goal
from app.engine.model import prepare
from app.engine.powerbi import build_zip
from app.engine.query import clean_filters, query_dax, run, validate
from tests.test_api import client, up
from tests.test_engine import go

GOALS = {"problem": "", "use": "track", "questions": [], "measures": [], "dimensions": [], "charts": [], "target": None, "size": "standard", "style": "mixed"}


@pytest.fixture(scope="module")
def shop():
    rng = np.random.default_rng(3)
    n = 3000
    start = pd.Timestamp("2022-01-01") + pd.to_timedelta(rng.integers(0, 1000, n), unit="D")
    o = rng.uniform(90, 110, n).round(2)
    d = pd.DataFrame({"Order ID": np.arange(n), "Order Date": start.strftime("%Y-%m-%d"), "Due Date": (start + pd.to_timedelta(rng.integers(1, 40, n), unit="D")).strftime("%Y-%m-%d"),
                      "Country": rng.choice(["India", "United States", "Germany", "Brazil"], n), "Category": rng.choice(list("ABCDEFGH"), n), "Stage": rng.choice(["Lead", "Demo", "Won"], n, p=[.6, .3, .1]),
                      "Sales": rng.gamma(2, 60, n).round(2), "Cost": rng.gamma(2, 40, n).round(2), "Units": rng.integers(1, 9, n), "Latitude": rng.uniform(-60, 70, n).round(4), "Longitude": rng.uniform(-170, 170, n).round(4),
                      "Open": o, "High": o + 3, "Low": o - 3, "Close": (o + rng.uniform(-2, 2, n)).round(2)})
    df, rep, m = go(d.to_csv(index=False))
    return d, prepare(df, m), rep, m, df


def test_every_chart_type_works_on_data_that_has_everything(shop):
    d, df, rep, m, _ = shop
    cat = catalogue(df, m)
    assert not {c["id"]: c["missing"] for c in cat["charts"] if c["missing"]}
    for c in cat["charts"]:
        data = run(df, m, c["query"])
        assert data.get("value") is not None if c["id"] in ("kpi", "gauge") else data["rows"], c["id"]
        json.dumps(data, allow_nan=False)
        assert query_dax(m, c["query"], clean_filters(m, None)).startswith("EVALUATE"), c["id"]
        assert validate(m, c["query"]) == c["query"]
        empty = run(df.iloc[:0], m, c["query"]) if c["id"] not in ("map", "forecast", "waterfall") else {}
        json.dumps(empty, allow_nan=False)


@pytest.mark.parametrize("csv", ["a\n1\n2\n3\n", "name\nx\ny\nz\n", "d\n2024-01-01\n2024-01-02\n", "x,y\n,5\n3,\n", "Region,Loss\nN,-5\nS,-7\nE,3\n", "D,V\n2024-01-01,5\n2024-02-01,5\n2024-03-01,5\n"])
def test_unsuitable_charts_say_why_and_suitable_ones_run(csv):
    df, rep, m = go(csv)
    p = prepare(df, m)
    for c in catalogue(p, m)["charts"]:
        assert bool(c["missing"]) != bool(c["query"])
        if c["query"]:
            try:
                json.dumps(run(p, m, c["query"]), allow_nan=False)
            except ValueError as e:
                assert "JSON" not in str(e)
    for size in ("short", "detailed"):
        tiles, _ = plan(p, m, {**GOALS, "size": size, "style": "advanced", "charts": ["sankey", "map"]})
        assert tiles and not [t["error"] for t in compute(p, m, tiles, clean_filters(m, None)) if t["error"]]


def test_chart_numbers_match_independent_sums(shop):
    d, df, rep, m, _ = shop
    q = lambda kind, **k: run(df, m, validate(m, {"chart": kind, "measures": ["sum:Sales"], **k}))  # noqa: E731
    total = d.Sales.sum()
    month = d.groupby(d["Order Date"].str[:7]).Sales.sum()
    assert q("cumulative", grain="month")["rows"][-1]["m0"] == pytest.approx(total)
    par = q("pareto", dimension="Category")["rows"]
    assert par[-1]["c"] == pytest.approx(1) and [r["m0"] for r in par] == sorted((r["m0"] for r in par), reverse=True)
    for kind in ("sankey", "matrix", "heatmap", "stacked100", "marimekko"):
        got = q(kind, dimension="Category", series="Country")["rows"]
        assert sum(v for r in got for k, v in r.items() if k != "label" and v) == pytest.approx(total)
    y = q("yoy", grain="month")
    assert y["rows"][2]["s1"] == pytest.approx(month["2023-03"])
    w = q("waterfall", grain="month")["rows"]
    assert w[0]["m0"] + sum(r["m0"] for r in w if r["kind"] == "step") == pytest.approx(w[-1]["m0"])
    box = next(r for r in q("boxplot", dimension="Country")["rows"] if r["label"] == "India")
    v = d[d.Country == "India"].Sales
    assert (box["q1"], box["median"], box["q3"]) == pytest.approx(tuple(v.quantile([.25, .5, .75])))
    geo = q("map", dimension="Country")["rows"]
    assert {r["label"]: r["geo"] for r in geo}["India"] == "356" and sum(r["m0"] for r in geo) == pytest.approx(total)
    c = run(df, m, validate(m, {"chart": "correlation"}))
    names = [s["name"] for s in c["series"]]
    assert c["rows"][names.index("Sales")][f"s{names.index('Cost')}"] == pytest.approx(d.Sales.corr(d.Cost), abs=1e-5)
    t = q("gauge", target={"value": total / 2, "per": "all"})["target"]
    assert t["share"] == pytest.approx(2) and t["actual"] == pytest.approx(total)


def test_forecast_continues_a_clear_trend():
    days = pd.date_range("2021-01-01", "2023-12-31")
    k = (days.year - 2021) * 12 + days.month
    df, rep, m = go(pd.DataFrame({"Date": days.strftime("%Y-%m-%d"), "Sales": (100 + 10 * k) / days.days_in_month}).to_csv(index=False))
    r = run(prepare(df, m), m, validate(m, {"chart": "forecast", "measures": ["sum:Sales"], "grain": "month"}))["rows"]
    nxt = next(x for x in r if x["label"] == "2024-01")
    assert nxt["f"] == pytest.approx(470, rel=0.05) and nxt["lo"] <= nxt["f"] <= nxt["hi"] and nxt["m0"] is None


def test_answers_shape_the_dashboard(shop):
    d, df, rep, m, _ = shop
    g = {**GOALS, "problem": "I need to know which category sells the most units and how cost changes monthly.", "questions": ["trend", "next", "share"], "measures": ["sum:Units"],
         "charts": ["treemap"], "target": {"measure": "sum:Units", "value": 9000.0, "per": "year"}}
    tiles, notes = plan(df, m, g)
    kinds = [t["query"]["chart"] for t in tiles]
    assert tiles[0]["query"]["measures"] == ["sum:Units"] and tiles[0]["query"]["target"]["value"] == 9000
    assert "treemap" in kinds and "forecast" in kinds and "line" in kinds
    asked = [t for t in tiles if t["why"].startswith("You asked")]
    assert any(t["query"]["dimension"] == "Category" for t in asked) and any(t["query"]["measures"] == ["sum:Cost"] and t["query"]["grain"] == "month" for t in asked)
    assert all(t["why"] for t in tiles)
    small, big = (len(plan(df, m, {**GOALS, "size": s})[0]) for s in ("short", "detailed"))
    assert small < big
    simple = {t["query"]["chart"] for t in plan(df, m, {**GOALS, "style": "simple", "questions": ["trend", "share", "unusual", "related", "flow"], "size": "detailed"})[0]}
    assert not simple & {"violin", "chord", "network", "stream", "marimekko", "bump", "parallel"}


def test_reading_a_problem_statement(shop):
    _, df, rep, m, _ = shop
    r = read_goal("We want to see sales trends by country, find outliers and forecast next year. What is the weather like?", df, m)
    assert {"trend", "unusual", "next"} <= set(r["questions"]) and "sum:Sales" in r["measures"] and "Country" in r["dimensions"]
    assert any("weather" in u for u in r["unread"])
    r = read_goal("Where are we heading?", df, m)
    assert r["questions"] == ["next"] and not r["unread"]


@pytest.mark.parametrize("text,chart,dim,series", [("sales by category as a pie chart", "pie", "Category", None), ("treemap of sales by country", "treemap", "Country", None), ("sankey of sales by country and category", "sankey", "Country", "Category"),
                                                   ("heatmap of units by category and country", "heatmap", "Category", "Country"), ("forecast sales", "forecast", None, None), ("sales by country and category", "stacked", "Country", "Category")])
def test_questions_can_name_a_chart(shop, text, chart, dim, series):
    q, _ = ask.parse(text, shop[1], shop[3])
    assert (q["chart"], q["dimension"], q["series"]) == (chart, dim, series)


def test_power_bi_export_covers_every_chart(shop):
    d, df, rep, m, raw = shop
    p = Picks(df, m)
    for kinds in [list(CATALOG)[i:i + 18] for i in range(0, len(CATALOG), 18)]:
        tiles = [{"id": k, "title": k, "query": p.query(k), "wide": False} for k in kinds]
        z = zipfile.ZipFile(io.BytesIO(build_zip("Shop", raw, m, tiles)))
        vis = [json.loads(z.read(n)) for n in z.namelist() if n.endswith("visual.json")]
        assert vis and all(None not in [x for r in v["visual"]["query"]["queryState"].values() for x in r["projections"]] for v in vis)
        assert "Power BI has no" in z.read("README.txt").decode()


def test_goals_through_the_api():
    c = client("pro")
    d = up(c)
    before = c.post(f"/api/datasets/{d}/dashboard", json={}).json()["tiles"]
    assert len(c.get(f"/api/datasets/{d}/charts").json()["charts"]) == len(CATALOG)
    r = c.post(f"/api/datasets/{d}/goals", json={"problem": "Which region sells the most?", "measures": ["nope"], "dimensions": ["Region"], "size": "short"})
    assert r.status_code == 200, r.text
    info = c.get(f"/api/datasets/{d}").json()
    assert info["report"]["goals"]["measures"] == [] and info["report"]["goals"]["dimensions"] == ["Region"]
    tiles = c.post(f"/api/datasets/{d}/dashboard", json={}).json()["tiles"]
    assert any("You asked" in t.get("why", "") for t in tiles) and not any(t["error"] for t in tiles)
    keep = [{k: t[k] for k in ("id", "title", "query", "wide", "why")} for t in tiles]
    c.patch(f"/api/datasets/{d}", json={"tiles": keep})
    assert c.post(f"/api/datasets/{d}/dashboard", json={}).json()["tiles"][0]["why"]
    token = c.post(f"/api/datasets/{d}/share").json()["share_token"]
    assert not any("why" in t for t in c.post(f"/api/shared/{token}/dashboard", json={}).json()["tiles"])
    assert "goals" not in c.get(f"/api/shared/{token}").text
    c.post(f"/api/datasets/{d}/clean", json={})
    assert c.get(f"/api/datasets/{d}").json()["report"]["goals"]["dimensions"] == ["Region"]
    c.post(f"/api/datasets/{d}/rebuild", json={"automatic": True})
    assert len(c.post(f"/api/datasets/{d}/dashboard", json={}).json()["tiles"]) == len(before)
    for bad in ({"size": "huge"}, {"problem": "x" * 1001}, {"target": {"value": -1}}):
        assert c.post(f"/api/datasets/{d}/goals", json=bad).status_code == 422
    assert client().get(f"/api/datasets/{d}/charts").status_code == 404


def test_other_dashboards_are_unchanged_without_answers(shop):
    tiles = build_dashboard(shop[1], shop[3])
    assert all(t["query"]["chart"] in ("kpi", "line", "bar", "stacked", "scatter", "histogram") for t in tiles)
