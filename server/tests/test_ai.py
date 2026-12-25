"""The Gemini fallback, with a stand-in for Google. No test here goes online."""
import json

import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import ai, auth, config
from app.engine import ask as asker
from app.engine.cleaning import clean
from app.engine.loader import load_table
from app.engine.model import build_model, prepare
from app.engine.query import apply_filters, query_dax, run
from app.main import app

rng = np.random.default_rng(3)
N = 300
ADS = pd.DataFrame({"Week Start": pd.Timestamp("2023-01-02") + pd.to_timedelta(7 * rng.integers(0, 100, N), unit="D"), "Channel": rng.choice(["Search", "Social", "Email"], N),
                    "Lead": rng.choice(["Woody", "Ann", "Bob"], N), "Backup": rng.choice(["Woody", "Cy", "Di"], N),
                    "Region": rng.choice(["EMEA", "APAC"], N), "Spend": rng.integers(50, 900, N) * 1.25, "Revenue": rng.integers(60, 900, N) * 1.5})


@pytest.fixture(scope="module")
def ads():
    raw, _ = load_table(ADS.to_csv(index=False).encode(), "x.csv")
    df, report = clean(raw, None)
    m = build_model(df, report['types'], report['formats'])
    return prepare(df, m), m


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    auth.limiter.hits.clear()


def ask(monkeypatch, ads, reply, question="q"):
    monkeypatch.setattr(ai, "_call", lambda prompt, as_json: json.dumps({"understood": True, "chart": "kpi", "measures": ["rows"], **reply}))
    got = ai.read_question(question, *ads)
    if not got:
        return None
    (df, m), (q, f, extra) = ads, got
    data = run(apply_filters(df, m, f), m, q)
    return asker.answer(extra, q, f, df, m, data)[1] if extra else data.get("value", {r["label"]: r["m0"] for r in data.get("rows", [])}), asker.describe(q, f, m), query_dax(m, q, f)


def test_one_column_against_another(monkeypatch, ads):
    value, said, dax = ask(monkeypatch, ads, {"filters": {"where": [{"column": "Revenue", "op": "<", "other": "Spend"}]}})
    assert value == (ADS.Revenue < ADS.Spend).sum() and "Revenue is less than Spend" in said
    assert "FILTER ( ALL ( 'Data'[Revenue], 'Data'[Spend] ), NOT ISBLANK ( 'Data'[Revenue] ) && NOT ISBLANK ( 'Data'[Spend] ) && 'Data'[Revenue] < 'Data'[Spend] )" in dax


def test_differences_winners_and_shares(monkeypatch, ads):
    left = (ADS.Revenue - ADS.Spend).groupby(ADS.Channel).sum()
    value, said, dax = ask(monkeypatch, ads, {"chart": "bar", "measures": ["minus:sum:Revenue|sum:Spend"], "dimension": "Channel", "answer": "lowest"})
    assert value == pytest.approx(left.min()) and "Revenue minus Spend by Channel" in said and "Revenue minus Spend] =" in dax
    value = ask(monkeypatch, ads, {"measures": ["sum:Revenue"], "answer": "share", "filters": {"values": {"Region": ["emea"]}}})[0]
    assert value == pytest.approx(ADS[ADS.Region == "EMEA"].Revenue.sum() / ADS.Revenue.sum())
    big = ADS.groupby("Channel").filter(lambda g: len(g) >= 100).groupby("Channel").Revenue.mean()
    value = ask(monkeypatch, ads, {"chart": "bar", "measures": ["avg:Revenue"], "dimension": "Channel", "filters": {"groups": [{"per": "Channel", "measure": "rows", "op": ">=", "value": 100}]}})[0]
    assert value == pytest.approx(big.to_dict(), rel=1e-4)


@pytest.mark.parametrize("reply", [
    {"understood": False}, {"understood": "yes"}, {"measures": ["sum:Profit"]}, {"measures": ["per:sum:Revenue|sum:Nope"]}, {"chart": "bar", "dimension": "Country"}, {"chart": "hologram"},
    {"filters": {"values": {"Region": ["Mars"]}}}, {"filters": {"values": {"Country": ["EMEA"]}}}, {"filters": {"values": {"Region": "EMEA"}}}, {"filters": {"where": [{"column": "Clicks", "op": ">", "value": 3}]}},
    {"filters": {"where": [{"column": "Spend", "op": "~", "value": 3}]}}, {"filters": {"where": [{"column": "Spend", "op": ">", "value": "lots"}]}}, {"filters": {"where": [{"column": "Spend", "op": ">", "other": "Clicks"}]}},
    {"filters": {"groups": [{"per": "Shop", "measure": "rows", "op": ">", "value": 1}]}}, {"filters": {"date": "Paid On"}}, {"filters": {"from": "last week"}}, {"filters": {"notes": "only big ones"}},
    {"filters": {"blank": [{"column": "Region", "is": True}]}}, {"measures": ["sum:Spend"], "answer": "highest"}, {"measures": ["per:rows|rows"]}, {"measures": ["minus:sum:Spend|sum:Spend"]}, {"filters": ["x"]}, {"measures": ["rows", "sum:Spend"]}, {"answer": "highest"}, {"answer": "share"}, {"filters": {"values": {"Lead": ["Woody"]}}}])
def test_a_reply_that_does_not_fit_is_declined(monkeypatch, ads, reply):
    assert ask(monkeypatch, ads, reply, "how many for woody") is None


def test_a_name_in_two_columns_needs_the_column(monkeypatch, ads):
    assert ask(monkeypatch, ads, {"filters": {"values": {"Lead": ["woody"]}}}, "rows with woody as lead")[0] == (ADS.Lead == "Woody").sum()


@pytest.mark.parametrize("text", ["", "not json", "[]", "null", '"hi"'])
def test_nonsense_is_declined(monkeypatch, ads, text):
    monkeypatch.setattr(ai, "_call", lambda *a: text)
    assert ai.read_question("q", *ads) is None


def test_through_the_api(monkeypatch):
    sent, answers = [], [httpx.Response(503), {"understood": True, "chart": "kpi", "measures": ["rows"], "filters": {"where": [{"column": "Revenue", "op": "<", "other": "Spend"}]}}]

    def post(url, **kw):
        sent.append((url, kw))
        a = answers.pop(0)
        r = a if isinstance(a, httpx.Response) else httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(a)}]}}]})
        r.request = httpx.Request("POST", url)
        return r
    monkeypatch.setattr(ai.httpx, "post", post)
    c = TestClient(app, headers={"X-Requested-With": "dashgen"})
    c.post("/api/auth/signup", json={"email": "ai@example.com", "password": "a-long-password-1", "name": "Al", "accept_terms": True})
    up = c.post("/api/datasets", files={"file": ("ads.csv", ADS.to_csv(index=False).encode(), "text/csv")})
    d = up.json()["id"]
    assert not sent                                     # no summary unless it is switched on
    assert c.post(f"/api/datasets/{d}/ask", json={"question": "revenue by region"}).json()["by_ai"] is False and not sent
    q = "In how many rows did revenue fail to cover the spend?"
    a = c.post(f"/api/datasets/{d}/ask", json={"question": q}).json()
    assert a["by_ai"] and a["data"]["value"] == (ADS.Revenue < ADS.Spend).sum() and [u.split("/")[-1] for u, _ in sent] == [f"{m}:generateContent" for m in (config.GEMINI_MODEL, config.GEMINI_BACKUP)]
    url, kw = sent[-1]
    assert "test-key" not in url and kw["headers"]["x-goog-api-key"] == "test-key"
    body = json.dumps(kw["json"])
    assert "Channel" in body and not any(v in body for v in ("Search", "EMEA", "APAC", "Woody", "ads.csv", "ai@example.com"))
    answers.append(httpx.Response(403))                 # a bad key leaves the app's own message
    r = c.post(f"/api/datasets/{d}/ask", json={"question": q})
    assert r.status_code == 422 and "guess" in r.json()["detail"]


def test_empty_text_cells_and_the_largest_value(monkeypatch, ads):
    d = ADS.copy()
    d.loc[:11, "Region"] = None
    raw, _ = load_table(d.to_csv(index=False).encode(), "x.csv")
    df, report = clean(raw, None)
    m = build_model(df, report["types"], report["formats"])
    gaps = prepare(df, m), m
    assert ask(monkeypatch, gaps, {"filters": {"blank": [{"column": "Region", "is": True}]}})[0] == 12
    assert ask(monkeypatch, gaps, {"filters": {"blank": [{"column": "Region", "is": False}]}})[0] == N - 12
    assert ask(monkeypatch, ads, {"measures": ["max:Spend"], "answer": "highest"})[0] == ADS.Spend.max()


def test_blanks_never_win_and_word_forms_match(monkeypatch):
    d = pd.DataFrame({"Reason": [None] * 60 + ["Price"] * 25 + ["Moved"] * 15, "Specialty": ["Dermatology"] * 40 + ["Cardiology"] * 60, "Wait": [i + 0.5 for i in range(100)]})
    raw, _ = load_table(d.to_csv(index=False).encode(), "x.csv")
    df, report = clean(raw, None)
    m = build_model(df, report["types"], report["formats"])
    file = prepare(df, m), m
    value, said, _ = ask(monkeypatch, file, {"chart": "bar", "dimension": "Reason", "answer": "highest"})
    assert value == 25 and "Reason is not Unknown" in said
    assert ask(monkeypatch, file, {"filters": {"values": {"Specialty": ["dermatologist"]}}})[0] == 40
    assert ask(monkeypatch, file, {"filters": {"values": {"Specialty": ["neurologist"]}}}) is None
    assert not ai._same_word("product a", "product b") and not ai._same_word("austria", "australia")


def test_each_means_all_of_them(monkeypatch):
    d = pd.DataFrame({"Agent": [f"Agent {chr(65 + i % 14)}" for i in range(140)], "Score": [i + 0.5 for i in range(140)]})
    raw, _ = load_table(d.to_csv(index=False).encode(), "x.csv")
    df, report = clean(raw, None)
    m = build_model(df, report["types"], report["formats"])
    file = prepare(df, m), m
    assert len(ask(monkeypatch, file, {"chart": "bar", "dimension": "Agent"})[0]) == 14
    assert len(ask(monkeypatch, file, {"chart": "bar", "dimension": "Agent", "top": 3})[0]) <= 4


def test_a_period_for_leavers_needs_the_right_date(monkeypatch):
    hired = pd.Timestamp("2021-01-04") + pd.to_timedelta(rng.integers(0, 400, 200), unit="D")
    left = pd.Series(hired + pd.to_timedelta(rng.integers(30, 700, 200), unit="D")).where(pd.Series(rng.random(200) < 0.4))
    raw, _ = load_table(pd.DataFrame({"Hire Date": hired, "Exit Date": left, "Pay": rng.integers(20, 90, 200) * 1000.5}).to_csv(index=False).encode(), "x.csv")
    df, report = clean(raw, None)
    m = build_model(df, report["types"], report["formats"])
    file, gone = (prepare(df, m), m), {"blank": [{"column": "Exit Date", "is": False}]}
    assert ask(monkeypatch, file, {"filters": gone})[0] == left.notna().sum()
    assert ask(monkeypatch, file, {"chart": "line", "grain": "year", "filters": gone}) is None
    assert ask(monkeypatch, file, {"filters": {**gone, "from": "2022-01-01", "to": "2022-12-31"}}) is None
    by_year = ask(monkeypatch, file, {"chart": "line", "grain": "year", "filters": {**gone, "date": "Exit Date"}})[0]
    assert by_year == left.dropna().dt.year.astype(str).value_counts().to_dict()


def test_month_said_twice_is_read_once(monkeypatch, ads):
    month = ADS[ADS["Week Start"].dt.year == 2024].groupby(ADS["Week Start"].dt.strftime("%Y-%m")).Spend.sum()
    value, said, _ = ask(monkeypatch, ads, {"chart": "bar", "measures": ["sum:Spend"], "dimension": "Month of Year", "grain": "month", "top": 1, "answer": "highest", "filters": {"from": "2024-01-01", "to": "2024-12-31"}})
    assert value == pytest.approx(month.max()) and "by month" in said
