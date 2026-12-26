from __future__ import annotations

import logging
import re
import secrets
import threading
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import ai, auth, billing, config, storage
from .auth import current_user, month
from .db import Dataset, Usage, User, create_tables, get_db, new_id
from .engine import ask as ask_engine
from .engine.cleaning import DEFAULT_OPTIONS, clean
from .engine.charts import CATALOG, is_wide
from .engine.dashboard import QUESTIONS, build_dashboard, catalogue, compute, focused, plan, read_goal, tile_title
from .engine.excel import too_big, workbook
from .engine.insights import build_insights
from .engine.loader import FILE_TYPES, UNREADABLE, LoadError, load_table
from .engine.model import labels_of, TIME_KINDS, build_model, date_table_dax, measure_dax, prepare, used_columns
from .engine.powerbi import build_zip, export_frame, measures_script
from .engine.query import QueryError, apply_filters, clean_filters, query_dax, run, validate

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("dashgen")
create_tables()
app = FastAPI(title="DashGen", docs_url=None if config.PRODUCTION else "/api/docs", redoc_url=None, openapi_url=None if config.PRODUCTION else "/api/openapi.json")
app.include_router(auth.router)
app.include_router(billing.router)
SAMPLE = config.ROOT / "samples" / "sample_sales.csv"
# Parsing is memory-heavy: a couple at a time keeps one server responsive.
_heavy = threading.Semaphore(2)


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path != "/api/billing/webhook" and request.headers.get("x-requested-with") != "dashgen":
        return JSONResponse({"detail": "Request blocked."}, 403)
    size = request.headers.get("content-length", "")
    if size.isdigit() and int(size) > (config.MAX_REQUEST_MB + 1) * 1024 * 1024:
        return JSONResponse({"detail": f"Files can be up to {config.MAX_REQUEST_MB} MB."}, 413)
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.url.path.startswith("/api/") and request.url.path != "/api/docs":
        r.headers["Cache-Control"] = "no-store"
    if config.PRODUCTION:
        r.headers["Content-Security-Policy"] = f"default-src 'self'; connect-src 'self' {config.SUPABASE_URL}; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'self'"
        r.headers["Strict-Transport-Security"] = "max-age=31536000"
    return r


@app.exception_handler(RequestValidationError)
async def invalid(_, e: RequestValidationError):
    first = e.errors()[0]
    return JSONResponse({"detail": str(first["msg"]).removeprefix("Value error, ")}, 422)


@app.exception_handler(QueryError)
async def bad_query(_, e: QueryError):
    return JSONResponse({"detail": str(e)}, 400)


@app.exception_handler(storage.StorageError)
async def storage_down(_, e: storage.StorageError):
    return JSONResponse({"detail": str(e)}, 503)


class NewUpload(BaseModel):
    filename: str = Field(max_length=255)
    size: int = Field(ge=0)


class Finished(BaseModel):
    filename: str = Field(max_length=255)


class Target(BaseModel):
    measure: str | None = Field(None, max_length=200)
    value: float = Field(gt=0, le=1e15)
    per: Literal["all", "month", "year"] = "all"


class Goals(BaseModel):
    """What the person said they need the dashboard for."""
    problem: str = Field("", max_length=1000)
    use: Literal["track", "problems", "report", "explore", "plan"] = "track"
    questions: list[str] = Field([], max_length=20)
    measures: list[str] = Field([], max_length=8)
    dimensions: list[str] = Field([], max_length=8)
    charts: list[str] = Field([], max_length=12)
    target: Target | None = None
    size: Literal["short", "standard", "detailed"] = "standard"
    style: Literal["simple", "mixed", "advanced"] = "mixed"


class Problem(BaseModel):
    problem: str = Field(max_length=1000)


class Rebuild(BaseModel):
    automatic: bool = False


class Filters(BaseModel):
    filters: dict[str, Any] = {}


class QueryBody(Filters):
    query: dict[str, Any]


class Ask(BaseModel):
    question: str = Field(min_length=2, max_length=300)


class Patch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    tiles: list[dict[str, Any]] | None = Field(None, max_length=40)


class Options(BaseModel):
    remove_duplicates: bool = True
    repair: bool = True
    merge_similar: bool = False
    remove_totals: bool = True
    fill_text: bool = True
    fill_numbers: str = Field("blank", pattern="^(blank|median|zero)$")
    date_order: str = Field("auto", pattern="^(auto|dmy|mdy)$")


def own(dataset_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Dataset:
    d = db.get(Dataset, dataset_id)
    if not d or d.user_id != user.id:
        raise HTTPException(404, "Dataset not found.")
    return d


def shared(token: str, db: Session = Depends(get_db)) -> Dataset:
    d = db.scalar(select(Dataset).where(Dataset.share_token == token)) if len(token) > 20 else None
    owner = db.get(User, d.user_id) if d else None
    if not d or not config.PLANS[owner.plan]["sharing"]:
        raise HTTPException(404, "This link is no longer active.")
    return d


def analyse(content: bytes, filename: str, name: str, max_rows: int, options: dict, goals: dict | None = None):
    with _heavy:
        raw, notes = load_table(content, filename, max_rows)
        df, report = clean(raw, options)
        if df.empty:
            raise LoadError("No rows were left after removing empty and total lines.")
        report["steps"] = notes + report["steps"]
        model = build_model(df, report["types"], report["formats"])
        frame = prepare(df, model)
        goals = known_goals(goals, model)
        tiles, notes = plan(frame, model, goals) if goals else (build_dashboard(frame, model), [])
        report.update(preview=preview(frame, model, tiles), goals=goals, goal_notes=notes)
        return df, report, model, tiles, build_insights(frame, focused(model, goals), report["steps"])


def known_goals(goals: dict | None, model: dict) -> dict | None:
    """The answers, without anything this dataset doesn't have."""
    if not goals:
        return None
    measures = {m["id"] for m in model["measures"] if m["kind"] not in TIME_KINDS}
    dims = {f["name"] for f in model["fields"] if f["role"] == "dimension"}
    keep = lambda key, allowed: [x for x in dict.fromkeys(goals[key]) if x in allowed]  # noqa: E731
    target = goals["target"]
    if target and target["measure"] not in measures:
        target = {**target, "measure": None} if not target["measure"] else None
    if target and not model["date"]:
        target = {**target, "per": "all"}
    return {**goals, "problem": goals["problem"].strip(), "measures": keep("measures", measures), "dimensions": keep("dimensions", dims), "charts": keep("charts", CATALOG),
            "questions": keep("questions", {q[0] for q in QUESTIONS}), "target": target}


def preview(frame, model: dict, tiles: list[dict]) -> dict | None:
    """The first chart in miniature, for the dataset list."""
    t = next((t for kind in ("line", "bar") for t in tiles if t["query"]["chart"] == kind), None)
    done = compute(frame, model, [t], {})[0] if t else {}
    if not done.get("data"):
        return None
    return {"title": t["title"], "chart": t["query"]["chart"], "values": [r["m0"] for r in done["data"]["rows"]][:36]}


def frame_of(d: Dataset):
    if "derived" not in d.model:        # analysed before these existed; prepare adds them to the model
        return prepare(storage.load_used(d.id, d.revision), d.model)
    return storage.memory.get((d.id, d.revision, "frame"), lambda: prepare(storage.load_used(d.id, d.revision), d.model))


def keep_table(dataset_id: str, revision: str, df, report: dict, model: dict):
    """Store a cleaned table and have it ready, as the dashboard opens straight after."""
    table = storage.save_clean(dataset_id, revision, df, report["types"], used_columns(model))
    storage.memory.put((dataset_id, revision, "frame"), prepare(table, model))


def brief(d: Dataset) -> dict:
    return {"id": d.id, "name": d.name, "filename": d.filename, "rows": d.rows, "columns": d.columns, "created_at": d.created_at.isoformat() + "Z", "shared": bool(d.share_token),
            "charts": len(d.tiles), "fixes": d.report.get("fixes", 0), "preview": d.report.get("preview"),
            "headline": next((i["title"] for i in d.insights if i["kind"] != "quality"), None)}


def filter_options(d: Dataset, frame) -> list[dict]:
    out = []
    for f in d.model["fields"]:
        if f["role"] == "dimension" and 2 <= f["distinct"] <= 60:
            vals = labels_of(frame, d.model, f["name"])
            key = (lambda v: f["order"].get(v, 99)) if f.get("order") else (lambda v: float(v) if v.lstrip("-").isdigit() else 1e9) if f.get("ordinal") else str.lower
            out.append({"column": f["name"], "values": sorted(vals, key=key)})
    return out[:8]


def public_model(model: dict) -> dict:
    return {"measures": [{**{k: m[k] for k in ("id", "name", "kind", "format", "description", "additive")}, "dax": measure_dax(model, m)} for m in model["measures"]],
            "fields": [{k: f.get(k) for k in ("name", "type", "role", "distinct", "missing")} for f in model["fields"]], "date": model["date"], "span": model["span"]}


def render(d: Dataset, filters: dict) -> dict:
    frame = frame_of(d)
    f = clean_filters(d.model, filters)
    sub = apply_filters(frame, d.model, f)
    return {"tiles": compute(sub, d.model, d.tiles, f), "rows": len(sub), "total_rows": d.rows}


def check_room(user: User, db: Session) -> dict:
    limits = config.PLANS[user.plan]
    if db.scalar(select(func.count()).select_from(Dataset).where(Dataset.user_id == user.id)) >= limits["datasets"]:
        raise HTTPException(402, f"Your {limits['name']} plan holds {limits['datasets']} datasets. Delete one or upgrade to add more.")
    return limits


def ingest(content: bytes, filename: str, name: str, user: User, db: Session, stored: str | None = None) -> dict:
    """`stored` is the dataset id under which the original is already in storage."""
    limits = check_room(user, db)
    try:
        df, report, model, tiles, insights = analyse(content, filename, name, limits["rows"], dict(DEFAULT_OPTIONS))
    except LoadError as e:
        raise HTTPException(400, str(e)) from None
    d = Dataset(id=stored or new_id(), user_id=user.id, name=name[:200], filename=filename[:255], rows=len(df), columns=df.shape[1], report=report, model=model,
                tiles=tiles, insights=insights, revision=new_id(), summary=ai.summarise(name, insights))
    try:
        if not stored:
            storage.save_original(d.id, content, Path(filename).suffix.lower())
        keep_table(d.id, d.revision, df, report, model)
        db.add(d)
        db.commit()
    except Exception:
        storage.delete(d.id)
        raise
    return brief(d)


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"ok": True}


@app.get("/api/site")
def site():
    return {"name": config.LEGAL_NAME, "email": config.SUPPORT_EMAIL, "country": config.LEGAL_COUNTRY, "ai": ai.enabled(), "ai_summary": ai.enabled() and config.GEMINI_SUMMARY}


@app.get("/api/datasets")
def datasets(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [brief(d) for d in db.scalars(select(Dataset).where(Dataset.user_id == user.id).order_by(Dataset.created_at.desc()))]


@app.post("/api/datasets")
def upload(file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    auth.limiter.check(f"upload:{user.id}", 30, 600)
    limit = config.MAX_REQUEST_MB * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"Files can be up to {config.MAX_REQUEST_MB} MB.")
    filename = base_name(file.filename)
    return ingest(content, filename, title_of(filename), user, db)


def base_name(filename: str | None) -> str:
    return Path((filename or "data.csv").replace("\\", "/")).name


def title_of(filename: str) -> str:
    return Path(filename).stem.replace("_", " ").strip() or "Dataset"


@app.post("/api/uploads")
def start_upload(body: NewUpload, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Where the browser should send a file: an address in Supabase, or nothing when it should post it to /api/datasets."""
    if body.size > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"Files can be up to {config.MAX_UPLOAD_MB} MB.")
    if not config.SUPABASE_URL:
        return {"url": None}
    auth.limiter.check(f"upload:{user.id}", 30, 600)
    ext = Path(base_name(body.filename)).suffix.lower()
    if ext not in FILE_TYPES:
        raise HTTPException(400, UNREADABLE)
    check_room(user, db)
    storage.tidy()
    folder, url = storage.start_upload(user.id, ext)
    return {"id": folder, "url": url}


@app.post("/api/uploads/{folder}/finish")
def finish_upload(folder: str, body: Finished, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ext = storage.claim_upload(folder, user.id)
    if not ext:
        raise HTTPException(404, "This upload has ended. Choose the file again.")
    filename = Path(base_name(body.filename)).stem + ext
    try:
        content = storage.files.read(folder, f"original{ext}")
        if len(content) > config.MAX_UPLOAD_MB * 1024 * 1024:
            raise HTTPException(413, f"Files can be up to {config.MAX_UPLOAD_MB} MB.")
        return ingest(content, filename, title_of(filename), user, db, stored=folder)
    except FileNotFoundError:
        raise HTTPException(400, "The file didn't arrive. Choose it again.") from None
    except Exception:
        storage.delete(folder)
        raise


@app.post("/api/datasets/sample")
def sample(user: User = Depends(current_user), db: Session = Depends(get_db)):
    auth.limiter.check(f"upload:{user.id}", 30, 600)
    return ingest(SAMPLE.read_bytes(), "sample_sales.csv", "Sample sales", user, db)


@app.get("/api/datasets/{dataset_id}")
def detail(d: Dataset = Depends(own)):
    return {**brief(d), "report": d.report, "model": public_model(d.model), "insights": d.insights, "summary": d.summary,
            "filters": filter_options(d, frame_of(d)), "share_token": d.share_token}


@app.patch("/api/datasets/{dataset_id}")
def edit(body: Patch, d: Dataset = Depends(own), db: Session = Depends(get_db)):
    if body.name is not None:
        d.name = body.name.strip() or d.name
    if body.tiles is not None:
        tiles, seen = [], set()
        for t in body.tiles:
            q = validate(d.model, t.get("query") or {})
            tid = str(t.get("id") or "")[:40]
            if not tid or tid in seen:
                tid = new_id()[:8]
            seen.add(tid)
            tiles.append({"id": tid, "title": str(t.get("title") or tile_title(d.model, q))[:120], "query": q, "wide": bool(t.get("wide")), **({"why": str(t["why"])[:200]} if t.get("why") else {})})
        d.tiles = tiles
    db.commit()
    return brief(d)


@app.delete("/api/datasets/{dataset_id}")
def remove(d: Dataset = Depends(own), db: Session = Depends(get_db)):
    db.delete(d)
    db.commit()
    storage.delete(d.id)
    return {"ok": True}


@app.post("/api/datasets/{dataset_id}/dashboard")
def dashboard(body: Filters, d: Dataset = Depends(own)):
    return render(d, body.filters)


@app.post("/api/datasets/{dataset_id}/rebuild")
def rebuild(body: Rebuild | None = None, d: Dataset = Depends(own), db: Session = Depends(get_db)):
    """Start the dashboard again, from the person's answers when there are any."""
    set_goals(d, None if body and body.automatic else d.report.get("goals"))
    db.commit()
    return {"ok": True}


def set_goals(d: Dataset, goals: dict | None) -> None:
    frame, goals = frame_of(d), known_goals(goals, d.model)
    d.tiles, notes = plan(frame, d.model, goals) if goals else (build_dashboard(frame, d.model), [])
    d.report = {**d.report, "goals": goals, "goal_notes": notes, "preview": preview(frame, d.model, d.tiles)}
    d.insights = build_insights(frame, focused(d.model, goals), d.report["steps"])


@app.get("/api/datasets/{dataset_id}/charts")
def charts(d: Dataset = Depends(own)):
    """Every chart type, whether this data suits it, and the choices for the questions step."""
    return catalogue(frame_of(d), d.model, d.report.get("goals"))


@app.post("/api/datasets/{dataset_id}/goals/read")
def goals_read(body: Problem, d: Dataset = Depends(own), user: User = Depends(current_user)):
    auth.limiter.check(f"goals:{user.id}", 60, 60)
    found = read_goal(body.problem, frame_of(d), d.model)
    return {k: found[k] for k in ("questions", "measures", "dimensions", "unread")}


@app.post("/api/datasets/{dataset_id}/goals")
def goals_save(body: Goals, d: Dataset = Depends(own), user: User = Depends(current_user), db: Session = Depends(get_db)):
    auth.limiter.check(f"goals:{user.id}", 60, 60)
    set_goals(d, body.model_dump())
    d.summary = ai.summarise(d.name, d.insights)
    db.commit()
    return {**brief(d), "notes": d.report["goal_notes"]}


@app.post("/api/datasets/{dataset_id}/clean")
def reclean(body: Options, d: Dataset = Depends(own), user: User = Depends(current_user), db: Session = Depends(get_db)):
    auth.limiter.check(f"upload:{user.id}", 30, 600)
    try:
        df, report, model, tiles, insights = analyse(storage.original(d.id), d.filename, d.name, config.PLANS["business"]["rows"], body.model_dump(), d.report.get("goals"))
    except LoadError as e:
        raise HTTPException(400, str(e)) from None
    kept = []
    for t in d.tiles:   # keep the user's own layout wherever its columns still exist
        try:
            kept.append({**t, "query": validate(model, t["query"])})
        except QueryError:
            pass
    rev = new_id()
    keep_table(d.id, rev, df, report, model)
    d.report, d.model, d.tiles, d.insights, d.revision, d.rows, d.columns = report, model, kept or tiles, insights, rev, len(df), df.shape[1]
    d.summary = ai.summarise(d.name, insights)
    db.commit()
    storage.drop_other_revisions(d.id, rev)
    return brief(d)


@app.post("/api/datasets/{dataset_id}/query")
def query(body: QueryBody, d: Dataset = Depends(own)):
    q = validate(d.model, body.query)
    f = clean_filters(d.model, body.filters)
    return {"title": tile_title(d.model, q), "query": q, "wide": is_wide(q), "dax": query_dax(d.model, q, f),
            "data": run(apply_filters(frame_of(d), d.model, f), d.model, q)}


def count_ask(user: User, db: Session):
    limit, m = config.PLANS[user.plan]["asks"], month()
    if not db.scalar(select(Usage.id).where(Usage.user_id == user.id, Usage.month == m)):
        db.add(Usage(user_id=user.id, month=m, asks=0))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    done = db.execute(update(Usage).where(Usage.user_id == user.id, Usage.month == m, Usage.asks < limit).values(asks=Usage.asks + 1))
    db.commit()
    if not done.rowcount:
        raise HTTPException(402, f"You've used all {limit:,} questions in your plan this month.")


@app.post("/api/datasets/{dataset_id}/ask")
def ask(body: Ask, d: Dataset = Depends(own), user: User = Depends(current_user), db: Session = Depends(get_db)):
    auth.limiter.check(f"ask:{user.id}", 30, 60)
    frame, by_ai = frame_of(d), False
    try:
        q, f, extra = ask_engine.interpret(body.question, frame, d.model, called=d.name)
    except ask_engine.NotUnderstood as e:
        guess = ai.read_question(body.question, frame, d.model, user.id)
        if not guess:
            raise HTTPException(422, str(e)) from None
        (q, f, extra), by_ai = guess, True
    data = run(apply_filters(frame, d.model, f), d.model, q)
    if by_ai and data.get("value") is None and not data.get("rows") and not data.get("points"):
        raise HTTPException(422, "I read that question with AI help, but no rows match it. Try wording it another way.")
    count_ask(user, db)
    text, value = ask_engine.answer(extra, q, f, frame, d.model, data)
    return {"answer": text, "value": value, "understood_as": ask_engine.describe(q, f, d.model), "by_ai": by_ai, "title": tile_title(d.model, q), "query": q, "wide": is_wide(q), "filters": f,
            "dax": query_dax(d.model, q, f), "data": data}


@app.get("/api/datasets/{dataset_id}/rows")
def rows(offset: int = 0, limit: int = 50, d: Dataset = Depends(own)):
    part = storage.load_clean(d.id, d.revision).iloc[max(0, offset): max(0, offset) + min(max(1, limit), 200)]
    text = export_frame(part, {**d.model, "date": None}).astype(object)
    return {"columns": list(part.columns), "total": d.rows, "rows": text.where(text.notna(), None).values.tolist()}


def in_parts(data: bytes, size: int = 256 * 1024):
    """Downloads are streamed, because Vercel refuses whole responses over 4.5 MB."""
    return (data[i:i + size] for i in range(0, len(data), size))


def attachment(name: str, ext: str) -> dict:
    safe = re.sub(r"[^A-Za-z0-9 _-]+", "", name).strip() or "dataset"
    return {"Content-Disposition": f'attachment; filename="{safe}{ext}"'}


@app.get("/api/datasets/{dataset_id}/export/csv")
def export_csv(d: Dataset = Depends(own)):
    text = export_frame(storage.load_clean(d.id, d.revision), {**d.model, "date": None}).to_csv(index=False)
    return StreamingResponse(in_parts(("\ufeff" + text).encode()), media_type="text/csv; charset=utf-8", headers=attachment(d.name, " - cleaned.csv"))


@app.get("/api/datasets/{dataset_id}/export/excel")
def export_excel(d: Dataset = Depends(own)):
    if too_big(d.rows, d.columns):
        raise HTTPException(413, "This table is too large for an Excel download. Download it as CSV instead.")
    with _heavy:
        data = workbook(storage.load_clean(d.id, d.revision), d.model)
    return StreamingResponse(in_parts(data), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers=attachment(d.name, " - cleaned.xlsx"))


@app.get("/api/datasets/{dataset_id}/dax")
def dax(d: Dataset = Depends(own)):
    return {"script": measures_script(d.model), "date_table": f"Date =\n{date_table_dax(d.model)}" if d.model["date"] else None}


@app.get("/api/datasets/{dataset_id}/export/powerbi")
def export_powerbi(d: Dataset = Depends(own), user: User = Depends(current_user)):
    if not config.PLANS[user.plan]["powerbi"]:
        raise HTTPException(402, "Power BI export is part of the Pro plan.")
    with _heavy:
        data = build_zip(d.name, storage.load_clean(d.id, d.revision), d.model, d.tiles)
    return StreamingResponse(in_parts(data), media_type="application/zip", headers=attachment(d.name, " - Power BI.zip"))


@app.post("/api/datasets/{dataset_id}/share")
def share(d: Dataset = Depends(own), user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not config.PLANS[user.plan]["sharing"]:
        raise HTTPException(402, "Sharing links are part of the Pro plan.")
    d.share_token = d.share_token or secrets.token_urlsafe(24)
    db.commit()
    return {"share_token": d.share_token}


@app.delete("/api/datasets/{dataset_id}/share")
def unshare(d: Dataset = Depends(own), db: Session = Depends(get_db)):
    d.share_token = None
    db.commit()
    return {"ok": True}


@app.get("/api/shared/{token}")
def shared_detail(d: Dataset = Depends(shared)):
    return {"name": d.name, "insights": [i for i in d.insights if i["kind"] != "quality"], "summary": d.summary, "filters": filter_options(d, frame_of(d)), "model": {"span": d.model["span"]}}


@app.post("/api/shared/{token}/dashboard")
def shared_dashboard(body: Filters, request: Request, d: Dataset = Depends(shared)):
    auth.limiter.check(f"shared:{auth.client_ip(request)}", 120, 60)
    done = render(d, body.filters)
    for t in done["tiles"]:     # the reasons quote the owner's own words
        t.pop("why", None)
    return done


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def unknown(path: str):
    raise HTTPException(404, "Not found.")


@app.get("/{path:path}", include_in_schema=False)
def web(path: str):
    """The built web app; unknown paths get index.html so page links work after a refresh."""
    root = config.WEB_DIST.resolve()
    target = (root / path).resolve()
    if path and target.is_file() and target.is_relative_to(root):
        return FileResponse(target)
    index = root / "index.html"
    if not index.is_file():
        raise HTTPException(404, "The web app isn't built. Run 'npm run build' in the web folder.")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
