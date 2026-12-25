"""Rewrites a question in the data's own words, and takes out its limits, before it is read."""
from __future__ import annotations

import re
from functools import lru_cache

import pandas as pd

from .model import groupable, labels_of, measure, numeric_columns, all_fields, field, words


class NotUnderstood(ValueError):
    pass


_IES = {"movies", "cookies", "calories", "selfies", "zombies", "ties", "pies", "lies", "brownies", "hoodies", "rookies"}


def stem(w: str) -> str:
    w = w.lower()
    if re.fullmatch(r"(bonus|status|campus|census|virus|focus|basis|gas|lens)(es)?", w):
        return re.sub(r"es$", "", w) if len(w) > 6 else w
    if w in _IES:
        return w.removesuffix("s")
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and re.search(r"(ss|x|ch|sh)es$", w):
        return w[:-2]
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


@lru_cache(maxsize=100_000)
def _split(text: str) -> tuple[str, ...]:
    # The currency in "Base Salary (USD)" says how it is written, not what it is.
    return tuple(stem(t) for t in re.findall(r"[^\W_]+", re.sub(r"\s*\((?:usd|eur|gbp|inr|aud|cad|aed|[$\u20ac\u00a3\u20b9])\)", "", words(text), flags=re.I)))


def tokens(text: str) -> list[str]:
    return list(_split(text))


NOT = {"exclude", "excluding", "skip", "skipping", "omit", "except", "without", "not", "isn", "aren", "ignoring", "ignore", "omitting", "minus"}
_NOT_RX = r"(?:exclud(?:e|ing)|skip(?:ping)?|omit(?:ting)?|except(?: for)?|ignor(?:e|ing)|not|without)"
# Words for the same thing, and what a column about it is called.
_SAME = [({"vote", "voter", "review"}, r"rating ?count|votes?|reviews?"), ({"runtime", "length", "duration"}, r"duration|run ?time|length"), ({"client", "buyer", "shopper", "customer"}, r"customer|client|buyer"),
         ({"staff", "employee", "worker"}, r"employee|staff|worker"), ({"rep", "salesperson", "salesman", "agent", "seller"}, r"sales ?(person|rep|man)|agent|seller"), ({"film", "movie"}, r"movie|film"),
         ({"gratuity", "tip"}, r"tip"), ({"cab", "taxi"}, r"taxi|cab"), ({"store", "shop", "branch", "outlet"}, r"store|shop|branch|outlet"), ({"vendor", "supplier"}, r"vendor|supplier"), ({"town", "city"}, r"city|town"),
         ({"nation", "country"}, r"country|nation"), ({"province", "state"}, r"state|province"), ({"brand", "manufacturer"}, r"brand|manufacturer"), ({"expense", "cost", "spending"}, r"cost|expenses?|cogs|spend"),
         ({"wage", "salary"}, r"salary|wage"), ({"sex", "gender"}, r"gender|sex"), ({"mileage", "distance"}, r"distance|miles|mileage"), ({"qty", "quantity", "unit", "piece"}, r"quantity|qty|units( sold)?"),
         ({"star", "score", "rating"}, r"rating( value)?|score|stars"), ({"writer", "author"}, r"writer|author|creator"), ({"filmmaker", "director"}, r"director"), ({"plane", "airline", "carrier"}, r"airline|carrier"),
         ({"traveller", "traveler", "rider", "passenger"}, r"passengers?"), ({"division", "department"}, r"department|division"), ({"product", "item"}, r"product( name)?|item"), ({"platform", "device"}, r"platform|device"),
         ({"location", "office", "site", "workplace"}, r"location|office|site|city"), ({"team", "department", "division", "unit"}, r"department|division|team"), ({"job", "role", "position", "title"}, r"role|job title|job|position|title"),
         ({"priority", "urgency", "severity"}, r"priority|urgency|severity"), ({"tag", "tagged", "label"}, r"tags?|labels?"), ({"satisfaction", "csat", "rating"}, r"csat( score)?|satisfaction( score| rating)?|rating"),
         ({"agent", "handler", "advisor", "adviser", "assignee"}, r"agent|handled by|assigned to|handler|owner"), ({"method", "channel"}, r"channel|method"), ({"skill"}, r"skills?( set)?"),
         ({"pay", "paid", "salary", "wage", "earner"}, r"(base |annual )?salary|wage|pay"), ({"performance"}, r"(review|performance) (score|rating)"),
         ({"headcount", "employee"}, r"employee"), ({"date", "day"}, r"date")]
_PHRASES = [(r"\b(?:the )?days? of (?:the )?week\b|\bweekday\b(?!s)", "Weekday"), (r"\bhourly\b", "by Hour"), (r"\b(?:the )?hours? of (?:the )?day\b|\btimes? of (?:the )?day\b", "Hour"),
            (r"\b(?:the )?(?:calendar )?months? of (?:the )?year\b", "Month of Year"), (r"\bleav(?:e|ing) out\b|\bnot (?:counting|including)\b|\bother than\b|\bapart from\b|\baside from\b|\bbut not\b", "excluding"),
            (r"\b(?:greater|more|higher) than or equal to\b", "at least"), (r"\b(?:less|lower|fewer) than or equal to\b", "at most"), (r">=", " at least "), (r"<=", " at most "), (r">", " more than "), (r"<", " less than "),
            (r"\b(?:in excess of|upwards? of|north of)\b", "more than"), (r"\bnegative profits?\b", "at a loss"), (r"\bpct\b", "percent")]
_SMALL_NUMBERS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}


def _root(t: str) -> str:
    return re.sub(r"(ation|ition|ment|ing|ion|ed|er|or|e)$", "", t)


def rephrase(text: str, df: pd.DataFrame, model: dict, called: str, everyday: set[str]) -> str:
    """"films longer than" for a file with movies and durations becomes "movies longer than"."""
    for rx, new in _PHRASES:
        text = re.sub(rx, new, text, flags=re.I)
    if model["roles"]["margin"]:        # "how much profit do we keep out of every dollar of sales"
        text = re.sub(r"\bprofit\b(.*?)\b(?:out of|per|on|for|from) (?:every |each |a )?(?:dollar|pound|euro|rupee)s?(?: (?:of|in) (?:sales|revenue))?", r"profit margin\1", text, flags=re.I)
    if re.search(r"\b(?:most|least|longest|shortest|highest|lowest|best|worst|biggest|smallest|largest|fewest|top)\b", text, re.I):
        text = re.sub(r"\b(" + "|".join(w for w in _SMALL_NUMBERS if w not in ("zero", "one")) + r")\b", lambda m: _SMALL_NUMBERS[m[1].lower()], text, flags=re.I)
    if any(re.search(r"\bspend\b", words(c), re.I) for c in numeric_columns(model)):
        text = re.sub(r"\b(?:spent|spending)\b", "spend", text, flags=re.I)
        text = re.sub(r"\bad(?:vertising)? spend\b", "spend", re.sub(r"\bspend on (?:ads|advertising)\b", "spend", text, flags=re.I), flags=re.I)
    text = re.sub(r"\b(?:are |is )?missing (?:an? |the |their )?(?=\w+\W*$)(\w+)", r"have no \1 recorded", text, flags=re.I)
    text = re.sub(r"\bones\b|\bcomes? through\b", " ", text, flags=re.I)
    text = re.sub(r"\b(?:the )?main (?=\w)", "the most common ", text, flags=re.I)
    names = [f["name"] for f in all_fields(model)]
    for c in names:        # "logins in the last 30 days" is the column Logins Last 30 Days
        parts = [re.escape(w) for w in re.findall(r"[^\W_]+", words(c))]
        if len(parts) > 2:
            text = re.sub(r"\b" + r"(?:\s+(?:in|of|the|for|per|from)){0,2}[\s(]+".join(parts) + r"\b", lambda _: words(c), text, flags=re.I)
    if not any("revenue" in tokens(c) for c in names) and (priced := [c for c in numeric_columns(model) if re.match(r"monthly (?:price|fee|amount|charge)", words(c), re.I)]):
        text = re.sub(r"\b(?:monthly (?:recurring )?revenue|mrr)\b", lambda _: "total " + re.sub(r"\s*\(.*", "", words(priced[0])), text, flags=re.I)
    if any(f["distinct"] <= 12 and "annual" in {t for v in labels_of(df, model, f["name"]) for t in tokens(v)} for f in groupable(model)):
        text = re.sub(r"\bannually\b", "annual", text, flags=re.I)
    title = {" ".join(tokens(c)) for c in names}
    text = re.sub(r"\btypes? of (\w+)\b", lambda m: m[1] + " type" if stem(m[1]) + " type" in title else m[0], text, flags=re.I)
    if not any("job" in t for t in title):
        text = re.sub(r"\bjob (title|role)s?\b", "role", text, flags=re.I)
    if any("salary" in t.split() for t in title):
        text = re.sub(r"\b(?:base )?pay\b(?=[^a-z]|$)(?! (?:for|the|a|method|type)\b)", "salary", re.sub(r"\b(best|highest|lowest|worst|top)[- ]paid\b", r"\1 salary", text, flags=re.I), flags=re.I)
    if any("refund" in t.split() for t in title):
        text = re.sub(r"\b(?:most |much )?(money) back(?: from us)?\b", lambda m: ("most " if m[0].lower().startswith("most") else "much " if m[0].lower().startswith("much") else "") + "refund", text, flags=re.I)
        text = re.sub(r"\b(?:give|gave|given|giving|pay|paid) back(?: in refunds)?\b", "refund", text, flags=re.I)
        text = re.sub(r"\brefunded\b", "refund", text, flags=re.I)
    text = re.sub(r"\b(?:customer|client|user) (rating|satisfaction|score|feedback)", r"\1", text, flags=re.I)
    for c in names:         # "the number of ratings" is the Rating Count column, not a count of rows
        t = words(c).split()
        if len(t) > 1 and t[-1].lower() in ("count", "number", "total") and c in numeric_columns(model):
            text = re.sub(rf"\b(?:number|count|amount) of {re.escape(' '.join(t[:-1]))}s?\b", words(c), text, flags=re.I)
    columns = {t for c in names for t in tokens(c)}
    if not columns & {"customer", "client", "person"}:      # who paid doesn't matter when the file doesn't say
        text = re.sub(r"\b(?:customers|clients|people|riders|buyers|guests|users)(?= (?:pay|paid|spend|spent)\b)", "they", text, flags=re.I)
    file_words = {t for t in tokens(called) if len(t) > 3}
    in_values = {t for f in groupable(model) if f["distinct"] <= 5000 and not f.get("label") for v in labels_of(df, model, f["name"]) for t in tokens(v)}

    timed = any(f["role"] == "measure" for f in model.get("derived", []))

    def better(m: re.Match) -> str:
        w, t = m[0], stem(m[0])
        if t in columns or t in file_words or t in everyday or len(t) < 3 or timed and t in ("day", "hour", "minute"):
            return w
        for group, rx in _SAME:
            alike = t in group or t.endswith(("ed", "ing")) and _root(t) in {_root(g) for g in group}
            if alike and (t not in in_values or group & file_words):
                hit = next((words(c) for c in names if re.fullmatch(rx, words(c), re.I)), None) or next((words(c) for c in names if re.search(rf"\b({rx})\b", words(c), re.I)), None)
                hit = hit or next((f for f in file_words if f in group), None)
                if hit:
                    return hit
        if t in in_values:
            return w
        family = [c for c in columns if len(_root(t)) >= 3 and _root(c) == _root(t)]
        if len(set(family)) == 1:
            return family[0]
        # Swapped or doubled letters. Anything further off could be a different word: "county" isn't "country".
        slip = [c for c in columns if len(c) >= 5 and (sorted(c) == sorted(t) or re.sub(r"(.)\1", r"\1", c) == re.sub(r"(.)\1", r"\1", t))]
        return slip[0] if len(slip) == 1 else w

    return re.sub(r"[^\W\d_]+", better, text)


_NUM = r"([$\u20ac\u00a3\u20b9]?)\s*(-?\d[\d,]*(?:\.\d+)?)\s*(%|percent\b|k\b|thousand\b|million\b|m\b(?!i)|bn\b|billion\b)?"
_MORE = r"(more|greater|bigger|higher|longer|larger|older|heavier|further|farther|pricier)"
_LESS = r"(less|fewer|smaller|lower|shorter|younger|lighter|cheaper|nearer)"
_YEARISH = r"(?:19|20)\d{2}"
_LIMITS = [(rf"\bbetween\s+{_NUM}\s*(?:and|to|-)\s*{_NUM}", "between"), (rf"\b(?:no|not) {_LESS} than\s+{_NUM}|\b()(?:at least|minimum of|a minimum of)\s+{_NUM}", ">="), (rf"\b(?:no|not) {_MORE} than\s+{_NUM}|\b()(?:at most|maximum of|up to)\s+{_NUM}", "<="),
           (rf"\b{_MORE} than\s+{_NUM}|\b()(?:over|above|exceed(?:s|ing|ed)?)\s+{_NUM}", ">"), (rf"\b{_LESS} than\s+{_NUM}|\b()(?:under|below)\s+{_NUM}", "<"),
           (rf"\b()()()(){_NUM}\s*(?:\+|or (?:more|above|higher|over|longer|greater)\b|and (?:above|over|up)\b)", ">="), (rf"\b()()()(){_NUM}\s*(?:or (?:less|fewer|below|lower|under|shorter)\b|and (?:under|below)\b)", "<="),
           (rf"\b()(?:exactly|equal to|equals)\s+{_NUM}", "="), (rf"\b()()()()(?:with|for|had|has|have|having|carrying|carried)\s+{_NUM}(?=\s+[a-z])", "with")]
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9}
_FLIP = {">": "<=", ">=": "<", "<": ">=", "<=": ">", "=": "<>", "<>": "="}
_LINK = {"of", "i", "wa", "is", "are", "were", "with", "a", "an", "the", "that", "which", "ha", "have", "had", "has", "having", "being", "who", "whose", "where", "when", "in", "total", "value", "worth", "valued", "spent", "spend", "paid", "made", "generated", "bought",
         "ordered", "costing", "cost", "lasting", "lasted", "ran", "run", "running", "it", "they", "for", "at", "their", "placed", "sold", "there", "go", "went", "got", "get", "sale", "sales", "come", "came"}
_MONEY = {"worth", "valued", "spent", "spend", "paid", "costing", "generated", "made", "earned", "brought"}
_VAGUE = {"value", "score", "amount", "number", "total", "avg", "average", "count", "num", "per", "in", "of", "the"}
_TIME_UNITS = {"second": 1 / 60, "sec": 1 / 60, "minute": 1, "min": 1, "hour": 60, "hr": 60, "h": 60, "day": 1440, "week": 10080}
_IS_LENGTH_UNIT = {"mile", "mi", "km", "kilometer", "kilometre", "meter", "metre"}


def _numbers(df: pd.DataFrame, c: str) -> pd.Series:
    return df[c] if pd.api.types.is_numeric_dtype(df[c]) else pd.to_numeric(df[c].astype(str), errors="coerce")


_PLAINER = {"time", "min", "minute", "used", "gb", "mb", "base", "annual", "issued", "gross", "net"}
_COUNTED = {"raised", "raise", "opened", "logged", "sent", "submitted", "each", "one"}


def limits(text: str, df: pd.DataFrame, model: dict, strict: bool, row_nouns: set[str]) -> tuple[str, dict]:
    """Take limits such as "4 or more passengers" or "orders over $1000" out of the question."""
    out: dict = {"where": [], "groups": [], "values": {}, "exclude": {}, "blank": []}
    numeric = numeric_columns(model)
    text = re.sub(r"\b(" + "|".join(_SMALL_NUMBERS) + r")(?= or (?:more|less|fewer|above|below)\b)", lambda m: _SMALL_NUMBERS[m[1].lower()], text, flags=re.I)
    text = re.sub(r"\b(than|least|most|under|below|above|over|exactly|with) (" + "|".join(_SMALL_NUMBERS) + r")\b", lambda m: f"{m[1]} {_SMALL_NUMBERS[m[2].lower()]}", text, flags=re.I)
    money = next((m for m in model["measures"] if m["id"] == model["roles"]["revenue"]), None)
    counted = [m for m in model["measures"] if m["kind"] == "distinct"]
    has_time = [f["name"] for f in all_fields(model) if f.get("derived") != "hour" and (f.get("unit") in ("sec", "min", "hr", "day", "week") or re.search(r"\b(duration|run ?time|minutes|mins?|hours|wait(?:ing)?)\b", words(f["name"]), re.I))]
    has_time.sort(key=lambda c: bool(field(model, c).get("derived")))
    has_time = [c for c in has_time if c in numeric]

    def spots(part: str) -> list[tuple[int, int, str]]:
        return [(m.start(), m.end(), stem(m[0])) for m in re.finditer(r"[^\W_]+", part)]

    def entity(before: str):
        """What the limit is about: "orders over", "customers who spent more than"."""
        toks = spots(before)
        best = None
        for f in [*(field(model, m["column"]) for m in counted), *groupable(model)]:
            full = [t for t in tokens(f["name"])]
            name = [t for t in full if t not in ("id", "name", "number", "no", "code", "key")] or full
            for i in range(len(toks) - len(name) + 1):
                if [t[2] for t in toks[i:i + len(name)]] == name and {t[2] for t in toks[i + len(name):]} <= _LINK | _COUNTED | {t for c in numeric for t in tokens(c)}:
                    if not best or (toks[i][0], f["role"] == "id") > best[:2]:
                        best = (toks[i][0], f["role"] == "id", f["name"])
        return best and best[2]

    def about(before: str, after: str, word: str, symbol: str):
        """(column or measure id, where its name starts in `before`, how much of `after` it uses, what to multiply by)"""
        nxt, prev = spots(after)[:4], spots(before)[-7:]
        if nxt and nxt[0][2] in row_nouns and entity(before):
            return "rows", len(before), nxt[0][1], 1
        exact, part = [], []
        for c in numeric:
            name = tokens(c)
            core = [t for t in name if t not in _VAGUE]
            plain = [t for t in core if t not in _PLAINER]
            if plain and plain != core and sum(set(plain) <= set(tokens(o)) for o in numeric) == 1:
                core = plain        # "salary" for Base Salary, when there is only one
            for want, found, base in ((name, exact, 0), (core, part, -("count" in name) * 0.5)):
                if not want:
                    continue
                if [t[2] for t in nxt[:len(want)]] == want and field(model, c).get("derived") != "hour":     # "within 24 hours" isn't the hour of the day
                    found.append((100 + len(want) + base, c, len(before), nxt[len(want) - 1][1]))
                for i in range(len(prev) - len(want) + 1):
                    if [t[2] for t in prev[i:i + len(want)]] == want and {t[2] for t in prev[i + len(want):]} <= _LINK:
                        found.append((len(want) + base, c, prev[i][0], 0))
        # Counting: "states with more than 100 orders"
        if nxt:
            m = next((m for m in counted if tokens(m["name"])[:-1] == [t[2] for t in nxt[:len(tokens(m["name"])) - 1]]), None)
            if m:
                return m["id"], len(before), nxt[len(tokens(m["name"])) - 2][1], 1
        for pool in (exact, part):
            if pool:
                _, c, start, used = max(pool, key=lambda x: x[0])
                unit = nxt[0][2] if nxt and not used else ""
                if unit in _TIME_UNITS and c in has_time:
                    return c, start, nxt[0][1], _TIME_UNITS[unit] / _TIME_UNITS.get(field(model, c).get("unit") or "min", 1)
                return c, start, used, 1
        fits = [c for c in has_time if field(model, c).get("unit") != "day" or nxt and _TIME_UNITS.get(nxt[0][2], 0) >= 1440]      # minutes are never about a column of days
        if nxt and nxt[0][2] in _TIME_UNITS and fits:
            c = fits[0]
            return c, len(before), nxt[0][1], _TIME_UNITS[nxt[0][2]] / _TIME_UNITS.get(field(model, c).get("unit") or "min", 1)
        named = lambda rx: next((c for c in numeric if re.search(rx, words(c), re.I)), None)  # noqa: E731
        c = named(r"\b(distance|miles|km)\b") if nxt and nxt[0][2] in _IS_LENGTH_UNIT else None
        if c:
            return c, len(before), nxt[0][1], 1
        c = {"longer": (has_time or [named(r"\b(distance|length)\b")])[0], "shorter": (has_time or [named(r"\b(distance|length)\b")])[0], "older": named(r"\bage\b"), "younger": named(r"\bage\b"), "heavier": named(r"\bweight\b"),
             "lighter": named(r"\bweight\b"), "cheaper": named(r"\bprice\b"), "pricier": named(r"\bprice\b"), "further": named(r"\bdistance\b"), "farther": named(r"\bdistance\b")}.get(word)
        if c:
            return c, len(before), 0, 1
        if word in ("", "older", "younger") and named(r"\bage\b") and prev and prev[-1][2] in row_nouns | {"patient", "person", "customer", "employee", "passenger", "member", "student", "guest", "people"} and not symbol:
            return named(r"\bage\b"), len(before), 0, 1        # "patients over 65"
        priced = [m for m in model["measures"] if m["kind"] in ("sum", "avg") and m["format"]["style"] == "currency"]
        if symbol and not money and len(priced) == 1:
            return priced[0]["column"], len(before), re.match(r"\s*(?:(?:a|per|each) (?:month|year))?", after, re.I).end(), 1
        if money and (symbol or {t[2] for t in prev[-3:]} & _MONEY or (entity(before) and prev and prev[-1][2] in tokens(entity(before)))):
            return money.get("column") or money["id"], len(before), 0, 1
        return None

    def keep(target: str, op: str, value: float, before: str) -> bool:
        who = entity(before)
        is_column = target in numeric
        if who and df[who].nunique() < 0.99 * len(df):
            summed = next((m["id"] for m in model["measures"] if m["kind"] == "sum" and m["column"] == target), None) if is_column else target
            if summed:
                if field(model, who).get("list"):
                    raise NotUnderstood(f"{who} holds several values in one cell, so I can't check a limit for each of them yet.")
                out["groups"].append({"per": who, "measure": summed, "op": op, "value": value})
                return True
        if not is_column:
            if strict:
                raise NotUnderstood("I couldn't tell what that limit is about. Name it next to the number, for example \"customers with sales over 1000\".")
            return False
        out["where"].append({"column": target, "op": op, "value": value})
        return True

    def negated(before: str) -> tuple[bool, str]:
        m = re.search(rf"\b{_NOT_RX}\b((?:\s+(?:any|all|the|those|a|with|where|that|had|have|" + "|".join(sorted(row_nouns)) + r")s?)*)\s*$", before, re.I)
        return (True, before[:m.start()] + m[1]) if m else (False, before)

    for rx, op in _LIMITS:
        at = 0
        while m := re.compile(rx, re.I).search(text, at):
            g = [x for x in m.groups()]
            nums = [(g[i - 1] or "", g[i], g[i + 1]) for i in range(1, len(g) - 1) if g[i] and re.fullmatch(r"-?\d[\d,]*(?:\.\d+)?", g[i])]
            word = next((x.lower() for x in g if x and re.fullmatch(f"{_MORE}|{_LESS}", x, re.I)), "")
            before, after = text[:m.start()], text[m.end():]
            symbol = any(n[0] for n in nums)
            is_year = all(re.fullmatch(_YEARISH, n[1]) and not n[2] and not n[0] for n in nums)
            hit = about(before, after, word, "$" if symbol else "")
            if op == "with" and not (hit and hit[1] == len(before) and hit[2]):
                at = m.end()
                continue
            if (is_year or op == "between" and re.match(r"\s*(?:st|nd|rd|th)?\s*(?:of\s+)?[a-z]{3}", after) and not hit) and not (hit and hit[2]):
                at = m.end()
                continue
            if not hit:
                if strict:
                    raise NotUnderstood(f"I couldn't tell which column '{m[0].strip()}' is about. Name it next to the number, for example \"{words(numeric[0]) if numeric else 'price'} {m[0].strip()}\".")
                return text, out
            target, start, used, scale = hit
            values = []
            for _, n, size in nums:
                v = float(n.replace(",", "")) * _SCALE.get((size or "").lower(), 1) * scale
                if (size or "").lower() in ("%", "percent") and target in numeric and _numbers(df, target).abs().max() <= 1.5:
                    v /= 100
                values.append(v)
            flip, head = negated(text[:start])
            ops = [(">=", min(values)), ("<=", max(values))] if op == "between" else [("=" if op == "with" else op, values[-1])]
            if flip and len(ops) == 2:
                raise NotUnderstood("I can't leave out a range of numbers yet. Try one limit, such as more than 100.")
            for o, v in ops:
                if not keep(target, _FLIP[o] if flip else o, v, before):
                    return text, out
            text, at = head + " " + after[used:], 0
    # "had no tip", "with zero distance"
    for c in sorted(numeric, key=len, reverse=True):
        for core in dict.fromkeys((words(c).lower(), " ".join(w for w in words(c).lower().split() if w not in _VAGUE), " ".join(w for w in words(c).lower().split() if w not in _VAGUE | {"annual", "base", "issued"} and w[0] != "("))):
            name = r"\s+".join(re.escape(w) for w in core.split())
            if name and (m := re.search(rf"\b(?:no|zero|without (?:a |any )?|0)\s*\b{name}s?\b(?:\s+at all)?", text, re.I)):
                flip, head = negated(text[:m.start()])
                if df[c].isna().any() and (re.match(r"\s*(?:recorded|listed|given|entered|on file)\b", text[m.end():], re.I) or not (df[c] == 0).any()):
                    out["blank"].append({"column": c, "is": not flip})      # "no bonus recorded" is an empty cell, not a zero
                    text = head + " " + re.sub(r"^\s*(?:recorded|listed|given|entered|on file)\b", "", text[m.end():], flags=re.I)
                    break
                out["where"].append({"column": c, "op": "<>" if flip else "=", "value": 0.0})
                text = head + " " + text[m.end():]
    # Rows sold at a loss
    if model["roles"]["profit"] and (m := re.search(r"\b(?:sold |made |ran )?at a loss\b|\bunprofitable\b|\bloss[- ]making\b|\b(?:have|had|has|with|make|makes) (?:a|an overall) loss\b(?: overall)?", text, re.I)):
        p = measure(model, model["roles"]["profit"])
        flip, head = negated(text[:m.start()])
        if p.get("column"):
            keep(p["column"], ">=" if flip else "<", 0.0, text[:m.start()] + (" " + text[m.end():] if m[0].lower().startswith(("unprof", "loss")) else ""))
            text = head + " " + text[m.end():]
    # Blank cells: "skipping rides with no payment type listed"
    for f in sorted(groupable(model), key=lambda f: -len(f["name"])):
        name = r"\s+".join(re.escape(w) for w in words(f["name"]).lower().split())
        m = re.search(rf"\b(?:where |when )?(?:the )?(?:(?:no|without (?:a |any )?|missing|blank|empty|unknown)\s*\b{name}s?\b(?: (?:type|method|name))?(?: (?:listed|given|recorded|at all|was given|is given))?|{name}s? (?:is|was|are|were) (?:blank|missing|empty|unknown|not (?:listed|given|recorded)))(?:\s*\(none\))?", text, re.I)
        if m:
            have = set(labels_of(df, model, f["name"]))
            blank = ["None"] if "None" in have else [v for v in ("Unknown", "(blank)") if v in have]
            flip, head = negated(text[:m.start()])
            if not blank and not flip:
                raise NotUnderstood(f"No row has an empty {words(f['name']).lower()} now. If cleaning filled some in, the Cleaning tab lists them.")
            if blank:
                out["exclude" if flip else "values"].setdefault(f["name"], []).extend(blank)
            text = head + " " + text[m.end():]
    # Times of day
    if hour := next((f["name"] for f in model.get("derived", []) if f["derived"] == "hour"), None):
        clock = lambda h, half: (int(h) % 12) + (12 if half.lower().startswith("p") else 0)  # noqa: E731
        t = r"(\d{1,2})(?::00)?\s*([ap]\.?m\.?)"
        for rx, ops in ((rf"\bbetween {t} and {t}", (">=", "<")), (rf"\bafter {t}", (">=",)), (rf"\bbefore {t}", ("<",)), (rf"\bat {t}", ("=",))):
            if m := re.search(rx, text, re.I):
                for i, o in enumerate(ops):
                    out["where"].append({"column": hour, "op": o, "value": float(clock(m[2 * i + 1], m[2 * i + 2]))})
                text = text[:m.start()] + " " + text[m.end():]
    if day := next((f["name"] for f in model.get("derived", []) if f["derived"] == "weekday"), None):
        for rx, days in ((r"\b(?:on |at |during |over )?(?:the )?weekends?\b", ["Saturday", "Sunday"]), (r"\b(?:on |during )(?:the )?weekdays?\b", ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])):
            if (m := re.search(rx, text, re.I)) and not re.search(r"\bby weekday\b", text, re.I):
                out["values"].setdefault(day, []).extend(days)
                text = text[:m.start()] + " " + text[m.end():]
    return re.sub(r"\b(with|where|having|when|whose|that|of|and|had|have|for|who|which)\s*([?.!]*)\s*$", r"\2", text.strip(), flags=re.I), out
