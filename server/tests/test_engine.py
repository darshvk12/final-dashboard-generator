import datetime as dt

import numpy as np
import pandas as pd
import pytest

from app.engine import ask, cleaning, shapes
from app.engine.ask import NotUnderstood, parse
from app.engine.cleaning import clean, looks_like_id
from app.engine.dashboard import build_dashboard, compute
from app.engine.insights import build_insights
from app.engine.loader import LoadError, load_table
from app.engine.model import measure, build_model, measure_dax, prepare
from app.engine.query import apply_filters, clean_filters, evaluate, query_dax, run, validate, QueryError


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


def test_a_percent_sign_beside_plain_decimals():
    # The same scale written two ways: 0.09% sits among 0.05s
    df, rep, _ = go("k;v\n" + "\n".join(f"a{i};{c}" for i, c in enumerate(["0.05", "0.09%", "0.07", "0.045%", "0.06"])))
    assert df["v"].tolist() == pytest.approx([0.05, 0.09, 0.07, 0.045, 0.06]) and "mixed_percent" in actions(rep)
    df, _, _ = go("k;v\n" + "\n".join(f"a{i};{c}" for i, c in enumerate(["0.5", "45%", "0.4", "60%", "0.55"])))
    assert df["v"].tolist() == pytest.approx([0.5, 0.45, 0.4, 0.6, 0.55])


def test_none_can_be_a_label():
    rows = [f"{b},{i}" for i, b in enumerate(["None", "Low", "High"] * 6)]
    df, _, _ = go("Band,v\n" + "\n".join(rows))
    assert set(df["Band"]) == {"None", "Low", "High"}
    df, _, _ = go("Band,v\n" + "\n".join(rows[:-1] + ["High,None"]))      # here None marks an empty cell
    assert "None" not in set(df["Band"].astype(str))


@pytest.mark.parametrize("cells,expected", [
    (["12.0 oz", "16 oz.", "12 ounce", "8 OZ"], [12, 16, 12, 8]),
    (["109 min", "95 min", "1,120 min", "88 min"], [109, 95, 1120, 88]),
    (["37 patients", "5 patients", "110 patients", "9 patients"], [37, 5, 110, 9]),
])
def test_units_are_taken_off(cells, expected):
    df, rep, _ = go("k;v\n" + "\n".join(f"a{i};{c}" for i, c in enumerate(cells)))
    assert df["v"].tolist() == expected and "unit" in actions(rep)


@pytest.mark.parametrize("cells", [["5 kg", "500 g", "2 kg", "250 g"], ["1st", "2nd", "3rd", "4th"], ["12B", "14C", "3B", "7B"], ["100 Main Street", "12 Main Street", "7 Main Street", "9 Main Street"]])
def test_other_text_keeps_its_words(cells):
    df, _, _ = go("k;v\n" + "\n".join(f"a{i};{c}" for i, c in enumerate(cells)))
    assert df["v"].astype(str).tolist() == cells


def test_months_are_dates_but_seasons_are_not():
    df, _, m = go("Month,v\n" + "\n".join(f"2023-{i:02d},{i}" for i in range(1, 13)))
    assert m["date"] == "Month" and df["Month"].dt.month.tolist() == list(range(1, 13))
    df, _, m = go("Month,v\n03/2023,1\n04/2023,2\n05/2023,3\n")
    assert df["Month"].dt.strftime("%Y-%m").tolist() == ["2023-03", "2023-04", "2023-05"]
    df, _, m = go("Season,v\n2009-10,1\n2010-11,2\n2011-12,3\n")
    assert not m["date"]


@pytest.mark.parametrize("question", ["sales by salesperson", "sales by warehouse", "employee salaries by department", "sales excluding Atlantis", "sales in North for wholesalers", "what hour do we sell most", "rows over 1000"])
def test_ask_declines_what_it_cannot_answer(sales, question):
    _, df, _, m = sales
    with pytest.raises(NotUnderstood):
        parse(question, df, m)


def ask_it(frame, model, question):
    q, f, extra = ask.interpret(question, frame, model)
    data = run(apply_filters(frame, model, f), model, q)
    return q, f, data, *ask.answer(extra, q, f, frame, model, data)


def test_ask_leaves_things_out_and_checks_limits(sales):
    d, df, _, m = sales
    q, f, data, *_ = ask_it(df, m, "total sales excluding North")
    assert data["value"] == pytest.approx(d[d.Region != "North"].Sales.sum())
    assert "not North" in ask.describe(q, f, m) and "NOT 'Data'[Region] IN" in query_dax(m, q, f)
    q, f, data, *_ = ask_it(df, m, "total sales where profit is more than 10")
    assert data["value"] == pytest.approx(d[d.Profit > 10].Sales.sum()) and "[Profit] > 10" in query_dax(m, q, f)


def test_ask_writes_an_answer(sales):
    d, df, _, m = sales
    by = d.groupby("Region").Sales.sum()
    *_, text, value = ask_it(df, m, "What percentage of sales comes from North?")
    assert value == pytest.approx(by["North"] / by.sum()) and text.startswith("North: ")
    *_, text, value = ask_it(df, m, "Which region has the highest sales?")
    assert text.startswith(by.idxmax()) and value == pytest.approx(by.max())
    year = d.groupby(d["Order Date"].astype(str).str[:4]).Sales.sum()
    a, b = list(year.index)[:2]
    *_, text, value = ask_it(df, m, f"how much did sales grow from {a} to {b}?")
    assert value == pytest.approx(year[b] / year[a] - 1)
    q, _, data, *_ = ask_it(df, m, "What is the largest single sale?")
    assert q["chart"] == "kpi" and data["value"] == pytest.approx(d.Sales.max()) and "MAX (" in query_dax(m, q)


def test_ask_date_ranges(sales):
    _, df, _, m = sales
    for text, want in (("sales between January and March 2023", ("2023-01-01", "2023-03-31")), ("sales in Q2 2023", ("2023-04-01", "2023-06-30")), ("sales on March 5, 2023", ("2023-03-05", "2023-03-05")),
                       ("sales before 2023", (None, "2022-12-31"))):
        f = parse(text, df, m)[1]
        assert (f["from"], f["to"]) == want, text


def test_forecast_follows_a_yearly_pattern_that_grows():
    t = np.arange(84)
    y = pd.Series(100 * 1.01 ** t * (1 + 0.3 * np.sin(2 * np.pi * t / 12)) * np.random.default_rng(5).normal(1, 0.03, 84))
    mid, half = shapes.forecast(y[:72], 12, 12)
    assert np.abs(mid - y[72:]).sum() / y[72:].sum() < 0.08
    assert (half > 0).all() and (np.abs(mid - y[72:]) <= half).mean() >= 0.6


def test_ask_mistakes_found_with_unseen_questions():
    rows = [f"{s},{g},2024-{mo:02d}-10,{name},{100 * i + 50},{80 * i + 40},{10 * i}" for i, (s, g, mo, name) in enumerate(
        (s, g, mo, name) for s in ("Small Business", "Government", "Midmarket") for g in ("Comedy", "Comedy, Drama", "Drama, Horror", "Horror", "Comedy, Horror") for mo, name in ((3, "March"), (4, "April"), (6, "June")))]
    df, _, m = go("Segment,Genre,Date,Month Name,Gross Sales,Sales,Profit\n" + "\n".join('"' + r.replace(",", '","').replace('Comedy"," ', 'Comedy, ').replace('Drama"," ', 'Drama, ') + '"' for r in rows))
    df = prepare(df, m)
    assert m["roles"]["revenue"] == "sum:Sales"        # margins use net sales
    assert set(parse("total sales excluding Government and Small Business", df, m)[1]["exclude"]["Segment"]) == {"Small Business", "Government"}
    f = parse("sales between March and June 2024", df, m)[1]
    assert not f["values"] and (f["from"], f["to"]) == ("2024-03-01", "2024-06-30")
    assert ask.interpret("how many widgets were there", df, m, called="widgets.csv")[0]["measures"] == ["rows"]


def test_ask_us_is_a_country_and_every_year_counts():
    df, _, m = go("Country,Year,Sales\n" + "\n".join(f"{c},{y},{y - 1900 + (500 if y == 2015 else 0)}" for y in range(1950, 2020) for c in ("United States of America", "Canada")))
    df = prepare(df, m)
    assert parse("total sales in the US", df, m)[1]["values"] == {"Country": ["United States of America"]}
    assert parse("tell us total sales", df, m)[1]["values"] == {}
    with pytest.raises(NotUnderstood):
        parse("total sales in the UK", df, m)
    q, f, data, text, _ = ask_it(df, m, "which year had the most sales?")
    assert text.startswith("2015")


@pytest.fixture(scope="module")
def orders():
    """Three lines to an order, with times of day, a list column and two dates."""
    rng = np.random.default_rng(3)
    n = 600
    d = pd.DataFrame({"Order ID": [f"O-{i // 3 + 1:04d}" for i in range(n)], "Order Date": pd.Timestamp("2023-01-02") + pd.to_timedelta(rng.integers(0, 700 * 1440, n), unit="min"),
                      "Region": rng.choice(["North", "South", "East"], n, p=[0.5, 0.3, 0.2]), "Customer": rng.choice([f"Client {x}" for x in "ABCDEFGHIJ"], n),
                      "Tags": rng.choice(["red", "red, blue", "blue", "green, red", "green"], n), "Sales": rng.integers(5, 900, n), "Profit": rng.integers(-60, 200, n)})
    d["Ship Date"] = d["Order Date"] + pd.to_timedelta(rng.integers(1, 9, n), unit="D")
    df, _, m = go(d.to_csv(index=False))
    return d, prepare(df, m), m


def rows_of(frame, model, question):
    q, f, extra = ask.interpret(question, frame, model, called="orders")
    data = run(apply_filters(frame, model, f), model, q)
    text, value = ask.answer(extra, q, f, frame, model, data)
    return {r["label"]: r.get("m0", r.get("s0")) for r in data["rows"]}, value if value is not None else data.get("value"), text


def test_weeks_quarters_weekdays_and_hours(orders):
    d, frame, m = orders
    when = d["Order Date"]
    for question, key in (("sales by week", when.dt.to_period("W").dt.start_time.dt.strftime("%Y-%m-%d")), ("sales by quarter", when.dt.year.astype(str) + "-Q" + when.dt.quarter.astype(str)),
                          ("sales by weekday", when.dt.day_name()), ("sales by hour", when.dt.hour.astype(str))):
        got = {k: v for k, v in rows_of(frame, m, question)[0].items() if v}
        assert got == d.groupby(key)["Sales"].sum().astype(float).to_dict(), question
    assert list(rows_of(frame, m, "sales by weekday")[0])[0] == "Monday"
    top = d.groupby(when.dt.to_period("M").astype(str))["Sales"].sum().nlargest(3)
    assert all(k in rows_of(frame, m, "top 3 months by sales")[2] for k in top.index)
    assert rows_of(frame, m, "sales between 9am and 5pm")[1] == d.Sales[when.dt.hour.between(9, 16)].sum()
    assert rows_of(frame, m, "how many orders on weekends")[1] == d["Order ID"][when.dt.dayofweek >= 5].nunique()
    assert 'COLUMN \'Data\'[Hour] = HOUR ( \'Data\'[Order Date] )' in query_dax(m, parse("sales by hour", frame, m)[0])


def test_lists_in_a_cell(orders):
    d, frame, m = orders
    items = d.assign(Tags=d.Tags.str.split(", ")).explode("Tags")
    assert rows_of(frame, m, "sales by tags")[0] == items.groupby("Tags").Sales.sum().astype(float).to_dict()
    assert rows_of(frame, m, "sales for blue")[1] == d.Sales[d.Tags.str.contains("blue")].sum()
    assert rows_of(frame, m, "sales without red")[1] == d.Sales[~d.Tags.str.contains("red")].sum()
    # A place, a name or a product with a comma isn't a list.
    _, _, other = go("place,person,x\n" + "\n".join(f'"{a}, {b}","{c}, Ann",{i}' for i, (a, b, c) in enumerate([("Austin", "TX", "Lee"), ("Boston", "MA", "Ray"), ("Dallas", "TX", "Fox")] * 9)))
    assert not any(f.get("list") for f in other["fields"])


def test_limits_on_whole_orders_and_customers(orders):
    d, frame, m = orders
    per = d.groupby("Order ID").Sales.sum()
    assert rows_of(frame, m, "how many orders over $1500")[1] == (per > 1500).sum()
    big = per.index[per > 1500]
    assert rows_of(frame, m, "total profit from orders over $1500")[1] == d.Profit[d["Order ID"].isin(big)].sum()
    spent = d.groupby("Customer").Sales.sum()
    assert rows_of(frame, m, "how many customers spent more than 25000")[1] == (spent > 25000).sum()
    assert rows_of(frame, m, "average sales per customer")[1] == pytest.approx(spent.mean())
    assert rows_of(frame, m, "share of rows sold at a loss")[1] == pytest.approx((d.Profit < 0).mean())
    assert rows_of(frame, m, "average days between order date and ship date")[1] == pytest.approx((d["Ship Date"] - d["Order Date"]).dt.days.mean())
    assert "VALUES ( 'Data'[Order ID] )" in query_dax(m, *parse("total profit from orders over $1500", frame, m))


def test_repairs_only_what_other_rows_prove():
    rng = np.random.default_rng(1)
    shops = [(f"S{i:02d}", f"{n} Store", t) for i, (n, t) in enumerate(zip(["Harbour", "Market", "Station", "Castle", "Garden", "Bridge", "Valley", "Forest", "Island", "Museum"], ["Leeds", "York", "Leeds", "Bath", "York", "Bath", "Leeds", "Derby", "Derby", "York"]))]
    rows = [[f"{i}", *shops[i % 10], str(rng.integers(5, 500))] for i in range(200)]
    rows[13][3] = ""                    # a gap nine other rows can fill
    rows[25][2] = "Brdge Store"         # a slip
    rows[41][3] = "York" if rows[41][3] != "York" else "Bath"       # a different town: not a slip, so it stays
    rows[57][4] = ""                    # an amount nobody can know
    text = "row,shop,name,town,sales\n" + "\n".join(",".join(r) for r in rows)
    df, rep, _ = go(text)
    assert df["town"][13] == shops[3][2] and df["name"][25] == "Bridge Store"
    assert df["town"][41] == rows[41][3] and pd.isna(df["sales"][57])
    assert {"repair_gaps", "repair_spelling"} <= actions(rep)
    plain, off, _ = go(text, {"repair": False})
    assert plain["name"][25] == "Brdge Store" and not {"repair_gaps", "repair_spelling"} & actions(off)


def test_numbers_and_real_words_are_never_spelling_mistakes():
    from app.engine.repair import misspelt
    assert misspelt("Bimringham", "Birmingham") or misspelt("Birmngham", "Birmingham")
    assert not misspelt("Model 5", "Model 6") and not misspelt("SKU-1001", "SKU-1002")
    body = "\n".join(f"{i},{'Shirt' if i % 2 else 'Trousers'},{i}" for i in range(60))
    df, rep, _ = go("n,item,sales\n" + body + "\n60,Short,5")
    assert "Short" in set(df["item"]) and "similar" in actions(rep)
    assert "Short" not in set(go("n,item,sales\n" + body + "\n60,Short,5", {"merge_similar": True})[0]["item"])


def test_replaced_letters_and_joined_columns():
    names = ["Zürich", "Köln", "Málaga"]
    lines = [f"{names[i % 3]},{i}" for i in range(90)] + ["Z\ufffdrich,1", "K\ufffdln,2", "M\ufffdlaga,3"]
    assert set(go("city,sales\n" + "\n".join(lines))[0]["city"]) == set(names)
    cities = [("San Diego", "CA"), ("Austin", "TX"), ("New York", "NY"), ("Madison", "WI"), ("Fresno", "CA"), ("Dallas", "TX"), ("Albany", "NY"), ("Racine", "WI"), ("Oakland", "CA"), ("Houston", "TX")]
    lines = [f"{a},{b},{i}" for i, (a, b) in enumerate(cities * 9)] + [f"{a} {b},,{i}" for i, (a, b) in enumerate(cities)]
    df, rep, _ = go("city,state,sales\n" + "\n".join(lines))
    assert set(df["city"]) == {a for a, _ in cities} and set(df["state"]) == {"CA", "TX", "NY", "WI"} and "repair_split" in actions(rep)


@pytest.fixture(scope="module")
def staff():
    n, rng = 400, np.random.default_rng(5)
    d = pd.DataFrame({"Emp No": [f"E{i}" for i in range(n)], "Employee Name": [f"{a} {b}" for a in ("Ana", "Raj", "Tom", "Lea") for b in (f"Surname{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(100))],
                      "Department": rng.choice(["Sales", "Finance", "People"], n), "Date Joined": pd.Timestamp("2020-01-01") + pd.to_timedelta(rng.permutation(1200)[:n], unit="D"),
                      "Base Salary (USD)": rng.integers(30, 150, n) * 1000, "Annual Bonus (USD)": rng.integers(1, 9, n) * 1000.0, "Skill Set": rng.choice(["SQL", "Python", "SQL; Python", "Excel; SQL", "Excel", "Python; Excel"], n)})
    gone = rng.random(n) < 0.3
    d["Exit Date"] = (d["Date Joined"] + pd.to_timedelta(rng.integers(30, 700, n), unit="D")).where(gone)
    d["Status"] = np.where(gone, "Left", "Active")
    d.loc[rng.random(n) < 0.1, "Annual Bonus (USD)"] = np.nan
    df, _, m = go(d.to_csv(index=False))
    return d, prepare(df, m), m


def test_who_is_still_here_who_left_and_when(staff):
    d, frame, m = staff
    here = d[d.Status == "Active"]
    value = lambda q: rows_of(frame, m, q)[1]  # noqa: E731
    assert value("how many current employees") == len(here)
    assert value("total base salary for people who are still with us") == here["Base Salary (USD)"].sum()
    left = d[d["Exit Date"].dt.year == 2021]
    assert value("how many people left in 2021") == len(left)
    assert value("how many people joined in 2021") == (d["Date Joined"].dt.year == 2021).sum()
    assert value("percentage of employees who left") == pytest.approx((d.Status == "Left").mean())
    assert value("how many employees have no bonus recorded") == d["Annual Bonus (USD)"].isna().sum()
    assert value("how many employees know SQL and Python") == (d["Skill Set"] == "SQL; Python").sum()
    assert value("median base salary") == d["Base Salary (USD)"].median()
    assert rows_of(frame, m, "headcount by department")[0] == d.Department.value_counts().to_dict()       # "People" is a department too
    assert here.loc[here["Date Joined"].idxmin(), "Employee Name"] in rows_of(frame, m, "Who is our longest-serving current employee?")[2]
    assert rows_of(frame, m, "salary above 100000 by department")[0] == d[d["Base Salary (USD)"] > 100000].Department.value_counts().to_dict()
    gap = (d["Exit Date"] - d["Date Joined"]).dt.days
    assert value("average tenure of leavers") == pytest.approx(gap.mean())
    top = d.nlargest(5, "Base Salary (USD)")["Base Salary (USD)"].tolist()
    assert sorted(rows_of(frame, m, "top 5 earners")[0].values(), reverse=True) == top


def test_power_bi_formula_follows_the_date_that_was_asked_about(staff):
    _, frame, m = staff
    q, f, _ = ask.interpret("leavers per month in 2021", frame, m)
    dax = query_dax(m, q, f)
    assert "[Year Month of Exit Date]" in dax and "'Data'[Exit Date]" in dax and "'Date'[" not in dax


@pytest.fixture(scope="module")
def visits():
    n, rng = 500, np.random.default_rng(9)
    who = rng.integers(1, 90, n)
    day = pd.Timestamp("2024-01-01") + pd.to_timedelta(rng.integers(0, 500, n), unit="D")
    d = pd.DataFrame({"Appointment ID": [f"AP-{i}" for i in range(n)], "Appointment Date": day, "Start Time": [f"{h:02d}:{m:02d}" for h, m in zip(rng.integers(8, 18, n), rng.choice([0, 15, 30, 45], n))],
                      "Booked On": day - pd.to_timedelta(rng.integers(1, 40, n), unit="D"), "Doctor": rng.choice(["Dr. Ann Lee", "Dr. Raj Rao", "Dr. Tom Fox"], n), "Patient ID": [f"P{w:03d}" for w in who], "Patient Age": who,
                      "Status": rng.choice(["Attended", "No-show", "Cancelled"], n, p=[.7, .2, .1]), "Waiting Time (min)": rng.integers(2, 90, n).astype(float)})
    df, _, m = go(d.to_csv(index=False))
    return d, prepare(df, m), m


def test_rates_waits_and_clock_times(visits):
    d, frame, m = visits
    value = lambda q: rows_of(frame, m, q)[1]  # noqa: E731
    rate = (d.Status == "No-show").groupby(d.Doctor).mean()
    assert rows_of(frame, m, "no-show rate for each doctor")[0] == pytest.approx(rate.to_dict())
    assert rows_of(frame, m, "which doctor has the highest no-show rate")[2].startswith(rate.idxmax())
    assert value("what percentage of appointments ended up cancelled") == pytest.approx((d.Status == "Cancelled").mean())
    assert value("how many appointments had a wait of more than 45 minutes") == (d["Waiting Time (min)"] > 45).sum()      # not the days from booking to visit
    assert value("median wait in minutes") == d["Waiting Time (min)"].median()
    assert value("how many appointments start before 10am") == (d["Start Time"] < "10:00").sum()
    assert value("on average, how many days in advance are appointments booked") == pytest.approx((d["Appointment Date"] - d["Booked On"]).dt.days.mean())
    assert value("how many appointments were for patients over 65") == (d["Patient Age"] > 65).sum()


def test_column_names_that_sound_like_periods():
    n, rng = 300, np.random.default_rng(2)
    start = pd.Timestamp("2023-01-01") + pd.to_timedelta(rng.integers(0, 700, n), unit="D")
    d = pd.DataFrame({"Account ID": [f"A{i}" for i in range(n)], "Plan": rng.choice(["Team", "Solo"], n), "Billing Cycle": rng.choice(["Annual", "Monthly"], n), "Monthly Price (USD)": rng.integers(20, 900, n) * 1.5,
                      "Signup Date": start, "Logins Last 30 Days": rng.integers(0, 50, n)})
    gone = rng.random(n) < 0.3
    d["Cancellation Date"] = pd.Series(start + pd.to_timedelta(rng.integers(5, 300, n), unit="D")).where(gone)
    df, _, m = go(d.to_csv(index=False))
    frame, price = prepare(df, m), d["Monthly Price (USD)"]
    assert rows_of(frame, m, "median monthly price across all accounts")[1] == price.median()
    assert rows_of(frame, m, "average monthly price for annual vs monthly billing")[0] == pytest.approx(price.groupby(d["Billing Cycle"]).mean().to_dict())
    assert rows_of(frame, m, "current monthly revenue from active customers")[1] == pytest.approx(price[~gone].sum())
    assert rows_of(frame, m, "cancellations per year")[0] == d["Cancellation Date"].dropna().dt.year.astype(str).value_counts().to_dict()
    assert rows_of(frame, m, "how many sign-ups in the first half of 2024")[1] == ((start.year == 2024) & (start.month <= 6)).sum()
    assert rows_of(frame, m, "cancellation rate by plan")[0] == pytest.approx(pd.Series(gone).groupby(d.Plan).mean().to_dict())
    assert rows_of(frame, m, "average logins in the last 30 days for Team accounts")[1] == pytest.approx(d[d.Plan == "Team"]["Logins Last 30 Days"].mean())


def test_ad_ratios_and_gaps_between_two_labels():
    n, rng = 400, np.random.default_rng(4)
    d = pd.DataFrame({"Week Start": pd.Timestamp("2023-01-02") + pd.to_timedelta(7 * rng.integers(0, 100, n), unit="D"), "Channel": rng.choice(["Search", "Social", "Email"], n), "Region": rng.choice(["EMEA", "APAC"], n),
                      "Impressions": rng.integers(1000, 9000, n), "Clicks": rng.integers(20, 400, n), "Spend": rng.integers(50, 900, n) * 1.25, "Conversions": rng.integers(1, 30, n), "Revenue": rng.integers(100, 5000, n) * 1.5})
    df, _, m = go(d.to_csv(index=False))
    frame, by = prepare(df, m), d.groupby("Channel")[["Impressions", "Clicks", "Spend", "Conversions", "Revenue"]].sum()
    assert rows_of(frame, m, "What's our overall cost per click?")[1] == pytest.approx(d.Spend.sum() / d.Clicks.sum())
    assert rows_of(frame, m, "Click-through rate by channel (clicks divided by impressions)")[0] == pytest.approx((by.Clicks / by.Impressions).to_dict(), rel=1e-4)
    assert rows_of(frame, m, "cost per conversion for each channel")[0] == pytest.approx((by.Spend / by.Conversions).to_dict(), rel=1e-4)
    assert rows_of(frame, m, "which channel gives the best return on ad spend?")[2].startswith((by.Revenue / by.Spend).idxmax())
    gap = d[d.Region == "EMEA"].Revenue.sum() - d[d.Region == "APAC"].Revenue.sum()
    assert rows_of(frame, m, "How much more revenue did EMEA make than APAC?")[1] == pytest.approx(gap)
    assert next(iter(rows_of(frame, m, "which channel have we spent the most on")[0])) == by.Spend.idxmax()


def test_remarks_and_named_dates():
    n, rng = 400, np.random.default_rng(8)
    made = pd.Timestamp("2022-10-01") + pd.to_timedelta(rng.integers(0, 760, n), unit="D")
    d = pd.DataFrame({"Reservation ID": [f"R{i}" for i in range(n)], "Booking Date": made, "Check-in Date": made + pd.to_timedelta(rng.integers(0, 120, n), unit="D"), "Booking Channel": rng.choice(["Phone", "Web"], n),
                      "Nights": rng.integers(1, 14, n), "Total Amount": rng.integers(80, 3000, n) * 1.0, "Status": rng.choice(["Checked Out", "Cancelled"], n, p=[.8, .2])})
    df, _, m = go(d.to_csv(index=False))
    frame = prepare(df, m)
    assert rows_of(frame, m, "total amount across all reservations, cancelled ones included?")[1] == d["Total Amount"].sum()
    assert rows_of(frame, m, "what is the longest stay anyone has booked, in nights?")[1] == d.Nights.max()
    year = d.groupby(d["Check-in Date"].dt.year)["Total Amount"].sum()
    assert rows_of(frame, m, "By what percent did total amount grow from 2023 to 2024, using check-in dates?")[1] == pytest.approx(year[2024] / year[2023] - 1)
    month = d[d["Check-in Date"].dt.year == 2024]["Check-in Date"].dt.strftime("%Y-%m").value_counts()
    assert rows_of(frame, m, "Number of reservations per month in 2024, based on check-in date")[0] == month.to_dict()


def test_weekdays_and_months_follow_the_date_asked_about():
    n, rng = 300, np.random.default_rng(5)
    made = pd.Timestamp("2023-01-02") + pd.to_timedelta(rng.integers(0, 500, n), unit="D")
    d = pd.DataFrame({"Booking Date": made, "Check-in Date": made + pd.to_timedelta(rng.integers(1, 90, n), unit="D"), "Room": rng.choice(["A", "B"], n), "Spend": rng.integers(5, 90, n) * 1.5, "Clicks": rng.integers(3, 40, n)})
    df, _, m = go(d.to_csv(index=False))
    frame = prepare(df, m)
    for col, tail in (("Check-in Date", " based on check-in date"), ("Booking Date", "")):
        assert rows_of(frame, m, "rows by weekday" + tail)[0] == d[col].dt.day_name().value_counts().to_dict()
        assert rows_of(frame, m, "how many rows on Mondays" + tail)[1] == (d[col].dt.dayofweek == 0).sum()
    q, f, _ = ask.interpret("rows by weekday based on check-in date", frame, m)
    assert "COLUMN 'Data'[Weekday] = FORMAT ( 'Data'[Check-in Date]" in query_dax(m, q, f)
    q, f, _ = ask.interpret("cost per click by room", frame, m)
    assert measure(m, q["measures"][0])["name"] == "Spend per Click" and measure(m, q["measures"][0])["format"]["style"] != "percent"


@pytest.mark.parametrize("cell", ["0001-01-01", "9999-12-31", "31 Dec 9999", dt.datetime(9999, 12, 31), dt.date(1, 1, 1)])
def test_a_date_too_far_away_is_left_empty(cell):
    """Many systems write 0001-01-01 or 9999-12-31 for "no date". One such cell used to stop the whole file."""
    near = [f"2024-01-{i % 28 + 1:02d}" if isinstance(cell, str) else dt.datetime(2024, 1, i % 28 + 1) for i in range(40)]
    df, rep = clean(pd.DataFrame({"End": pd.Series([*near, cell], dtype=object), "n": range(41)}))
    assert rep["types"]["End"] == "date" and df["End"].isna().tolist() == [False] * 40 + [True]
    assert "bad_dates" in actions(rep)


def test_mixed_cells_never_stop_a_file():
    dates = pd.Series([1.5, 2, 3] * 20 + [dt.datetime(2024, 1, 5)], dtype=object)
    df, rep = clean(pd.DataFrame({"Amount": dates, "n": range(61)}))
    assert len(df) == 61
    answers = pd.Series(["yes", "no", float("nan"), "Yes"] * 10, dtype=object)
    df, _ = clean(pd.DataFrame({"Paid": answers, "n": range(40)}))
    assert set(df["Paid"]) == {"Yes", "No", "Unknown"}


def test_cleaning_works_once_per_distinct_value():
    """A big file mostly repeats itself. Going through every cell again for each check made large uploads time out."""
    n = 60_000
    raw = pd.DataFrame({"Date": [f"{i % 28 + 1:02d}/{i % 12 + 1:02d}/2024" for i in range(n)], "Region": ["North", "south ", "South", "South"] * (n // 4),
                        "Sales": [f"${i % 900:,}.50" for i in range(n)], "n": range(n)}, dtype=object)
    seen = []
    real = cleaning._CURRENCY
    class Spy:  # noqa: E306
        def sub(self, *a):
            seen.append(1)
            return real.sub(*a)
    cleaning._CURRENCY = Spy()
    try:
        df, _ = clean(raw)
    finally:
        cleaning._CURRENCY = real
    assert df["Sales"].sum() == sum(i % 900 + .5 for i in range(n)) and set(df["Region"]) == {"North", "South"}
    assert len(seen) < 5_000
