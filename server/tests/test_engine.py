import numpy as np
import pandas as pd
import pytest

from app.engine.ask import NotUnderstood, parse
from app.engine.cleaning import clean, looks_like_id
from app.engine.dashboard import build_dashboard, compute
from app.engine.insights import build_insights
from app.engine.loader import LoadError, load_table
from app.engine.model import build_model, measure_dax, prepare
from app.engine.query import apply_filters, clean_filters, evaluate, validate, QueryError


def go(text, options=None, name="t.csv"):
    raw, notes = load_table(text.encode() if isinstance(text, str) else text, name)
    df, rep = clean(raw, options)
    return df, rep, build_model(df, rep["types"], rep["formats"])


def actions(rep):
    return {s["action"] for s in rep["steps"]}


def test_amounts_survive_cleaning_exactly():
    df, rep, _ = go("d,sales,profit\n2024-01-01,100,-30\n2024-02-01,200,50\n2024-03-01,300,-5\n")
    assert df["sales"].sum() == 600 and df["profit"].tolist() == [-30, 50, -5]


@pytest.mark.parametrize("cells,expected", [
    (["$1,234.50", "$2,000", "(500)", "$1"], [1234.5, 2000, -500, 1]),
    (["1,23,456", "12,000", "5"], [123456, 12000, 5]),
    (["1.234,56", "10,50", "3.000,00"], [1234.56, 10.5, 3000]),
    (["12%", "50%", "7.5%"], [0.12, 0.5, 0.075]),
    (["₹ 1,000", "Rs. 500", "₹250.75"], [1000, 500, 250.75]),
])
def test_number_formats(cells, expected):
    df, rep, _ = go("k;v\n" + "\n".join(f"a{i};{c}" for i, c in enumerate(cells)))
    assert df["v"].astype(float).tolist() == pytest.approx(expected)


def test_thousands_are_not_read_as_decimal_comma():
    df, _, _ = go("k;v\na;1,234\nb;5,678\n")
    assert df["v"].tolist() == [1234, 5678]
    df, _, _ = go("k;v\na;1.234\nb;2.500\n")
    assert df["v"].tolist() == [1.234, 2.5]


def test_date_orders():
    df, rep, _ = go("d,v\n25/01/2024,1\n03/02/2024,2\n")
    assert df["d"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-25", "2024-02-03"]
    df, rep, _ = go("d,v\n01/25/2024,1\n03/02/2024,2\n")
    assert df["d"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-25", "2024-03-02"]
    df, rep, _ = go("d,v\n01/02/2024,1\n03/02/2024,2\n")
    assert "date_order" in actions(rep)
    df, _, _ = go("d,v\n01/02/2024,1\n03/02/2024,2\n", {"date_order": "dmy"})
    assert df["d"].dt.month.tolist() == [2, 2]
    df, _, _ = go("d,v\n5 Jan 2024,1\nMar 3 2024,2\n")
    assert df["d"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-05", "2024-03-03"]


def test_structure_problems():
    df, rep, _ = go("Quarterly report,,\nRegion,Sales,Notes\nNorth,10,\n north ,5,\nSOUTH,7,\nNorth,10,\n,,\nTotal,32,\n")
    assert list(df.columns) == ["Region", "Sales"]
    assert df["Sales"].sum() == 22  # duplicate North/10 and the Total line are gone
    assert set(df["Region"]) == {"North", "SOUTH"}
    assert {"total_rows", "duplicates", "labels", "empty_columns"} <= actions(rep)
    df, _, _ = go("Region,Sales\nNorth,10\nNorth,10\n", {"remove_duplicates": False})
    assert df["Sales"].sum() == 20


def test_ids_keep_leading_zeros_and_are_not_summed():
    df, _, m = go("Zip Code,Order ID,Sales\n01234,7001,5\n00501,7002,6\n01234,7002,7\n")
    assert df["Zip Code"].tolist()[0] == "01234"
    assert not any(x["name"] == "Total Order ID" for x in m["measures"])
    assert looks_like_id("customerId") and not looks_like_id("Number of Orders") and not looks_like_id("Invoice Amount")


def test_missing_numbers_are_not_invented():
    df, rep, m = go("r,sales\na,10\nb,\nc,30\n")
    assert df["sales"].isna().sum() == 1
    assert evaluate(prepare(df, m), m, "sum:sales") == 40
    assert evaluate(prepare(go("r,sales\na,10\nb,\nc,30\n", {"fill_numbers": "median"})[0], m), m, "sum:sales") == 60


def test_bad_files():
    for content, name in ((b"", "a.csv"), (b"a,b\n", "a.csv"), (b"PK\x03\x04junk", "a.xlsx"), (b"x", "a.pdf"), (b"\x00\x01\x02", "a.csv")):
        with pytest.raises(LoadError):
            load_table(content, name)
    with pytest.raises(LoadError):
        load_table(b"a\n" + b"1\n" * 50, "a.csv", max_rows=10)


def test_xlsx(tmp_path):
    p = tmp_path / "a.xlsx"
    pd.DataFrame({"Date": pd.date_range("2024-01-01", periods=40), "Revenue": np.arange(40) * 1.5, "City": ["X", "Y"] * 20}).to_excel(p, index=False)
    df, rep, m = go(p.read_bytes(), name="a.xlsx")
    assert rep["types"] == {"Date": "date", "Revenue": "number", "City": "text"} and m["date"] == "Date"
    assert df["Revenue"].sum() == pytest.approx(np.arange(40).sum() * 1.5)


@pytest.fixture(scope="module")
def sales():
    rng = np.random.default_rng(0)
    n = 3000
    days = pd.Timestamp("2023-01-01") + pd.to_timedelta(rng.integers(0, 700, n), unit="D")
    sales = rng.gamma(2, 100, n).round(2)
    region = rng.choice(["North", "South", "East", "West"], n, p=[.5, .2, .2, .1])
    d = pd.DataFrame({"Order ID": rng.integers(1000, 2500, n), "Order Date": days.strftime("%Y-%m-%d"), "Region": region,
                      "Product": rng.choice([f"Item {i}" for i in range(60)], n), "Sales": sales,
                      "Quantity": rng.integers(1, 9, n), "Profit": (sales * np.where(region == "West", -.1, .3)).round(2)})
    df, rep, m = go(d.to_csv(index=False))
    return d, prepare(df, m), rep, m


def test_measures_match_an_independent_calculation(sales):
    d, df, rep, m = sales
    assert evaluate(df, m, "sum:Sales") == pytest.approx(d.Sales.sum())
    assert evaluate(df, m, "ratio:margin") == pytest.approx(d.Profit.sum() / d.Sales.sum())
    assert evaluate(df, m, "ratio:aov") == pytest.approx(d.Sales.sum() / d["Order ID"].nunique())
    by = evaluate(df, m, "ratio:margin", [df["Region"]])
    g = d.groupby("Region")[["Profit", "Sales"]].sum()
    for r in g.index:
        assert by[r] == pytest.approx(g.Profit[r] / g.Sales[r])


def test_dashboard_and_filters(sales):
    d, df, rep, m = sales
    tiles = build_dashboard(df, m)
    f = clean_filters(m, {"values": {"Region": ["North"]}, "from": "2023-03-01", "to": "2023-12-31"})
    res = compute(apply_filters(df, m, f), m, tiles, f)
    assert not [t["error"] for t in res if t["error"]]
    x = d[(d.Region == "North") & (d["Order Date"] >= "2023-03-01") & (d["Order Date"] <= "2023-12-31")]
    kpi = next(t for t in res if t["query"]["chart"] == "kpi")
    assert kpi["data"]["value"] == pytest.approx(x.Sales.sum())
    line = next(t for t in res if t["query"]["chart"] == "line")
    assert sum(r["m0"] for r in line["data"]["rows"]) == pytest.approx(x.Sales.sum())
    full = compute(df, m, tiles, clean_filters(m, None))
    st = next(t for t in full if t["query"]["chart"] == "stacked")
    assert sum(v for r in st["data"]["rows"] for k, v in r.items() if k != "label" and v) == pytest.approx(d.Sales.sum())


def test_insights_find_the_loss_maker(sales):
    _, df, rep, m = sales
    text = " ".join(i["title"] + i["detail"] for i in build_insights(df, m, rep["steps"]))
    assert "West" in text and "margin" in text


@pytest.mark.parametrize("question,expect,flt", [
    ("top 5 products by profit", {"chart": "bar", "measures": ["sum:Profit"], "dimension": "Product", "top": 5}, {}),
    ("What are total sales in North?", {"chart": "kpi", "measures": ["sum:Sales"]}, {"Region": ["North"]}),
    ("monthly sales trend", {"chart": "line", "grain": "month", "measures": ["sum:Sales"]}, {}),
    ("which region has the worst profit margin", {"chart": "bar", "dimension": "Region", "measures": ["ratio:margin"], "sort": "asc"}, {}),
    ("how many orders per region", {"measures": ["distinct:Order ID"], "dimension": "Region"}, {}),
    ("sales by region by month", {"chart": "stacked", "grain": "month", "series": "Region"}, {}),
    ("average order value", {"chart": "kpi", "measures": ["ratio:aov"]}, {}),
])
def test_ask(sales, question, expect, flt):
    _, df, _, m = sales
    q, f = parse(question, df, m)
    assert {k: q[k] for k in expect} == expect
    assert f["values"] == flt


def test_ask_year_and_nonsense(sales):
    _, df, _, m = sales
    q, f = parse("sales by region in 2023", df, m)
    assert (f["from"], f["to"]) == ("2023-01-01", "2023-12-31")
    with pytest.raises(NotUnderstood):
        parse("tell me a joke", df, m)


def test_untrusted_queries_are_rejected(sales):
    m = sales[3]
    for q in ({"measures": ["nope"]}, {"chart": "bar", "measures": ["sum:Sales"], "dimension": "x] )"}, {"chart": "exec", "measures": ["rows"]}, {"chart": "line", "measures": ["rows"]}):
        with pytest.raises(QueryError):
            validate(m, q)


@pytest.mark.parametrize("csv", ["a\n1\n2\n3\n", "name\nx\ny\nz\n", "d\n2024-01-01\n2024-01-02\n", "a,b\nx,y\n", "x,y\n,5\n3,\n", "Total Sales,Data,Date\n5,a,2024-01-01\n6,b,2024-05-01\n"])
def test_odd_shapes_never_crash(csv):
    df, rep, m = go(csv)
    p = prepare(df, m)
    res = compute(p, m, build_dashboard(p, m), clean_filters(m, None))
    assert res and not [t["error"] for t in res if t["error"]]
    build_insights(p, m, rep["steps"])
    names = [x["name"].lower() for x in m["measures"]] + [c.lower() for c in df.columns]
    assert len(names) == len(set(names))
    for x in m["measures"]:
        assert measure_dax(m, x)


def test_single_currency_applies_to_other_money_columns():
    _, _, m = go("Region,Sales,Profit,Units\nA,$10,3,1\nB,$20,4,2\nC,$5,1,9\n")
    styles = {x["name"]: x["format"]["style"] for x in m["measures"]}
    assert styles["Total Profit"] == "currency" and styles["Total Units"] == "number"


def test_start_page_example_is_what_the_engine_does():
    """web/src/Transform.jsx shows this file and these results. Change both together."""
    text = ('Date,Region,Sales\n25/01/2024,North,"$1,240.00"\n26/01/2024,South,985.5\n26/01/2024,South,985.5\n26/01/2024,NORTH,$640\n'
            '28/01/2024,West,"$1,815.00"\n29/01/2024,East ,"1,320"\n31/01/2024,SOUTH,760\nTotal,,"$7,746.00"\n')
    raw, _ = load_table(text.encode(), "x.csv", 1000)
    df, report = clean(raw)
    assert df.groupby("Region")["Sales"].sum().to_dict() == {"North": 1880, "South": 1745.5, "West": 1815, "East": 1320}
    assert len(df) == 6 and df["Sales"].sum() == 6760.5
    steps = {s["action"]: s for s in report["steps"]}
    assert ["NORTH", "North"] in steps["labels"]["examples"] and ["$1,240.00", "1,240"] in steps["numbers"]["examples"]
    assert steps["dates"]["examples"][0] == ["25/01/2024", "25 Jan 2024"]
    assert report["fixes"] == 2 + 4 + 2
