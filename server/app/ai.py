"""Optional Gemini help. Only column names, chart definitions and computed summaries are sent, never rows.

The app works without a key. The model never supplies numbers for charts: it can only pick from
existing measures and columns, and its choice goes through the same validation as any other request.
"""
from __future__ import annotations

import json
import logging

import httpx

from . import config
from .engine.charts import CATALOG
from .engine.model import TIME_KINDS

log = logging.getLogger("dashgen")


def enabled() -> bool:
    return bool(config.GEMINI_API_KEY)


def _call(prompt: str, as_json: bool) -> str | None:
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2, **({"responseMimeType": "application/json"} if as_json else {})}}
    try:
        r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent",
                       headers={"x-goog-api-key": config.GEMINI_API_KEY}, json=body, timeout=25)
        r.raise_for_status()
        return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"]).strip()
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        log.warning("Gemini request failed: %s", type(e).__name__)
        return None


def summarise(name: str, insights: list[dict]) -> str | None:
    if not enabled() or not insights:
        return None
    text = _call("Write a 3-sentence summary for a business owner using only these findings. Do not add numbers, causes or advice that "
                 f"aren't in them. Plain text only.\nDataset: {name}\nFindings: {json.dumps([{k: i[k] for k in ('title', 'detail')} for i in insights])}", False)
    return text[:2000] if text else None


def to_query(question: str, model: dict) -> dict | None:
    if not enabled():
        return None
    schema = {"measures": [{"id": m["id"], "name": m["name"], "about": m["description"]} for m in model["measures"] if m["kind"] not in TIME_KINDS],
              "group_columns": [f["name"] for f in model["fields"] if f["role"] == "dimension"], "dates": model["span"]}
    text = _call("Translate the question into a JSON chart request. Use only ids and columns from the schema. Reply with JSON: "
                 '{"understood": bool, "query": {"chart": "' + "|".join(CATALOG) + '", "measures": [id], "dimension": column|null, "series": column|null, '
                 '"grain": "day|month|year"|null, "sort": "asc|desc", "top": int}, "filters": {"values": {}, "from": "YYYY-MM-DD"|null, "to": "YYYY-MM-DD"|null}}. '
                 f"Set understood to false if the schema can't answer it.\nSchema: {json.dumps(schema)}\nQuestion: {json.dumps(question)}", True)
    try:
        d = json.loads(text) if text else None
        return d if isinstance(d, dict) and d.get("understood") and isinstance(d.get("query"), dict) else None
    except ValueError:
        return None
