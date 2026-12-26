"""Uploads that go straight to Supabase Storage. A small stand-in answers the way Supabase documents."""
import datetime as dt
import json

import httpx
import pytest
from .test_api import CSV, client, fresh_limits  # noqa: F401

from app import auth, config, storage
from app.db import SQLITE, SessionLocal, StoredFolder, engine, now

BUCKET = "dashgen-files"


class Stand:
    def __init__(self):
        self.objects, self.bucket, self.down, self.requests = {}, None, False, []

    def __call__(self, r: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        path, no = r.url.path.removeprefix("/storage/v1/"), lambda code, status=400: httpx.Response(status, json={"statusCode": str(code), "message": "no"})
        self.requests.append((r.method, path))
        if r.method == "PUT" and path.startswith("object/upload/sign/"):   # the browser: no key, only the token
            key = path.removeprefix(f"object/upload/sign/{BUCKET}/")
            if r.url.params.get("token") != f"for-{key}":
                return no(403)
            return no(409) if key in self.objects else self.put(key, r.content)
        if r.headers.get("apikey") != "sb_secret_test" or "authorization" in r.headers:
            return no(403)
        if path.startswith("object/upload/sign/"):
            key = path.removeprefix(f"object/upload/sign/{BUCKET}/")
            return httpx.Response(200, json={"url": f"/{path}?token=for-{key}"})
        if path == f"object/list/{BUCKET}":
            body = json.loads(r.content)
            return httpx.Response(200, json=[{"name": k.split("/")[1]} for k in self.objects if k.startswith(body["prefix"] + "/")])
        if path.startswith("object/authenticated/"):
            key = path.removeprefix(f"object/authenticated/{BUCKET}/")
            return httpx.Response(200, content=self.objects[key]) if key in self.objects else no(404)
        if r.method == "DELETE":
            for k in json.loads(r.content)["prefixes"]:
                self.objects.pop(k, None)
            return httpx.Response(200, json=[])
        if path.startswith("bucket"):
            if r.method == "GET":
                return httpx.Response(200, json=self.bucket) if self.bucket else no(404)
            self.bucket = {**(self.bucket or {}), **json.loads(r.content)}
            return httpx.Response(200, json={})
        return self.put(path.removeprefix(f"object/{BUCKET}/"), r.content)

    def put(self, key, content):
        self.objects[key] = content
        return httpx.Response(200, json={"Key": key})


@pytest.fixture
def cloud(monkeypatch):
    stand, before = Stand(), storage.files
    monkeypatch.setattr(config, "SUPABASE_URL", "https://x.supabase.co")
    monkeypatch.setattr(storage, "files", storage.Supabase("https://x.supabase.co", "sb_secret_test", BUCKET, older=before, transport=httpx.MockTransport(stand)))
    storage.memory.forget()
    with SessionLocal.begin() as s:
        s.query(StoredFolder).delete()
    stand.browser = httpx.Client(transport=httpx.MockTransport(stand))
    stand.older = before
    return stand


def begin(c, name="my_sales.csv", size=100):
    return c.post("/api/uploads", json={"filename": name, "size": size})


def finish(c, folder, name="my_sales.csv"):
    return c.post(f"/api/uploads/{folder}/finish", json={"filename": name})


def send(cloud, c, text=CSV):
    to = begin(c).json()
    assert cloud.browser.put(to["url"], content=text.encode()).status_code == 200
    return to


def age(hours=4):
    with SessionLocal.begin() as s:
        for row in s.query(StoredFolder):
            row.created_at = now() - dt.timedelta(hours=hours)


def test_without_supabase_the_browser_posts_to_the_server():
    c = client()
    assert begin(c).json() == {"url": None}
    assert begin(c, size=(config.MAX_UPLOAD_MB + 1) * 1024 * 1024).status_code == 413


def test_upload_dashboard_reclean_and_delete(cloud):
    c = client()
    to = send(cloud, c)
    d = finish(c, to["id"])
    assert d.status_code == 200 and d.json()["name"] == "my sales" and d.json()["rows"] == 36 and d.json()["id"] == to["id"]
    kinds = sorted(k.split("/")[1].split("-")[0].split(".")[0] for k in cloud.objects)
    assert kinds == ["clean", "clean", "original"]
    assert c.post(f"/api/datasets/{to['id']}/dashboard", json={}).json()["rows"] == 36
    assert c.post(f"/api/datasets/{to['id']}/clean", json={}).status_code == 200
    assert len(cloud.objects) == 3   # the earlier cleaned copy is gone
    assert c.get(f"/api/datasets/{to['id']}/export/csv").status_code == 200
    assert c.delete(f"/api/datasets/{to['id']}").status_code == 200 and not cloud.objects


def test_an_upload_belongs_to_one_person_and_works_once(cloud):
    c, other = client(), client()
    to = send(cloud, c)
    assert finish(other, to["id"]).status_code == 404 and cloud.objects
    assert finish(c, to["id"]).status_code == 200
    assert finish(c, to["id"]).status_code == 404 and len(cloud.objects) == 3
    assert cloud.browser.put(to["url"], content=b"changed").status_code == 400   # the file can't be swapped afterwards


def test_refused_before_anything_is_sent(cloud):
    c = client()
    assert begin(c, "a.pdf").status_code == 400
    assert begin(c, size=(config.MAX_UPLOAD_MB + 1) * 1024 * 1024).status_code == 413
    for _ in range(3):
        assert finish(c, send(cloud, c)["id"]).status_code == 200
    assert begin(c).status_code == 402
    auth.limiter.hits.clear()
    c.post("/api/auth/logout")
    assert begin(c).status_code == 401


def test_bad_missing_and_oversized_files_leave_nothing(cloud, monkeypatch):
    c = client()
    r = finish(c, send(cloud, c, "just one line")["id"])
    assert r.status_code == 400 and not cloud.objects
    r = finish(c, begin(c).json()["id"])
    assert r.status_code == 400 and "arrive" in r.json()["detail"]
    to = send(cloud, c)
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 0)
    assert finish(c, to["id"]).status_code == 413 and not cloud.objects


def test_unfinished_uploads_are_removed_later(cloud):
    c = client()
    left, kept = send(cloud, c), send(cloud, c)
    assert finish(c, kept["id"]).status_code == 200
    begin(c)
    assert any(k.startswith(left["id"]) for k in cloud.objects)   # may still be on its way
    age()
    assert finish(c, left["id"]).status_code == 404
    begin(c)
    assert not any(k.startswith(left["id"]) for k in cloud.objects) and any(k.startswith(kept["id"]) for k in cloud.objects)


def test_closing_the_account_removes_every_file(cloud):
    c = client()
    finish(c, send(cloud, c)["id"])
    send(cloud, c)
    assert cloud.objects
    assert c.post("/api/auth/delete", json={"password": "correct horse"}).status_code == 200 and not cloud.objects
    with SessionLocal() as s:
        assert not s.query(StoredFolder).filter(StoredFolder.user_id == c.uid).count()


def test_supabase_being_down(cloud):
    c = client()
    d = finish(c, send(cloud, c)["id"]).json()["id"]
    storage.memory.forget()
    cloud.down = True
    r = begin(c)
    assert r.status_code == 503 and "supabase" not in r.text.lower()
    assert c.get(f"/api/datasets/{d}").status_code == 503
    assert c.delete(f"/api/datasets/{d}").status_code == 200 and cloud.objects
    cloud.down = False
    age()
    begin(c)
    assert not cloud.objects   # the deletion was finished later


def test_datasets_made_before_supabase_still_open(cloud, monkeypatch):
    c = client()
    monkeypatch.setattr(storage, "files", cloud.older)
    d = c.post("/api/datasets", files={"file": ("t.csv", CSV)}).json()["id"]
    storage.memory.forget()
    monkeypatch.setattr(storage, "files", storage.Supabase("https://x.supabase.co", "sb_secret_test", BUCKET, older=cloud.older, transport=httpx.MockTransport(cloud)))
    assert c.get(f"/api/datasets/{d}").status_code == 200
    assert c.post(f"/api/datasets/{d}/clean", json={}).status_code == 200
    assert c.delete(f"/api/datasets/{d}").status_code == 200
    assert not cloud.older.names(d) and not cloud.objects


def test_the_bucket_is_private_and_limited(cloud):
    assert storage.files.set_up(50) == "created" and storage.files.set_up(20) == "ready"
    assert cloud.bucket["public"] is False and cloud.bucket["file_size_limit"] == 20 * 1024 * 1024


@pytest.mark.skipif(SQLITE, reason="Postgres only")
def test_tables_are_closed_to_supabases_own_api():
    with engine.connect() as conn:
        rows = conn.exec_driver_sql("SELECT relname, relrowsecurity FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'").all()
    assert len(rows) >= 5 and all(on for _, on in rows)
