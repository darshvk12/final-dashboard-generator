import os
import tempfile

# Set before the app is imported, so tests never touch real data, Stripe, Gemini or email.
os.environ.update(DATA_DIR=tempfile.mkdtemp(prefix="dashgen-test-"), SECRET_KEY="test-only-" + "x" * 40, APP_ENV="development", DATABASE_URL="",
                  APP_URL="http://localhost:5173", STRIPE_SECRET_KEY="", STRIPE_WEBHOOK_SECRET="whsec_test", STRIPE_PRICE_PRO="price_pro",
                  STRIPE_PRICE_BUSINESS="price_biz", GEMINI_API_KEY="", GOOGLE_AI_KEY="", SMTP_HOST="", SUPABASE_URL="", SUPABASE_SECRET_KEY="", SUPABASE_BUCKET="")
# TEST_DATABASE_URL runs the same tests on Postgres.
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{os.environ['DATA_DIR']}/test.db"
