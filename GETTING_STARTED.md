# DashGen AI

Upload a CSV or Excel file. The app cleans it, lists every correction, asks what the dashboard is for, builds it from the answers with 61 chart types to draw on, answers questions in plain English and writes the matching DAX. Paid plans can export a Power BI project and share dashboards by link.

- `server/`: Python API (FastAPI and pandas). `server/app/engine/` holds the cleaning, dashboard, question and DAX logic.
- `web/`: React website. The server serves the built files, so there is one address.
- The other folders (`backend/`, `Pages/`, `components/`, `src/`, `frontend/`) are the earlier version. The new app doesn't use them.

## Run it on Windows

You need Python 3.11 or newer and Node 20.19 or newer.

Double-click `start.bat`. Your browser opens http://localhost:8000 after a few seconds. The first start takes longer, because it installs what the app needs. Close the black window to stop the app.

Data is kept in `server/data`.

## Run the tests

```powershell
server\.venv\Scripts\python.exe -m pip install -r server\requirements-dev.txt
cd server
.venv\Scripts\python.exe -m pytest -q
```

## Settings

Copy `server/.env.example` to `server/.env`. Every setting is explained there. Never commit `.env`.

- **AI (optional):** without a key, questions use the built-in parser. With `GEMINI_API_KEY`, Gemini handles questions the parser can't. It receives your question, column names, the date range and the findings, which include totals and category names. It never receives your rows.
- **Plans:** limits are in `PLANS` in `server/app/config.py`.

## Before you launch

1. Host it: build the `Dockerfile` and mount a persistent disk at `/data`. Set `APP_URL` (https), `SECRET_KEY` and `DATABASE_URL` (Postgres). Run one instance, because rate limits are kept in memory.
2. In Stripe, create a monthly price for Pro and one for Business. Set `STRIPE_SECRET_KEY`, `STRIPE_PRICE_PRO` and `STRIPE_PRICE_BUSINESS`, and make the `PRICE_LABEL_` settings match.
3. Add a Stripe webhook to `https://your-domain/api/billing/webhook` for the `customer.subscription.created`, `.updated` and `.deleted` events. Put its signing secret in `STRIPE_WEBHOOK_SECRET`. Turn on the Stripe customer portal so people can cancel.
4. Set the `SMTP_` values and `MAIL_FROM`, so password resets are sent.
5. Set `LEGAL_NAME`, `SUPPORT_EMAIL` and `LEGAL_COUNTRY`; the app won't start in production without them. The text is in `web/src/pages/Legal.jsx`. Have a lawyer check it, especially the refund, liability and privacy parts. It promises that cancelled plans run to the end of the paid month (choose that in the Stripe portal settings) and that you email customers before price or policy changes.
6. Buy a plan in Stripe test mode, then cancel it, before switching to live keys.
