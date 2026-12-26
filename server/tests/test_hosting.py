"""How the app behaves on Vercel. Settings are read at import, so each case runs in its own process."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = {"VERCEL": "1", "VERCEL_ENV": "production", "VERCEL_PROJECT_PRODUCTION_URL": "dash.example.com", "VERCEL_URL": "dash-abc.vercel.app", "SECRET_KEY": "x" * 40,
        "DATABASE_URL": "postgres://u:p@db.example.com/x", "LEGAL_NAME": "A", "SUPPORT_EMAIL": "a@example.com", "LEGAL_COUNTRY": "India", "FILES_IN_DATABASE": "", "APP_URL": "", "APP_ENV": "", "DATA_DIR": "",
        "SUPABASE_URL": "", "SUPABASE_SECRET_KEY": "", "SUPABASE_BUCKET": "", "MAX_UPLOAD_MB": ""}


def settings(**env):
    code = "import json; from app import config as c; print(json.dumps([c.APP_URL, c.DATABASE_URL, c.PRODUCTION, c.FILES_IN_DATABASE, c.MAX_UPLOAD_MB, c.MAX_REQUEST_MB]))"
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**os.environ, **BASE, **env}, capture_output=True, text=True)


def test_vercel_settings():
    assert json.loads(settings().stdout) == ["https://dash.example.com", "postgresql+psycopg://u:p@db.example.com/x", True, True, 4, 4]
    assert json.loads(settings(APP_URL="https://my.example.com/").stdout)[0] == "https://my.example.com"
    assert json.loads(settings(VERCEL_ENV="preview", APP_URL="https://my.example.com").stdout)[0] == "https://dash-abc.vercel.app"


def test_vercel_refuses_to_lose_data_or_run_without_a_secret():
    assert "DATABASE_URL" in settings(DATABASE_URL="").stderr
    assert "SECRET_KEY" in settings(SECRET_KEY="").stderr


def test_supabase_lifts_the_upload_limit():
    ok = {"SUPABASE_URL": "https://abc.supabase.co/", "SUPABASE_SECRET_KEY": "sb_secret_x"}
    assert json.loads(settings(**ok).stdout)[4:] == [50, 4]
    assert "both" in settings(**{**ok, "SUPABASE_SECRET_KEY": ""}).stderr
    assert "publishable" in settings(**{**ok, "SUPABASE_SECRET_KEY": "sb_publishable_x"}).stderr
    assert "should look like" in settings(**{**ok, "SUPABASE_URL": "https://abc.supabase.co/rest/v1"}).stderr


def test_vercel_dev_is_development():
    out = json.loads(settings(VERCEL_ENV="development", DATABASE_URL="").stdout)
    assert out[1].startswith("sqlite") and out[2:4] == [False, False]


def test_vercel_json_routes():
    c = json.loads((ROOT.parent / "vercel.json").read_text(encoding="utf-8"))
    assert [r["destination"]["service"] for r in c["rewrites"]] == ["server", "web"] and c["rewrites"][0]["source"] == "/api/(.*)"
    assert set(c["services"]) == {"server", "web"}
