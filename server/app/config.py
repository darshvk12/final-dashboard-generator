"""All settings come from environment variables (or server/.env in development)."""
from __future__ import annotations

import os
import re
import secrets
import tempfile
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# Vercel sets these. "vercel dev" runs on your own computer, so it counts as development.
VERCEL = bool(os.getenv("VERCEL")) and os.getenv("VERCEL_ENV") != "development"
PRODUCTION = os.getenv("APP_ENV") == "production" or VERCEL


def _app_url() -> str:
    """The address used in reset emails and Stripe links. A preview deployment links to itself."""
    host = os.getenv("VERCEL_PROJECT_PRODUCTION_URL" if os.getenv("VERCEL_ENV") == "production" else "VERCEL_URL") if VERCEL else ""
    own = os.getenv("APP_URL", "")
    if host and (not own or os.getenv("VERCEL_ENV") != "production"):
        return f"https://{host}"
    if VERCEL and not own:
        raise RuntimeError("Set APP_URL to the site's https:// address, or turn on system environment variables in the Vercel project settings.")
    return (own or "http://localhost:5173").rstrip("/")


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", "")
    if VERCEL and not url.startswith("postgres"):
        raise RuntimeError("Set DATABASE_URL to a Postgres database. Vercel doesn't keep files, so accounts and dashboards would be lost.")
    # Hosts hand out postgres:// addresses; SQLAlchemy needs the driver's name in them.
    return re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", url) or f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}"


APP_URL = _app_url()
DATA_DIR = Path(tempfile.gettempdir()) / "dashgen" if VERCEL else Path(os.getenv("DATA_DIR") or ROOT / "data")
DATABASE_URL = _database_url()
# With Supabase, files go in a private bucket and the browser sends uploads straight to it.
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY", "").strip()
SUPABASE_BUCKET = os.getenv("SUPABASE_BUCKET", "") or "dashgen-files"
if bool(SUPABASE_URL) != bool(SUPABASE_SECRET_KEY):
    raise RuntimeError("Set both SUPABASE_URL and SUPABASE_SECRET_KEY, or neither.")
if SUPABASE_URL and not re.fullmatch(r"https://[\w.-]+(:\d+)?|http://(localhost|127\.0\.0\.1)(:\d+)?", SUPABASE_URL):
    raise RuntimeError("SUPABASE_URL should look like https://your-project.supabase.co, with nothing after it.")
if SUPABASE_SECRET_KEY.startswith("sb_publishable_"):
    raise RuntimeError("SUPABASE_SECRET_KEY holds the publishable key. Use the secret key, which starts with sb_secret_.")
if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", SUPABASE_BUCKET):
    raise RuntimeError("SUPABASE_BUCKET can only have small letters, digits and hyphens.")
# Without Supabase, uploads live on disk, or in the database on hosts that don't keep files.
FILES_IN_DATABASE = VERCEL or os.getenv("FILES_IN_DATABASE", "") == "1"
WEB_DIST = Path(os.getenv("WEB_DIST", ROOT.parent / "web" / "dist"))
SESSION_DAYS = 14
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "") or "50")
# The part that passes through this server. Vercel refuses request bodies over 4.5 MB before they reach the app.
MAX_REQUEST_MB = min(MAX_UPLOAD_MB, 4) if VERCEL else MAX_UPLOAD_MB
if not SUPABASE_URL:
    MAX_UPLOAD_MB = MAX_REQUEST_MB

STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")
STRIPE_PRICES = {"pro": os.getenv("STRIPE_PRICE_PRO", ""), "business": os.getenv("STRIPE_PRICE_BUSINESS", "")}

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "") or os.getenv("GOOGLE_AI_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "") or "gemini-3.5-flash-lite"
# Asked when the first one is busy or over its limit.
GEMINI_BACKUP = os.getenv("GEMINI_BACKUP", "gemini-3.6-flash")
# The written summary sends totals and category names to Google, so it is a separate choice.
GEMINI_SUMMARY = os.getenv("GEMINI_SUMMARY", "") == "1"

SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "") or "587")
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
if SMTP_HOST == "smtp.gmail.com":       # Google shows app passwords in groups, with spaces that aren't part of them
    SMTP_PASSWORD = "".join(SMTP_PASSWORD.split())
MAIL_FROM = os.getenv("MAIL_FROM", "")

# Shown on the terms and privacy pages.
LEGAL_NAME = os.getenv("LEGAL_NAME", "")
SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL", "")
LEGAL_COUNTRY = os.getenv("LEGAL_COUNTRY", "")
if PRODUCTION and not (LEGAL_NAME and SUPPORT_EMAIL and LEGAL_COUNTRY):
    raise RuntimeError("Set LEGAL_NAME, SUPPORT_EMAIL and LEGAL_COUNTRY before running in production. The terms and privacy pages show them.")

# Limits are enforced by the server. Prices shown here are placeholders: the amount charged is whatever the Stripe price says.
PLANS = {
    "free": {"name": "Free", "price": os.getenv("PRICE_LABEL_FREE", "$0"), "datasets": 3, "rows": 10_000, "asks": 30, "powerbi": False, "sharing": False},
    "pro": {"name": "Pro", "price": os.getenv("PRICE_LABEL_PRO", "$19"), "datasets": 50, "rows": 250_000, "asks": 1_000, "powerbi": True, "sharing": True},
    "business": {"name": "Business", "price": os.getenv("PRICE_LABEL_BUSINESS", "$59"), "datasets": 500, "rows": 1_000_000, "asks": 10_000, "powerbi": True, "sharing": True},
}


def _secret() -> str:
    value = os.getenv("SECRET_KEY", "")
    if len(value) >= 32:
        return value
    if PRODUCTION:
        raise RuntimeError("Set SECRET_KEY to a random value of at least 32 characters before running in production.")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    f = DATA_DIR / "dev_secret.txt"
    if not f.exists():
        f.write_text(secrets.token_urlsafe(48))
    return f.read_text().strip()


SECRET_KEY = _secret()
