import datetime as dt
import hashlib
import hmac
import io
import json
import os
import ssl
import subprocess
import sys
import time
import uuid
import zipfile

import openpyxl
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import ai, auth, billing, config, storage
from app.db import SessionLocal, User
from app.engine import excel
from app.main import app

CSV = "Order Date,Region,Sales,Profit\n" + "\n".join(f"2024-{m:02d}-{d:02d},{r},{m * 10 + d},{p}" for m in range(1, 7) for d in (1, 15, 28) for r, p in (("North", 5), ("South", -3)))


@pytest.fixture(autouse=True)
def fresh_limits():
    auth.limiter.hits.clear()


def client(plan="free"):
    c = TestClient(app, headers={"X-Requested-With": "dashgen"})
    email = f"{uuid.uuid4().hex}@example.com"
    r = c.post("/api/auth/signup", json={"name": "Test", "email": email, "password": "correct horse"})
    assert r.status_code == 200, r.text
    c.email, c.uid = email, r.json()["id"]
    if plan != "free":
        set_user(c.uid, plan=plan)
    return c


def set_user(uid, **kw):
    with SessionLocal() as s:
        u = s.get(User, uid)
        for k, v in kw.items():
            setattr(u, k, v)
        s.commit()


def up(c, text=CSV, name="t.csv"):
    r = c.post("/api/datasets", files={"file": (name, text)})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_full_flow():
    c = client()
    d = up(c)
    info = c.get(f"/api/datasets/{d}").json()
    assert info["model"]["date"] == "Order Date" and info["insights"]
    dash = c.post(f"/api/datasets/{d}/dashboard", json={"filters": {"values": {"Region": ["North"]}}}).json()
    assert dash["rows"] == 18 and not any(t["error"] for t in dash["tiles"])
    assert dash["tiles"][0]["data"]["value"] == sum(m * 10 + x for m in range(1, 7) for x in (1, 15, 28))
    a = c.post(f"/api/datasets/{d}/ask", json={"question": "sales by region"}).json()
    assert {r["label"] for r in a["data"]["rows"]} == {"North", "South"}
    assert c.get("/api/auth/me").json()["usage"] == {"datasets": 1, "asks": 1}
    assert c.get(f"/api/datasets/{d}/export/csv").text.startswith("\ufeffOrder Date,Region")
    assert c.get(f"/api/datasets/{d}/rows").json()["total"] == 36
    assert "MEASURE 'Data'[Total Sales]" in c.get(f"/api/datasets/{d}/dax").json()["script"]
    assert c.delete(f"/api/datasets/{d}").status_code == 200
    assert not storage.files.names(d)


def test_everything_needs_a_login_and_ownership():
    a, b = client("pro"), client("pro")
    d = up(a)
    anon = TestClient(app, headers={"X-Requested-With": "dashgen"})
    calls = [("get", ""), ("get", "/rows"), ("get", "/dax"), ("get", "/export/csv"), ("get", "/export/excel"), ("get", "/export/powerbi"), ("post", "/dashboard"), ("post", "/query"),
             ("post", "/ask"), ("post", "/clean"), ("post", "/share"), ("delete", "/share"), ("post", "/rebuild"), ("patch", ""), ("delete", "")]
    body = {"question": "sales by region", "query": {"measures": ["rows"], "chart": "kpi"}}
    for method, path in calls:
        kw = {"json": body} if method in ("post", "patch") else {}
        assert anon.request(method, f"/api/datasets/{d}{path}", **kw).status_code == 401, path
        assert b.request(method, f"/api/datasets/{d}{path}", **kw).status_code == 404, path
    assert a.get(f"/api/datasets/{d}").status_code == 200


def test_cross_site_posts_are_blocked():
    c = client()
    assert c.post("/api/datasets/sample", headers={"X-Requested-With": ""}).status_code == 403


def test_plan_limits():
    c = client()
    for _ in range(3):
        d = up(c)
    assert c.post("/api/datasets", files={"file": ("t.csv", CSV)}).status_code == 402
    assert c.get(f"/api/datasets/{d}/export/powerbi").status_code == 402
    assert c.post(f"/api/datasets/{d}/share").status_code == 402
    c.delete(f"/api/datasets/{d}")
    r = c.post("/api/datasets", files={"file": ("big.csv", "a,b\n" + "1,2\n" * 10_001)})
    assert r.status_code == 400 and "10,000" in r.json()["detail"]


def test_ask_limit(monkeypatch):
    monkeypatch.setitem(config.PLANS["free"], "asks", 2)
    c = client()
    d = up(c)
    codes = [c.post(f"/api/datasets/{d}/ask", json={"question": q}).status_code for q in ("tell me a joke", "sales by region", "monthly sales", "total profit")]
    assert codes == [422, 200, 200, 402]


def test_sharing_can_be_revoked_and_ends_with_the_plan():
    c = client("pro")
    d = up(c)
    t = c.post(f"/api/datasets/{d}/share").json()["share_token"]
    anon = TestClient(app, headers={"X-Requested-With": "dashgen"})
    assert anon.get(f"/api/shared/{t}").status_code == 200
    assert anon.post(f"/api/shared/{t}/dashboard", json={}).json()["tiles"]
    set_user(c.uid, plan="free")
    assert anon.get(f"/api/shared/{t}").status_code == 404
    set_user(c.uid, plan="pro")
    c.delete(f"/api/datasets/{d}/share")
    assert anon.get(f"/api/shared/{t}").status_code == 404


def test_reclean_options_change_the_numbers():
    c = client()
    d = up(c, "Region,Sales\nNorth,10\nNorth,10\nSouth,5\n")
    total = lambda: c.post(f"/api/datasets/{d}/query", json={"query": {"chart": "kpi", "measures": ["sum:Sales"]}}).json()["data"]["value"]  # noqa: E731
    assert total() == 15
    assert c.post(f"/api/datasets/{d}/clean", json={"remove_duplicates": False}).status_code == 200
    assert total() == 25


def test_edit_tiles_rejects_bad_input():
    c = client()
    d = up(c)
    assert c.patch(f"/api/datasets/{d}", json={"tiles": [{"id": "x", "query": {"chart": "bar", "measures": ["evil"]}}]}).status_code == 400
    ok = {"id": "x", "title": "Mine", "query": {"chart": "bar", "measures": ["sum:Sales"], "dimension": "Region"}}
    assert c.patch(f"/api/datasets/{d}", json={"tiles": [ok]}).status_code == 200
    assert [t["title"] for t in c.post(f"/api/datasets/{d}/dashboard", json={}).json()["tiles"]] == ["Mine"]


def test_password_reset_works_once_and_signs_out_others(monkeypatch):
    sent = []
    monkeypatch.setattr(auth, "_send_reset", lambda e, link: sent.append(link))
    c = client()
    other = TestClient(app, headers={"X-Requested-With": "dashgen"})
    assert other.post("/api/auth/forgot", json={"email": c.email}).json() == other.post("/api/auth/forgot", json={"email": "nobody@example.com"}).json()
    token = sent[0].split("#")[1]
    assert len(sent) == 1
    assert other.post("/api/auth/reset", json={"token": token, "password": "a new password"}).status_code == 200
    assert c.get("/api/auth/me").status_code == 401
    assert other.post("/api/auth/reset", json={"token": token, "password": "another one"}).status_code == 400
    # A reset token must not work as a session.
    assert TestClient(app, cookies={auth.COOKIE: token}).get("/api/auth/me").status_code == 401


def test_login_is_rate_limited():
    c = client()
    codes = [c.post("/api/auth/login", json={"email": c.email, "password": "wrong"}).status_code for _ in range(9)]
    assert codes[:8] == [401] * 8 and codes[8] == 429


def signed(event):
    body, t = json.dumps(event), int(time.time())
    return body, {"stripe-signature": f"t={t},v1=" + hmac.new(b"whsec_test", f"{t}.{body}".encode(), hashlib.sha256).hexdigest()}


def test_stripe_webhook(monkeypatch):
    monkeypatch.setattr(config, "STRIPE_WEBHOOK_SECRET", "whsec_test")
    c = client()
    cus = "cus_" + c.uid
    set_user(c.uid, stripe_customer=cus)
    state = {"id": "sub_1", "customer": cus, "status": "active", "items": {"data": [{"price": {"id": "price_pro"}}]}}
    monkeypatch.setattr(billing, "fetch_subscription", lambda i: state)
    event = {"id": "evt_1", "object": "event", "type": "customer.subscription.created", "data": {"object": {"id": "sub_1", "object": "subscription"}}}
    plan = lambda: c.get("/api/auth/me").json()["plan"]  # noqa: E731
    body, h = signed(event)
    anon = TestClient(app)
    assert anon.post("/api/billing/webhook", content=body, headers={"stripe-signature": "t=1,v1=bad"}).status_code == 400
    assert plan() == "free"
    assert anon.post("/api/billing/webhook", content=body, headers=h).status_code == 200
    assert plan() == "pro"
    assert c.post("/api/auth/delete", json={"password": "correct horse"}).status_code == 409
    state["status"] = "canceled"
    assert anon.post("/api/billing/webhook", content=body, headers=h).status_code == 200
    assert plan() == "free"


def test_delete_account_removes_files():
    c = client()
    d = up(c)
    assert c.post("/api/auth/delete", json={"password": "nope"}).status_code == 403
    assert c.post("/api/auth/delete", json={"password": "correct horse"}).status_code == 200
    assert not storage.files.names(d)


def test_ai_answers_are_validated(monkeypatch):
    c = client()
    d = up(c)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    reply = lambda **r: monkeypatch.setattr(ai, "_call", lambda *a: json.dumps({"understood": True, **r}))  # noqa: E731
    reply(chart="bar", measures=["drop table"])
    assert c.post(f"/api/datasets/{d}/ask", json={"question": "zzz qqq"}).status_code == 422
    reply(chart="kpi", measures=["sum:Sales"], filters=None)
    assert c.post(f"/api/datasets/{d}/ask", json={"question": "zzz qqq"}).status_code == 200


def test_powerbi_zip():
    c = client("pro")
    z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/datasets/{up(c)}/export/powerbi").content))
    names = z.namelist()
    assert "Dashboard.pbip" in names and "Data.csv" in names
    for n in names:
        if n.endswith((".json", ".pbip", ".pbir", ".pbism", ".platform")):
            json.loads(z.read(n))


def test_web_route_does_not_leak_files():
    c = TestClient(app)
    for p in ("/..%2f..%2fserver%2fapp%2fconfig.py", "/%2e%2e/%2e%2e/server/.env"):
        assert "SECRET" not in c.get(p).text and "GEMINI" not in c.get(p).text
    assert c.get("/api/nope").status_code == 404


def test_site_details_and_deleted_data_leaves_memory(monkeypatch):
    monkeypatch.setattr(config, "LEGAL_NAME", "Acme")
    assert client().get("/api/site").json() == {"name": "Acme", "email": "", "country": "", "ai": False, "ai_summary": False}
    c = client()
    d = up(c)
    c.get(f"/api/datasets/{d}")
    assert any(k[0] == d for k in storage.memory.held)
    c.delete(f"/api/datasets/{d}")
    assert not any(k[0] == d for k in storage.memory.held)


def test_production_needs_legal_details():
    env = {**os.environ, "APP_ENV": "production", "LEGAL_NAME": "", "SUPPORT_EMAIL": "", "LEGAL_COUNTRY": ""}
    run = lambda **kw: subprocess.run([sys.executable, "-c", "import app.config"], env={**env, **kw}, cwd=config.ROOT, capture_output=True, text=True)
    assert "LEGAL_NAME" in run().stderr
    assert run(LEGAL_NAME="Acme", SUPPORT_EMAIL="help@example.com", LEGAL_COUNTRY="India").returncode == 0


def test_opening_right_after_an_upload_reads_nothing_back(monkeypatch):
    c = client()
    d = up(c)
    real = storage.files.read
    monkeypatch.setattr(storage.files, "read", lambda *a: pytest.fail("read a file"))
    now = [c.get(f"/api/datasets/{d}").json(), c.post(f"/api/datasets/{d}/dashboard", json={}).json()]
    monkeypatch.setattr(storage.files, "read", real)
    storage.memory.forget()
    assert now == [c.get(f"/api/datasets/{d}").json(), c.post(f"/api/datasets/{d}/dashboard", json={}).json()]


def test_comments_are_only_loaded_for_the_table():
    """Long text is stored apart from what the charts use."""
    c = client()
    d = up(c, "Date,Region,Comment,Sales\n" + "\n".join(f"2024-{i % 12 + 1:02d}-05,{'NS'[i % 2]},the customer said number {i} was late and asked for a refund or a new one as soon as possible,{i}" for i in range(80)))
    assert any(n.endswith(".later.csv.gz") for n in storage.files.names(d))
    storage.memory.forget()
    board = c.post(f"/api/datasets/{d}/dashboard", json={}).json()
    assert board["tiles"] and not any(t["error"] for t in board["tiles"])
    page = c.get(f"/api/datasets/{d}/rows").json()
    assert page["columns"] == ["Date", "Region", "Comment", "Sales"] and "number 3 was late" in page["rows"][3][2]
    assert "number 79 was late" in c.get(f"/api/datasets/{d}/export/csv").text
    assert c.post(f"/api/datasets/{d}/clean", json={}).status_code == 200 and c.get(f"/api/datasets/{d}/rows").json() == page


@pytest.mark.parametrize("port", [587, 465])
def test_reset_email_is_sent_over_a_checked_connection(monkeypatch, port):
    log = []

    class Server:
        def __init__(self, host, port, timeout, context=None):
            log.append(("open", host, port, context and context.verify_mode))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, context):
            log.append(("tls", context.verify_mode, context.check_hostname))

        def login(self, user, password):
            log.append(("login", user, password))

        def send_message(self, m):
            log.append(m)
    monkeypatch.setattr(auth.smtplib, "SMTP", Server)
    monkeypatch.setattr(auth.smtplib, "SMTP_SSL", Server)
    for k, v in {"SMTP_HOST": "smtp.example.com", "SMTP_PORT": port, "SMTP_USER": "me@example.com", "SMTP_PASSWORD": "pw"}.items():
        monkeypatch.setattr(config, k, v)
    c = client()
    for _ in range(4):
        assert client().post("/api/auth/forgot", json={"email": c.email}).json() == {"ok": True}
    sent = [m for m in log if not isinstance(m, tuple)]
    assert len(sent) == 3       # the fourth is held back quietly
    assert sent[0]["To"] == c.email and sent[0]["From"] == "DashGen AI <me@example.com>" and "/reset#" in sent[0].get_content()
    assert log[0] == ("open", "smtp.example.com", port, ssl.CERT_REQUIRED if port == 465 else None)
    assert port == 465 or log[1] == ("tls", ssl.CERT_REQUIRED, True)


def test_a_broken_mail_server_is_not_shown_to_visitors(monkeypatch):
    def down(*a, **k):
        raise OSError("no route")
    monkeypatch.setattr(auth.smtplib, "SMTP", down)
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.example.com")
    c = client()
    assert client().post("/api/auth/forgot", json={"email": c.email}).json() == {"ok": True}


def test_cleaned_data_downloads_as_excel(monkeypatch):
    c = client()        # on the Free plan too
    rows = "\n".join(f'2024-01-{i % 28 + 1:02d},00{i % 7}1,{"=1+1" if i == 3 else "Fish & <chips>"},"$1,{i:03d}.50"' for i in range(60))
    d = c.post("/api/datasets", files={"file": ("shop.csv", "Order Date,Shop Code,Note,Sales\n" + rows, "text/csv")}).json()["id"]
    r = c.get(f"/api/datasets/{d}/export/excel")
    assert r.status_code == 200 and r.headers["content-disposition"].endswith('- cleaned.xlsx"')
    sheet = openpyxl.load_workbook(io.BytesIO(r.content)).active
    table = list(sheet.iter_rows())
    assert [x.value for x in table[0]] == ["Order Date", "Shop Code", "Note", "Sales"] and len(table) == 61
    first = table[1]
    assert first[0].value == dt.datetime(2024, 1, 1) and first[0].is_date and first[1].value == "0001" and first[2].value == "Fish & <chips>" and first[3].value == 1000.5
    assert table[4][2].value == "=1+1" and table[4][2].data_type == "s"       # shown, never calculated
    monkeypatch.setattr(excel, "MAX_CELLS", 10)
    assert c.get(f"/api/datasets/{d}/export/excel").status_code == 413 and c.get(f"/api/datasets/{d}/export/csv").status_code == 200


def test_excel_keeps_values_it_cannot_hold():
    df = pd.DataFrame({"When": pd.to_datetime(pd.Series(["1850-05-01", "2024-02-03 10:30:00", None], dtype=object), format="mixed").astype("datetime64[us]"),
                       "Big": pd.array([12345678901234567, 5, None], dtype="Int64"), "Text": ["a\x01b", "#N/A", None], "=Head": [1.5, float("nan"), float("inf")]})
    model = {"fields": [{"name": "When", "type": "date", "has_time": True}, {"name": "Big", "type": "integer"}, {"name": "Text", "type": "text"}, {"name": "=Head", "type": "number"}]}
    cells = list(openpyxl.load_workbook(io.BytesIO(excel.workbook(df, model))).active.iter_rows())
    assert [x.value for x in cells[0]] == ["When", "Big", "Text", "=Head"] and cells[0][3].data_type == "s"
    assert [x.value for x in cells[1]] == ["1850-05-01 00:00:00", "12345678901234567", "ab", 1.5]
    assert [x.value for x in cells[2]] == [dt.datetime(2024, 2, 3, 10, 30), 5, "#N/A", None] and cells[2][2].data_type == "s"
    assert len(cells) == 3 or all(x.value is None for x in cells[3])
