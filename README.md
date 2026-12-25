# DashGen AI

Turn a messy spreadsheet into a dashboard. Upload a CSV or Excel file, say what you need to know, and DashGen cleans the data, builds the dashboard and writes the matching DAX for Power BI.

## What it does

- **Cleans your data** and lists every correction. Gaps and misspellings are fixed only when other rows in the file prove the answer. Unusual values are pointed out, never altered.
- **Asks what the dashboard is for,** then builds it from your answers. Each chart says which question it answers.
- **Offers 61 chart types,** from bars and lines to maps, Sankey diagrams and forecasts, and suggests the ones that suit your data.
- **Answers questions in plain English,** such as "total sales by region", "cost per click by channel" or "who left in 2024". If it can't match part of a question to your data, it says so instead of guessing.
- **Writes DAX measures.** Paid plans can also export a Power BI project and share dashboards by link.
- **Includes accounts, plans and billing,** with terms and privacy pages.

## How it's organised

- `server/`: Python API (FastAPI and pandas). `server/app/engine/` holds the cleaning, dashboard, chart, question and DAX logic.
- `web/`: React website. The server serves the built files, so there is one address.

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

- **AI (optional):** without a key, questions use the built-in parser. With `GEMINI_API_KEY`, Gemini handles questions the parser can't. It receives the question, column names and the date range, never rows or values. The app checks its reply against the file and works out every number itself. Test your key with `python -m app.ai` from `server/`. `GEMINI_SUMMARY=1` also writes a short summary of each file, which sends totals and category names. On Google's free tier, Google may use what it receives to improve its products, so use the paid tier for customers.
- **Plans:** limits are in `PLANS` in `server/app/config.py`.

## Deploy on Vercel

`vercel.json` deploys two services on one domain: `server` answers `/api/...` and `web` answers everything else. The browser calls the server at `/api`, so the services need no bindings.

1. Create a Postgres database, for example with Neon or Supabase from the Vercel Marketplace.
2. Import the repository in Vercel and add these environment variables: `DATABASE_URL`, `SECRET_KEY`, `LEGAL_NAME`, `SUPPORT_EMAIL` and `LEGAL_COUNTRY`. The server won't start without them. Give preview deployments their own database.
3. In the project's environment variable settings, keep access to system environment variables turned on.
4. Follow steps 2 to 6 below. Set `APP_URL` if the site's address isn't the one Vercel shows for production.

What's different on Vercel:

- Uploads can be up to 4 MB, because Vercel refuses larger requests.
- Uploaded files are kept in Postgres, because Vercel doesn't keep files on disk.
- Rate limits are counted separately in each running copy of the server, so they are looser. Add a Vercel Firewall rate limit for `/api/auth/`.

## Before you launch

1. Host it on Vercel (above) or with Docker: build the `Dockerfile` and mount a persistent disk at `/data`. Set `APP_URL` (https), `SECRET_KEY` and `DATABASE_URL` (Postgres). Run one instance, because rate limits are kept in memory.
2. In Stripe, create a monthly price for Pro and one for Business. Set `STRIPE_SECRET_KEY`, `STRIPE_PRICE_PRO` and `STRIPE_PRICE_BUSINESS`, and make the `PRICE_LABEL_` settings match.
3. Add a Stripe webhook to `https://your-domain/api/billing/webhook` for the `customer.subscription.created`, `.updated` and `.deleted` events. Put its signing secret in `STRIPE_WEBHOOK_SECRET`. Turn on the Stripe customer portal so people can cancel.
4. Set the `SMTP_` values and `MAIL_FROM`, so password resets are sent.
5. Set `LEGAL_NAME`, `SUPPORT_EMAIL` and `LEGAL_COUNTRY`; the app won't start in production without them. The text is in `web/src/pages/Legal.jsx`. Have a lawyer check it, especially the refund, liability and privacy parts. It promises that cancelled plans run to the end of the paid month (choose that in the Stripe portal settings) and that you email customers before price or policy changes.
6. Buy a plan in Stripe test mode, then cancel it, before switching to live keys.
