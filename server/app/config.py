"""All settings come from environment variables (or server/.env in development)."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

PRODUCTION = os.getenv("APP_ENV", "development") == "production"
APP_URL = os.getenv("APP_URL", "http://localhost:5173").rstrip("/")
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}")
WEB_DIST = Path(os.getenv("WEB_DIST", ROOT.parent / "web" / "dist"))
SESSION_DAYS = 14
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "50"))

STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")
STRIPE_PRICES = {"pro": os.getenv("STRIPE_PRICE_PRO", ""), "business": os.getenv("STRIPE_PRICE_BUSINESS", "")}

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "") or os.getenv("GOOGLE_AI_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest")

SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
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
