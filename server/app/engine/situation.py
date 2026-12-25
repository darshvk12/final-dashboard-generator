"""What a row is, which of the dates a question means, and whether it is about things still going or finished."""
from __future__ import annotations

import re

import pandas as pd

from .model import groupable, labels_of, words
from .wording import stem, tokens

_ID_WORDS = {"id", "no", "number", "num", "ref", "reference", "code", "key", "name", "full", "uuid"}
_STAFF = {"employee", "staff", "people", "person", "folk", "headcount", "workforce", "worker", "colleague", "joiner", "hire", "starter", "leaver", "everybody", "everyone", "employees"}
_LONG = {"emp": "employee", "cust": "customer", "tkt": "ticket", "txn": "transaction", "inv": "invoice", "ord": "order"}
_START = r"join(?:ed|er|ers|ing)?|hir(?:e|ed|es|ing)|started|recruited|opened|raised|created|logged|submitted|received|incoming|landed|came in|come in|comes in|got in touch|(?:took|take|taken) on|sign(?:ed|ing)?[- ]?ups?|subscribed"
_END = r"left|leav(?:e|es|ing|er|ers)|lost|lose|departed|resigned|quit|exits?|exited|clos(?:e|es|ed)|resolv(?:e|es|ed)|solved|sorted|finished|completed?|churn(?:ed|ing)?|(?:cancel(?:s|l?ed|l?ing)?|cancell?ations?)(?! reason)"
_BORN = r"born|birthdays?"
_IS_START = r"sign|subscri|join|hire|start|open|rais|creat|log|submit|receiv|order|begin"
_IS_END = r"cancel|churn|exit|leav|left|resign|terminat|end|clos|resolv|complet|finish|solv"
_GOING = r"active|open|current|ongoing|employed|in progress|live"
_OVER = r"left|inactive|closed|resolved|former|terminated|resigned|leaver|completed"
_CURRENT = (r"(?:who |that |which )?(?:haven't|have not|hasn't|has not|didn't|never) (?:yet )?(?:cancell?ed|left|churned|quit)|(?:who |that )?(?:are |is |were )?still (?:with us|here|work(?:ing)? here|employed|open|active|unresolved|working|going)|(?:who )?(?:work|working|works) here(?: now)?|currently (?:employed|open|active)?|"
            r"current(?:ly)?|unresolved|not (?:yet )?(?:resolved|closed)|as of now")
_EVERYONE = (r"\(?(?:please )?(?:count|include|including|with) (?:the )?leavers(?: as well| too)?\)?|leavers (?:included|as well|too)|,? ?(?:all |across all )?(?:staff |people )?past and present,?|"
             r",? ?every(?:one|body) (?:in|on) the (?:file|list|data)|people on the list|both days included|weeks start on mondays?\.?")


def row_nouns(df: pd.DataFrame, model: dict) -> set[str]:
    """What one row is called, from the column that numbers the rows: "Ticket Ref" makes each row a ticket."""
    out = set()
    for f in model["fields"]:
        if f["role"] in ("id", "text", "dimension") and f["distinct"] >= 0.98 * len(df) and re.search(r"\b(id|no|number|num|ref|reference|code|key|name)\b", words(f["name"]), re.I):
            out |= {_LONG.get(t, t) for t in tokens(f["name"]) if t not in _ID_WORDS and len(t) > 2}
    if out & _STAFF:
        out |= {stem(t) for t in _STAFF}
    others = {t for f in model["fields"] for t in tokens(f["name"])}
    if out & {"reservation", "booking"}:
        out |= {"reservation", "booking", "stay"} - (others - out)
    if out & {"account", "subscription", "company", "member", "subscriber", "customer"}:
        out |= {"account", "customer", "client", "subscriber"} - (others - out)
    if "ticket" in out:
        out |= {"case", "ticket"}
    return out


def _dates(model: dict) -> tuple[str | None, str | None, str | None]:
    dates = [f["name"] for f in model["fields"] if f["role"] == "date"]
    birth = next((c for c in dates if re.search(r"birth|dob|born", words(c), re.I)), None)
    end = next((c for c in dates if c != model["date"] and c != birth and re.search(rf"\b(?:{_IS_END})", words(c), re.I)), None)
    start = model["date"] if model["date"] not in (birth, end) else None
    return start, end, birth


def dated(model: dict, column: str | None, df: pd.DataFrame) -> dict:
    """The same model with another date column on the time axis."""
    if not column or column == model["date"] or column not in df:
        return model
    d = df[column].dropna()
    if d.empty:
        return {**model, "date": column}
    return {**model, "date": column, "span": {**(model["span"] or {}), "min": d.min().date().isoformat(), "max": d.max().date().isoformat()}}


def read(text: str, df: pd.DataFrame, model: dict, nouns: set[str]) -> tuple[str, dict]:
    """Take words such as "still open", "leavers" and "born" out of the question and say what they mean here."""
    out: dict = {"values": {}, "blank": [], "date": None, "base": None, "part": None, "rate": False}
    start, end, birth = _dates(model)
    one = "employees" if "employee" in nouns else f"{sorted(nouns)[0]}s" if nouns else "rows"
    if m := re.search(r"\b([a-z]+(?:[- ][a-z]+)?)[- ]rates?\b", text, re.I):       # "no-show rate by specialty", "churn rate"
        what = next((w for w in (m[1], m[1].split()[-1]) if re.search(rf"^(?:{_END}|turnover|attrition)$", w, re.I) and (end)
                     or stem(w.replace("-", " ").split()[-1]) in {t for f in groupable(model) if f["distinct"] <= 12 for v in labels_of(df, model, f["name"]) for t in tokens(v)}), None)
        if what is None and re.fullmatch(r"cancell?ation", m[1].split()[-1], re.I):
            what = m[1].split()[-1]
        if what:
            out["rate"] = True
            said = "cancelled" if re.match("cancel", what, re.I) else "left" if re.match("turnover|attrition|churn", what, re.I) else what
            text = f"{text[:m.end() - len(m[0].split(m[1])[-1]) - len(what)]} percentage {one} {said} {text[m.end():]}"
    if not end:
        text = re.sub(r"\bcancell?ations?\b(?! reason)", "cancelled " + one, text, flags=re.I)
    text = re.sub(r"\bended up\b", "were", text, flags=re.I)
    text = re.sub(_EVERYONE, " ", text, flags=re.I)
    # "cancelled ones included" widens the question; it isn't a filter
    text = re.sub(r",?\s*\b[\w-]+(?: ones)? included\b|,?\s*\bincluding (?:the )?(?:[\w-]+ ones|cancell?ed|refunded|returned|no-shows?|closed|inactive)\b", " ", text, flags=re.I)
    text = re.sub(r"\bleav(?:e|ing) ((?:the )?\w+(?: \w+)?) out(?: of (?:it|this|that))?\b", r"excluding \1", text, flags=re.I)
    text = re.sub(r"\bgoing by\b", " ", re.sub(r"\beach one\b", "each", text, flags=re.I), flags=re.I)
    text = re.sub(r"\b(?:yearly|annual) (?=(?:base |basic )?(?:salary|salaries|pay|wages?|bonus(?:es)?|income)\b)", "", text, flags=re.I)
    # A date column named outright: "based on check-in date", "with a check-in date in Q3"
    for f in model["fields"] if "advance" not in text and not re.search(r"\b(?:ahead of|between|from (?!(?:19|20)\d\d).* to|how (?:long|many days))\b", text, re.I) else []:
        core = re.sub(r"\s*\bdate\b", "", words(f["name"]), flags=re.I).strip()
        if f["role"] != "date" or not core:
            continue
        name = r"[- ]?".join(re.escape(w) for w in re.findall(r"[^\W_]+", core))
        if m := re.search(rf",?\s*\b(?:(?:based on|going by|using|by|on|with an?|with|for)\s+)?(?:the\s+)?{name}[- ]dates?\b", text, re.I):
            if f["name"] != model["date"]:
                out["date"] = f["name"]
            text = text[:m.start()] + " " + text[m.end():]
            break
    status = None
    for f in groupable(model):
        if f["distinct"] <= 12 and not f.get("list") and re.search(r"\b(status|state|stage|active)\b", words(f["name"]), re.I):
            vals = labels_of(df, model, f["name"])
            going, over = [v for v in vals if re.fullmatch(_GOING, v, re.I)], [v for v in vals if re.fullmatch(_OVER, v, re.I)]
            if going and over or going:
                status = (f["name"], going, over)
                break
    noun = "|".join(sorted(map(re.escape, nouns), key=len, reverse=True)) or "row"
    if not (status or end):
        text = re.sub(rf"\bnew (?=(?:{noun})s?\b)", "", text, flags=re.I) if start else text
    else:
        now = re.search(rf"\b(?:{_CURRENT})(?!\w)", text, re.I) or re.search(rf"\b(?:active|open|existing|live)(?= (?:\w+ ){{0,2}}(?:{noun}|revenue|mrr|monthly)s?\b)", text, re.I)
        if now:
            if status:
                out["values"][status[0]] = status[1]
            else:
                out["blank"].append({"column": end, "is": True})
            text = text[:now.start()] + " " + text[now.end():]
            text = re.sub(rf"\b(?:{_CURRENT})(?!\w)|\b(?:active|open|existing|live)(?= (?:{noun})s?\b)", " ", text, flags=re.I)
            text = re.sub(r"\b(?:here )?(?:right )?now\b|\bonly\b", " ", text, flags=re.I)
        text = re.sub(rf"\bnew (?=(?:{noun})s?\b)", "", text, flags=re.I)
    if end and start:
        text = re.sub(r"\b(?:average |avg |mean )?(?:tenure|length of service|resolution times?|time to resolution|turnaround(?: times?)?)\b", lambda m: ("average " if re.match("a|mean", m[0], re.I) else "") + "time to complete", text, flags=re.I)
    text = re.sub(r"\bwho (?:was |has )?(?:joined|started|hired)(?: us)? (most recently|last|first)\b", lambda m: f"who is the {'longest-serving' if m[1].lower() == 'first' else 'newest'} employee", text, flags=re.I) if nouns & _STAFF else text
    timed = re.search(r"\b(?:19|20)\d\d|\b(?:per|by|each|every|which|what|last|this|busiest|best|worst|top) (?:\w+ )?(?:day|week|month|quarter|year)|\b(?:monthly|weekly|daily|yearly|quarterly|trend|over time)\b", text, re.I)
    lasting = re.search(r"\b(?:how long|hours?|days?|minutes?|time|fastest|quickest|slowest)\b", text, re.I) and re.search(r"\b(?:take|takes|took|stay|stayed|long|fastest|quickest|slowest|within|to (?:resolve|close|finish|complete))\b", text, re.I)
    if m := re.search(rf"\b(longest[- ](?:serving|standing)|oldest|youngest|newest|most recent|latest)(?=\s+(?:{noun})s?\b)", text, re.I):
        how = m[1].lower()
        column = start if "longest" in how or how in ("newest", "most recent", "latest") else birth or (start if not nouns & _STAFF else None)
        if column:
            out["edge"] = (column, "max" if how in ("youngest", "newest", "most recent", "latest") else "min")
            text = text[:m.start()] + " " + text[m.end():]
    if birth and (m := re.search(rf"\b(?:{_BORN})\b", text, re.I)):
        out["date"] = birth
        text = text[:m.start()] + " " + text[m.end():]
    ends = re.search(rf"\b(?:has |have |had |since |we've |we have )*(?:{_END})\b", text, re.I) if end or status else None
    begins = None if out["date"] else re.search(rf"\b(?:being |were |was |we |we've )?(?:{_START})\b", text, re.I) if start else None
    if ends and not lasting and not out["date"] and not out["blank"] and not out["values"]:
        if timed and end and not begins:
            out["date"] = end
        elif status and status[2]:
            out["values"][status[0]] = status[2]
            out["part"] = status[0]
        elif end:
            out["blank"].append({"column": end, "is": False})
            out["part"] = end
        text = text[:ends.start()] + (f" {one} " if re.search(r"leaver|cancell?ations?$", ends[0], re.I) else " ") + text[ends.end():]
    elif ends and lasting and re.search(r"\b(?:out of|of) (?:the |all )?\w+ (?:that |we've |we have |which )*(?:were |are |been )?(?:resolved|closed|completed)", text, re.I) and end:
        out["blank"].append({"column": end, "is": False})
    ends_of_trip = any(re.search(r"\b(?:pick ?up|drop ?off|origin|destination)", words(f["name"]), re.I) for f in model["fields"])
    if start and not lasting and begins and not ends_of_trip:       # "started in Queens" is a place there
        text = re.sub(rf"\b(?:being |were |was |we |we've )?(?:{_START})\b", lambda m: f" {one} " if re.search(r"joiner|hires$|^sign-?ups?$", m[0], re.I) else " ", text, flags=re.I)
        text = re.sub(r"\bbased on when (?:the )?\w+ (?:was|were)\b", " ", text, flags=re.I)
    text = re.sub(r"\bahead of (?:the |their )?(?:check[- ]?in|arrival|visit|appointment|trip)\b|\bbeforehand\b", "in advance", text, flags=re.I)
    if re.search(r"\bin advance\b", text, re.I) and re.search(r"\bdays?\b|how (?:far|long)", text, re.I):
        from .model import field
        ahead = [f for f in model.get("derived", []) if f["role"] == "measure" and re.search(r"book|reserv|order|schedul", words(f["source"]), re.I)]
        if len({f["source"] for f in ahead}) == 1:       # to the first thing booked for: check-in, not check-out
            out["span"], out["order"], out["unit"] = field(model, ahead[0]["name"]), None, "day"
            text = re.sub(r"\b(?:how many days|how far|how long|days|in advance|booked?|do people|do guests|scheduled|reserved|made)\b", " ", text, flags=re.I)
    # How long something took
    if lasting:
        from .model import field
        spans = [f for f in model.get("derived", []) if f["role"] == "measure" and f["source"] == start and f["source2"] == end]
        if len(spans) == 1 and (ends or begins):
            out["span"] = field(model, spans[0]["name"])
            text = re.sub(rf"\b(?:{_END}|{_START}|stay|stayed|take|takes|took|us|before they|of being|to|did)\b", " ", text, flags=re.I)
            out["order"] = "asc" if re.search(r"\b(?:fastest|quickest)\b", text, re.I) else "desc" if re.search(r"\bslowest\b", text, re.I) else None
            unit = re.search(r"\b(?:how many|in|number of|average|avg|mean|median) (hour|day|minute|week)s?\b", text, re.I)
            out["unit"] = unit and unit[1].lower()
            text = re.sub(r"\b(?:how many|in|number of|(?<=average )|(?<=median )) ?(?:hour|day|minute|week)s?\b|\bhow long\b|\b(?:fastest|quickest|slowest)\b", " ", text, flags=re.I)
            text = re.sub(r"\bwithin\b", lambda _: f"with {words(spans[0]['name'])} at most", text, flags=re.I)
    return re.sub(r"\s+", " ", text), out
