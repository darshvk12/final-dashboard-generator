"""Optional Gemini help with questions the built-in parser can't read.

The app works without a key. Gemini gets the question, column names and date range, never rows or values. It only
says which measures, columns and limits a question means. Everything it says is checked against the file here, and
the app works out every number itself. If any part doesn't fit, the question is declined as before.
"""
from __future__ import annotations

import json
import logging
import os
import re

import httpx
import pandas as pd
from fastapi import HTTPException

from . import auth, config
from .engine.charts import CATALOG
from .engine.model import TIME_KINDS, all_fields, groupable, labels_of, measure, words
from .engine.query import COMPARE, QueryError, clean_filters, validate
from .engine.wording import tokens

log = logging.getLogger("dashgen")
CHARTS = ("kpi", "bar", "line", "stacked", "grouped", "pie", "scatter")
FILTERS = ("values", "exclude", "where", "groups", "blank", "date", "from", "to")


def enabled() -> bool:
    return bool(config.GEMINI_API_KEY)


def _call(prompt: str, as_json: bool) -> str | None:
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0, **({"responseMimeType": "application/json"} if as_json else {})}}
    for n, name in enumerate(m for m in (config.GEMINI_MODEL, config.GEMINI_BACKUP) if m):
        try:
            r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{name}:generateContent",
                           headers={"x-goog-api-key": config.GEMINI_API_KEY}, json=body, timeout=(10, 20)[n])
            if r.status_code >= 400:
                log.warning("Gemini (%s) refused the request: HTTP %s", name, r.status_code)
                if r.status_code in (404, 429) or r.status_code >= 500:       # missing, over its limit or busy: try the other one
                    continue
                return None
            return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"] if not p.get("thought")).strip()
        except httpx.HTTPError as e:
            log.warning("Gemini (%s) did not answer: %s", name, type(e).__name__)
        except (KeyError, IndexError, TypeError, AttributeError, ValueError):
            log.warning("Gemini (%s) sent a reply that can't be read", name)
            return None
    return None


def summarise(name: str, insights: list[dict]) -> str | None:
    if not enabled() or not config.GEMINI_SUMMARY or not insights:
        return None
    text = _call("Write a 3-sentence summary for a business owner using only these findings. Do not add numbers, causes or advice that "
                 f"aren't in them. Plain text only.\nDataset: {name}\nFindings: {json.dumps([{k: i[k] for k in ('title', 'detail')} for i in insights])}", False)
    return text[:2000] if text else None


RULES = """You turn a question about one table into JSON. You never answer it or work out numbers.
Reply with only this JSON:
{"understood": true, "measures": [measure], "dimension": column or null, "series": column or null, "grain": "day|week|month|quarter|year" or null,
 "chart": "CHARTS", "sort": "desc|asc", "top": number or null, "answer": "none|highest|lowest|share",
 "filters": {"values": {column: [text]}, "exclude": {column: [text]}, "where": [{"column": numeric column, "op": "OPS", "value": number}],
  "groups": [{"per": column, "measure": measure, "op": "OPS", "value": number}], "blank": [{"column": column, "is": true}],
  "date": date column or null, "from": "YYYY-MM-DD" or null, "to": "YYYY-MM-DD" or null}}
A measure is an id from the list, or one of: "sum:Column", "avg:Column", "median:Column", "max:Column", "min:Column" for a numeric column;
"distinct:Column" to count different values; "per:X|Y" for measure X divided by measure Y; "minus:X|Y" for measure X minus measure Y.
- Build a rate or ratio from its two parts with "per": cost per click is spend per clicks, return on ad spend is revenue per spend, a conversion rate is conversions per clicks.
- For a month or a trend use "grain". "Month of Year" adds the same month of different years together, so use it only for seasonal questions.
- The question may use other words than the columns: customers may be "Client", staff "Employee Name", a team "Division". Use the column that clearly means the same.
- Rows are the things the table lists, so counting tickets, hires or bookings is usually the measure "rows".
- Someone or something current, active or open has an empty end, exit, cancellation or closing date, if there is such a column. Those that left or closed have it filled in.
- "top" is only for a question that names a number, such as "top 5". For the number each group makes up as a percentage, reply {"understood": false}.
- "kpi" is one number and has no dimension or grain. Use "bar" with a dimension to compare groups and "line" with a grain for a trend.
- "where" keeps single rows. To compare two columns in a row, give "other": numeric column instead of "value". "groups" keeps whole groups by their total.
- "Only groups with at least 50 orders" is about how many rows they have, so its measure is "rows".
- "values" and "exclude" use the wording of the question. The column's real values are not shown to you, so never add one the question doesn't mention.
- "blank" with "is": true keeps rows where the column is empty, false where it is filled in.
- "highest" or "lowest" names the winning group. "share" is the filtered part as a percentage of everything.
- "date" is only for a question about a date column other than the main one, such as the exit date for "leavers per month". Work out relative dates from the last date in the file.
- Leave out every filter the question doesn't ask for.
- Reply {"understood": false} if the table can't answer it, if any part of the question doesn't fit this JSON, or if it could mean two different things. Never guess.
""".replace("CHARTS", "|".join(CHARTS)).replace("OPS", "|".join(COMPARE))


def _schema(model: dict) -> dict:
    fields = all_fields(model)
    return {"measures": [{"id": m["id"], "name": m["name"]} for m in model["measures"] if m["kind"] not in TIME_KINDS],
            "group_columns": [f["name"] for f in groupable(model)],
            "id_columns": [f["name"] for f in fields if f["role"] == "id"],
            "numeric_columns": [f["name"] for f in fields if f["type"] in ("integer", "number")],
            "date_columns": [f["name"] for f in fields if f["role"] == "date"], "main_date": model["date"],
            "first_and_last_date": [model["span"]["min"], model["span"]["max"]] if model["span"] else None}


def _same_word(a: str, b: str) -> bool:
    """Forms of one word, such as dermatologist and dermatology. Never "product a" and "product b"."""
    n = len(os.path.commonprefix([a, b]))
    return a.isalpha() and b.isalpha() and n >= 6 and n >= 0.75 * max(len(a), len(b))


def _real_values(asked: dict, df: pd.DataFrame, model: dict, question: str) -> dict:
    """The file's own spelling of each value named. One that isn't there, or could belong to two columns, is refused."""
    names, said, out = {f["name"] for f in groupable(model)}, set(tokens(question)), {}
    known = {c: {str(v).strip().casefold(): str(v) for v in labels_of(df, model, c)} for c in names}
    for column, vals in (asked or {}).items():
        if column not in names or not isinstance(vals, list) or not vals:
            raise QueryError("Unknown column.")
        for v in vals:
            key = str(v).strip().casefold()
            near = [k for k in known[column] if _same_word(key, k)] if key not in known[column] else []
            if len(near) == 1:
                key = near[0]
            if key not in known[column]:
                raise QueryError("Unknown value.")
            elsewhere = [c for c in names if c != column and key in known[c]]
            if elsewhere and not said & set(tokens(words(column))):
                raise QueryError("The value is in two columns.")
            out.setdefault(column, []).append(known[column][key])
    return out


def _check(d: dict, question: str, df: pd.DataFrame, model: dict) -> tuple[dict, dict, dict]:
    """Turn the reply into a request, or raise QueryError. Nothing is quietly dropped: a lost limit would be a wrong answer."""
    asked = {k: v for k, v in (d.get("filters") or {}).items() if v not in (None, [], {}, "")}
    if set(asked) - set(FILTERS) or d.get("chart") not in CHARTS or d.get("answer", "none") not in ("none", "highest", "lowest", "share"):
        raise QueryError("Unknown request.")
    wanted = {k: d.get(k) for k in ("chart", "measures", "dimension", "series", "grain", "sort", "top")}
    if any(len(set(p)) == 1 < len(p) for p in (str(i).partition(":")[2].split("|") for i in wanted["measures"] or [])):
        raise QueryError("Something divided by itself.")        # a no-show rate read as rows per rows
    wanted["top"] = wanted["top"] or 50        # "each agent" means all of them
    if wanted["grain"] == "month" and wanted["dimension"] in {f["name"] for f in model.get("derived", []) if f["derived"] == "month"}:
        wanted["dimension"] = None      # the same thing said twice
    if wanted["grain"] and wanted["dimension"] and not wanted["series"]:
        wanted["dimension"], wanted["series"] = None, wanted["dimension"]
    if wanted["chart"] == "kpi" and (wanted["dimension"] or wanted["grain"]):
        wanted["chart"] = "line" if wanted["grain"] else "bar"
    if wanted["series"] and not CATALOG[wanted["chart"]]["series"]:
        wanted["chart"] = "stacked"
    empty = {c: next((v for v in ("Unknown", "(blank)") if v in labels_of(df, model, c)), None) for c in (f["name"] for f in groupable(model))}
    for b in [b for b in asked.get("blank", []) if b.get("column") in empty]:       # empty text cells are labelled when the file is cleaned
        asked["blank"].remove(b)
        asked.setdefault("values" if b.get("is") else "exclude", {}).setdefault(b["column"], []).append(empty[b["column"]])
    asked = {k: v for k, v in asked.items() if v != []}
    for part in ("values", "exclude"):
        if part in asked:
            asked[part] = _real_values(asked[part], df, model, question)
    if asked.get("date") == model["date"]:
        asked.pop("date", None)
    f = clean_filters(model, asked)
    q = validate(model, {**wanted, "date": f["date"]})
    lost = any(len(f[k]) != len(v) if isinstance(v, (list, dict)) else not f[k] for k, v in asked.items())
    if lost or len(q["measures"]) != len(wanted["measures"] or []) or any(wanted[k] and q[k] != wanted[k] for k in ("dimension", "series", "grain")):
        raise QueryError("Part of the request doesn't fit.")
    if (q["grain"] or f["from"] or f["to"]) and any(not b["is"] and b["column"] != (f["date"] or model["date"]) for b in f["blank"] if b["column"] in {x["name"] for x in model["fields"] if x["role"] == "date"}):
        raise QueryError("Leavers in 2024: the year they left or the year they joined?")
    answer, grouped = d.get("answer"), q["dimension"] or q["grain"]
    if answer in ("highest", "lowest") and not grouped and q["measures"][0].startswith("max:" if answer == "highest" else "min:"):
        answer = "none"         # the largest value itself, with no groups to compare
    if answer in ("highest", "lowest"):
        if not grouped or q["series"]:
            raise QueryError("Nothing to compare.")
        if (gap := empty.get(q["dimension"])) and gap not in f["values"].get(q["dimension"], []) and gap not in f["exclude"].get(q["dimension"], []):
            f["exclude"].setdefault(q["dimension"], []).append(gap)      # "not recorded" is never the winner
        q["sort"] = "asc" if answer == "lowest" else "desc"
        return q, f, {"kind": "winner", "lowest": answer == "lowest"}
    if answer == "share":
        parts = [k for k in ("values", "exclude", "where", "groups", "blank") if f[k]]
        # The whole must be plain: one condition on one thing, of a measure that adds up
        if grouped or not measure(model, q["measures"][0])["additive"] or parts not in (["values"], ["where"], ["groups"]) or len(f[parts[0]]) != 1:
            raise QueryError("That share isn't clear.")
        return q, f, {"kind": "portion", "part": next(iter(f["values"]), None)}
    return q, f, {}


def read_question(question: str, df: pd.DataFrame, model: dict, user_id: str = "") -> tuple[dict, dict, dict] | None:
    if not enabled():
        return None
    try:
        auth.limiter.check(f"ai:{user_id}", 60, 86_400)      # declined questions aren't counted in a plan, but each one costs a call
    except HTTPException:
        return None
    text = _call(f"{RULES}\nTable: {json.dumps(_schema(model))}\nQuestion: {json.dumps(question)}", True)
    try:
        d = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text)) if text else None
        return _check(d, question, df, model) if isinstance(d, dict) and d.get("understood") is True else None
    except (QueryError, AttributeError, KeyError, TypeError, ValueError):
        return None


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    if not enabled():
        raise SystemExit("No key found. Put it after GEMINI_API_KEY= in server/.env and save the file.")
    reply = _call('Reply with this JSON: {"ok": true}', True)
    if reply:
        print("Gemini is working.")
    else:
        raise SystemExit("Gemini did not answer. 400, 401 or 403 means the key is wrong or restricted, 404 the model name, 429 the usage limit.")
