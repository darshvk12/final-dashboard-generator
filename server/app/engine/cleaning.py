"""Automatic cleaning.

Rule: never invent or rescale a number. Anything that changes what totals add up to is
either logged with a count, or only flagged for the user to decide.
"""
from __future__ import annotations

import datetime as dt
import re

import numpy as np
import pandas as pd

from .repair import look_alikes, repair

NULL_TOKENS = {"", "na", "n/a", "#n/a", "nan", "null", "none", "nil", "-", "--", "?", "#value!", "#ref!",
               "#div/0!", "#name?", "#null!", "#num!", "missing", "not available"}
# Written where a number or date should be. In a text column they stay, as they may be real labels.
FAILED_CELLS = {"error", "unknown", "undefined", "invalid", "tbd", "tba", "pending", "#error"}
DEFAULT_OPTIONS = {
    "repair": True,
    "merge_similar": False,
    "remove_duplicates": True,
    "remove_totals": True,
    "fill_text": True,          # empty categories become "Unknown"
    "fill_numbers": "blank",    # blank | median | zero
    "date_order": "auto",       # auto | dmy | mdy
}
UNKNOWN = "Unknown"
TYPE_THRESHOLD = 0.9

_ID_WORDS = {"id", "ids", "no", "num", "number", "code", "sku", "zip", "zipcode", "postcode", "pincode", "phone",
             "mobile", "key", "uuid", "guid", "ref", "invoice", "barcode"}
_CURRENCY = re.compile(r"[$€£¥₹₩]|\b(?:usd|eur|gbp|inr|rs|aed|cad|aud)\b\.?", re.I)
_NUM = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$", re.I)
_EURO = re.compile(r"^[+-]?\d{1,3}(\.\d{3})+(,\d+)?$|^[+-]?\d+,\d{1,2}$")
_GROUPED = re.compile(r"^[+-]?\d{1,3}(?:,\d{2,3})*,\d{3}(?:\.\d+)?$")
_DMY = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4}|\d{2})(?:[ T,]+(.+))?$")
_YMD = re.compile(r"^(\d{4})[/\-.]?(\d{2})[/\-.]?(\d{2})(?:[ T].*)?$|^\d{4}[/\-]\d{1,2}[/\-]\d{1,2}(?:[ T].*)?$")
_MONTH_NAME = re.compile(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b", re.I)
_TOTAL = re.compile(r"^(grand\s+total|sub\s*-?\s*total|total|totals)\s*:?$", re.I)


_CURRENCY_WORDS = {"usd", "eur", "gbp", "inr", "rs", "aed", "cad", "aud"}
_LEADING_NUMBER = re.compile(r"[+-]?[\d,]*\.?\d")
_LETTERS = re.compile(r"[^\W\d_]+")
_YM = re.compile(r"^((?:19|20)\d{2})[/\-](\d{1,2})$")
_MY = re.compile(r"^(\d{1,2})[/\-]((?:19|20)\d{2})$")
_UNIT_NAMES = {
    "oz": "oz ounce ounces", "g": "g gram grams gm gms", "kg": "kg kgs kilo kilos kilogram kilograms", "mg": "mg", "lb": "lb lbs pound pounds", "ton": "ton tons tonne tonnes",
    "ml": "ml", "l": "l ltr litre litres liter liters", "mm": "mm", "cm": "cm", "km": "km kms kilometre kilometres kilometer kilometers", "mi": "mi mile miles", "ft": "ft feet foot",
    "in": "inch inches", "sec": "s sec secs second seconds", "min": "min mins minute minutes", "hr": "h hr hrs hour hours", "day": "day days", "week": "week weeks", "month": "month months",
    "year": "yr yrs year years", "pcs": "pc pcs piece pieces", "unit": "unit units", "kwh": "kwh", "kw": "kw", "mph": "mph", "km/h": "km/h kmh kph", "sq ft": "sqft", "gb": "gb", "mb": "mb",
}
_UNITS = {word: unit for unit, names in _UNIT_NAMES.items() for word in names.split()}
_WITH_UNIT = re.compile(r"^([+-]?[\d,]*\.?\d+)(\s*)([a-z]+(?:/h)?)\b\.?(.*)$", re.I)
_NOT_UNITS = {"st", "nd", "rd", "th", "am", "pm", "a", "p", "k", "m", "b", "mn", "bn", "mm", "cr", "lakh", "lakhs", "crore", "crores", "million", "billion", "thousand", "x", "e"} - set(_UNITS)


def _distinct(s: pd.Series) -> tuple[np.ndarray, list]:
    """Which distinct value each row has, and those values. Work is done once per value and spread over the rows."""
    codes, values = pd.factorize(s.to_numpy(dtype=object), use_na_sentinel=False)
    return codes, list(values)


def _flags(codes: np.ndarray, values: list, test, index: pd.Index) -> pd.Series:
    """A yes or no per row, from a test of each distinct value."""
    return pd.Series(np.fromiter((bool(test(v)) for v in values), dtype=bool, count=len(values))[codes], index=index)


def _mostly(codes: np.ndarray, values: list, test, share: float) -> bool:
    """Whether at least this share of the rows could pass. Stops at the first values that settle it."""
    rows = np.bincount(codes, minlength=len(values)).tolist()
    left = len(codes) - share * len(codes) + 1e-6
    for v, n in zip(values, rows):
        if not test(v):
            left -= n
            if left < 0:
                return False
    return True


def _may_be_number(v: str) -> bool:
    """False only for text that can't be a number however its column is read, such as a comment or "SO-1001"."""
    v = v.strip()
    if _LEADING_NUMBER.match(v):
        return True
    return any(ch.isdecimal() for ch in v) and all(w.casefold() in _CURRENCY_WORDS or w in "eE" for w in _LETTERS.findall(v))


def _is_date_text(v: str) -> bool:
    return bool(_DMY.match(v) or _YMD.match(v) or _YM.match(v) or _MY.match(v) or _MONTH_NAME.search(v))


def _to_days(parsed: pd.Series) -> pd.Series:
    """Nanosecond dates. Years the app can't hold, such as the 0001-01-01 some systems write for "no date", become empty."""
    return parsed.where((parsed >= "1678-01-01") & (parsed < "2262-01-01")).astype("datetime64[ns]")


def _moment(v: dt.date) -> pd.Timestamp:
    """The same limit for a real date cell, as in Excel."""
    return pd.Timestamp(v).tz_localize(None) if 1678 <= v.year < 2262 else pd.NaT


def looks_like_id(name: str) -> bool:
    """'Order ID', 'orderId', 'Zip Code' are identifiers; 'Number of Orders' and 'Invoice Amount' are not."""
    words = re.findall(r"[a-z]+|\d+", re.sub(r"([a-z])([A-Z])", r"\1 \2", name).lower())
    return bool(words) and (words[-1] in _ID_WORDS or words[0] in {"id", "sku", "uuid"})


def _samples(s: pd.Series, n: int = 3) -> str:
    return ", ".join(f"'{str(v)[:30]}'" for v in pd.unique(s)[:n])


def _none_is_a_label(df: pd.DataFrame) -> set[str]:
    """Columns where "None" is a real answer, as in a discount band of None, Low or High.

    Some programs also write None for an empty cell. So it only counts as a label among a few repeated words,
    in a column with no other blanks, and in a file that never uses None where a number or a name should be.
    """
    found: set[str] = set()
    for c in df.columns:
        if not any(isinstance(v, str) and v.strip().casefold() == "none" for v in set(df[c].tolist())):
            continue
        t = df[c].map(lambda v: v.strip().casefold() if isinstance(v, str) else "" if v is None or v != v else str(v))
        none = t == "none"
        if not none.any():
            continue
        rest = t[~none]
        words_only = len(rest) and not rest.isin(NULL_TOKENS).any() and not rest.str.contains(r"\d").any()
        if not (words_only and 2 <= rest.nunique() <= 12 and len(rest) >= 3 * rest.nunique() and not looks_like_id(str(c))):
            return set()
        found.add(c)
    return found


def _empty_cells(s: pd.Series, none_is_a_label: bool) -> int:
    codes, values = _distinct(s)
    nulls = NULL_TOKENS - {"none"} if none_is_a_label else NULL_TOKENS
    return int(_flags(codes, values, lambda v: v is None or v != v or (isinstance(v, str) and v.strip().casefold() in nulls), s.index).sum())


def _strip_units(text: pd.Series) -> tuple[pd.Series, str | None, int]:
    """'12 oz' to '12' when the whole column is in one unit. Returns the text, the unit and how many cells had more words after it."""
    codes, values = _distinct(text)
    found = [_WITH_UNIT.search(str(v).strip()) for v in values]
    if not any(found):
        return text, None, 0
    parts = pd.DataFrame([m.groups() if m else (None,) * 4 for m in found], dtype=object).iloc[codes].set_axis(text.index)
    has = parts[0].notna()
    if (has | _flags(codes, values, lambda v: _NUM.match(str(v).strip()), text.index)).mean() < TYPE_THRESHOLD:
        return text, None, 0
    names = parts.loc[has, 2].str.casefold()
    units = names.map(lambda w: _UNITS.get(w, w)).unique()
    if len(units) != 1 or units[0] in _NOT_UNITS:
        return text, None, 0
    more = parts.loc[has, 3].str.strip() != ""
    # An unfamiliar word has to be written like a unit: "37 patients", never "12B" or "100 Main Street".
    if units[0] not in _UNIT_NAMES and (more.any() or (parts.loc[has, 1] == "").any() or len(units[0]) < 3):
        return text, None, 0
    if more.mean() > 0.3:
        return text, None, 0
    return text.where(~has, parts[0]), str(units[0]), int(more.sum())


_SYMBOL = re.compile(r"[$€£¥₹₩]")
_IN_BRACKETS = re.compile(r"^\((.*)\)$")
_MINUS_AFTER = re.compile(r"^[^-]*\d-$")
_GAPS = re.compile(r"[\s\u00a0'\u2019]")
_TWO_PLACES = re.compile(r"^[+-]?\d+\.\d{1,2}$")


def _parse_number(text: pd.Series) -> tuple[pd.Series, dict]:
    """Parse text cells to numbers. Returns (floats with NaN where unparseable, info)."""
    info: dict = {}
    codes, values = _distinct(text)
    symbols: dict[str, None] = {}
    # Per distinct value: the bare text, whether it is negative, a percentage, and which way its commas and dots read.
    bare, minus, percent, grouped, euro, two_places = [], [], [], [], [], []
    for v in values:
        t = str(v).strip()
        neg = pct = False
        if not _NUM.match(t):
            if m := _SYMBOL.search(t):
                symbols.setdefault(m[0])
            neg, pct = bool(_IN_BRACKETS.match(t) or _MINUS_AFTER.match(t)), t.endswith("%")
            t = re.sub(r"-$", "", _IN_BRACKETS.sub(r"\1", t))
            t = _GAPS.sub("", _CURRENCY.sub("", t).replace("%", "")).replace("\u2212", "-")
        bare.append(t)
        minus.append(neg)
        percent.append(pct)
        grouped.append(bool(_GROUPED.match(t)))
        euro.append("," in t and bool(_EURO.match(t)))
        two_places.append(bool(_TWO_PLACES.match(t)))
    if len(symbols) > 1:
        info["mixed_currency"] = sorted(symbols)
    if symbols:
        info["currency"] = next(iter(symbols))
    # "1.234,56" style: needs a real decimal comma as evidence and nothing that contradicts it.
    if any(euro) and not any(grouped) and not any(two_places):
        bare = [t.replace(".", "").replace(",", ".") for t in bare]
        info["decimal_comma"] = True
    else:
        bare = [t.replace(",", "") if g else t for t, g in zip(bare, grouped)]
    good = [bool(_NUM.match(t)) for t in bare]
    numbers = pd.to_numeric(pd.Series([t if g else None for t, g in zip(bare, good)], dtype=object), errors="coerce").to_numpy(dtype=float, na_value=np.nan)
    numbers = np.where(minus, -numbers, numbers) if len(values) else numbers
    spread = lambda x, kind: pd.Series(np.asarray(x, dtype=kind)[codes], index=text.index)  # noqa: E731
    out, pct, ok = spread(numbers, float), spread(percent, bool), spread(good, bool)
    if pct.any():
        if (pct | ~ok).all():
            out = out / 100
            info["percent"] = True
        else:
            info["mixed_percent"] = int(pct.sum())
            # Is 0.09% next to 0.05 the same scale, or is 45% next to 0.4? Whichever puts the two groups closer together.
            size = lambda v: float(np.log10(v[v != 0].abs().median())) if (v != 0).any() and v.notna().any() else np.nan  # noqa: E731
            gap = size(out[pct & ok]) - size(out[~pct & ok])
            if gap != gap or abs(gap - 2) < abs(gap):
                out = out.where(~pct, out / 100)
            else:
                info["percent_sign_ignored"] = True
    out = out.replace([np.inf, -np.inf], np.nan)
    return out, info


def _parse_dates(vals: pd.Series, order: str) -> tuple[pd.Series, dict]:
    """Parse text cells to dates, each distinct one once."""
    codes, values = _distinct(vals)
    if len(values) < len(vals):
        out, info = _parse_date_values(pd.Series(values, dtype=object), order)
        if "conflict" not in info:      # settled by how many rows say what, so it needs them all
            return pd.Series(out.to_numpy()[codes], index=vals.index), info
    return _parse_date_values(vals, order)


def _parse_date_values(vals: pd.Series, order: str) -> tuple[pd.Series, dict]:
    """Decides day/month order for the whole column, not per cell."""
    out = pd.Series(pd.NaT, index=vals.index, dtype="datetime64[ns]")
    info: dict = {}
    t = vals.astype(str).str.strip()

    ymd = t.str.match(_YMD)
    if ymd.any():
        parsed = pd.to_datetime(t[ymd], errors="coerce", format="mixed", utc=True)
        out[ymd] = _to_days(parsed.dt.tz_localize(None))

    parts = t.str.extract(_DMY)
    is_dmy = parts[0].notna() & ~ymd
    if is_dmy.any():
        a, b = parts.loc[is_dmy, 0].astype(int), parts.loc[is_dmy, 1].astype(int)
        day_first, month_first = bool((a > 12).any()), bool((b > 12).any())
        if order in ("dmy", "mdy"):
            use_dmy = order == "dmy"
        elif day_first != month_first:
            use_dmy = day_first
        else:
            use_dmy = bool((a > 12).sum() > (b > 12).sum())
            info["conflict" if day_first else "ambiguous"] = True
        info["order"] = "dmy" if use_dmy else "mdy"
        y = parts.loc[is_dmy, 2].astype(int)
        y = y.where(y >= 100, y + np.where(y < 70, 2000, 1900))
        d, m = (a, b) if use_dmy else (b, a)
        out[is_dmy] = _to_days(pd.to_datetime(pd.DataFrame({"year": y, "month": m, "day": d}), errors="coerce"))

    ym, my = t.str.extract(_YM), t.str.extract(_MY)
    for y, m in ((ym[0], ym[1]), (my[1], my[0])):
        month_only = y.notna() & out.isna() & pd.to_numeric(m).between(1, 12)
        # 2009-10, 2010-11, 2011-12 are seasons or financial years, not months.
        if month_only.any() and not (pd.to_numeric(m[month_only]) == (pd.to_numeric(y[month_only]) + 1) % 100).all():
            out[month_only] = pd.to_datetime(pd.DataFrame({"year": y[month_only].astype(int), "month": m[month_only].astype(int), "day": 1})).astype("datetime64[ns]")

    named = t.str.contains(_MONTH_NAME) & t.str.contains(r"\d") & out.isna()
    if named.any():
        parsed = pd.to_datetime(t[named].str.replace(r"(\d)(st|nd|rd|th)\b", r"\1", regex=True),
                                errors="coerce", format="mixed", utc=True)
        out[named] = _to_days(parsed.dt.tz_localize(None))
    return out, info


def _examples(before: pd.Series, after: pd.Series, show, n: int = 3) -> list[list[str]]:
    """Up to n different [was, now] pairs for the cleaning log."""
    out: dict[str, str] = {}
    for was, now in zip(before, after):
        if now == now and now is not pd.NaT and str(was) not in out and str(was) != show(now):
            out[str(was)] = show(now)
            if len(out) == n:
                break
    return [[a[:40], b[:40]] for a, b in out.items()]


def _harmonise(s: pd.Series) -> tuple[pd.Series, int, list[list[str]]]:
    """Merge labels that differ only by case, spacing or a trailing dot into the commonest spelling."""
    counts = s.value_counts()
    groups: dict[str, list[str]] = {}
    for label in counts.index:
        groups.setdefault(" ".join(label.split()).strip(" .").casefold(), []).append(label)
    mapping = {v: labels[0] for labels in groups.values() if len(labels) > 1 for v in labels[1:]}
    if not mapping:
        return s, 0, []
    changed = int(sum(counts[v] for v in mapping))
    return s.map(lambda v: mapping.get(v, v)).astype(s.dtype), changed, [[a, b] for a, b in list(mapping.items())[:3]]


def clean(raw: pd.DataFrame, options: dict | None = None) -> tuple[pd.DataFrame, dict]:
    opts = {**DEFAULT_OPTIONS, **(options or {})}
    steps: list[dict] = []

    def log(action: str, column: str | None, count: int, detail: str, level: str = "info", examples: list | None = None):
        steps.append({"action": action, "column": column, "count": int(count), "detail": detail, "level": level, "examples": examples or []})

    df = raw.copy()
    rows_in, cols_in = df.shape

    # 1. Trim text and recognise the many spellings of "empty".
    tokens = 0
    labels = _none_is_a_label(df)
    for c in df.columns:
        s = df[c]
        cells = s.to_numpy(dtype=object)
        is_str = np.fromiter((isinstance(v, str) for v in cells), dtype=bool, count=len(cells))
        if is_str.any():
            codes, values = _distinct(s[is_str])
            tidy = [" ".join(v.split()) for v in values]
            low = [v.casefold() for v in tidy]
            nulls = NULL_TOKENS - {"none"} if c in labels else NULL_TOKENS
            nul = np.fromiter((v in nulls for v in low), dtype=bool, count=len(low))[codes]
            if not {"missing", "none", "nil", "null"}.isdisjoint(low):
                once = np.fromiter((v in {"missing", "none", "nil", "null"} for v in low), dtype=bool, count=len(low))[codes]
                if once.sum() == 1 and len(codes) >= 20 and len(set(tidy)) > 0.8 * len(codes):
                    nul &= ~once        # one film called "Missing" in a list of titles is a title
            tokens += int((nul & np.fromiter((v != "" for v in tidy), dtype=bool, count=len(tidy))[codes]).sum())
            t = np.empty(len(tidy), dtype=object)
            t[:] = tidy
            t = t[codes]
            t[nul] = None
            s = s.copy()
            s[is_str] = t
            df[c] = s
        df[c] = df[c].where(df[c].notna(), None)
    if tokens:
        log("empty_markers", None, tokens, f"Treated {tokens:,} placeholder value(s) such as 'N/A' or '-' as empty.")

    empty_cols = [c for c in df.columns if df[c].isna().all()]
    if empty_cols:
        df = df.drop(columns=empty_cols)
        log("empty_columns", None, len(empty_cols), f"Removed empty column(s): {', '.join(empty_cols[:10])}.")
    blank_rows = df.isna().all(axis=1)
    if blank_rows.any():
        df = df[~blank_rows]
        log("empty_rows", None, blank_rows.sum(), f"Removed {int(blank_rows.sum()):,} empty row(s).")

    # 2. "Total" lines inside the data would double every sum.
    if opts["remove_totals"] and df.shape[1] > 1 and len(df):
        first = df.bfill(axis=1).iloc[:, 0]
        is_total = first.map(lambda v: isinstance(v, str) and bool(_TOTAL.match(v)))
        is_total &= df.isna().any(axis=1) | (df.shape[1] == 2)
        if is_total.any() and is_total.mean() < 0.3:
            df = df[~is_total]
            log("total_rows", None, is_total.sum(),
                f"Removed {int(is_total.sum()):,} total line(s) that would have been counted twice.", "warning")

    # 3. Types, decided per column.
    types: dict[str, str] = {}
    formats: dict[str, dict] = {}
    for c in list(df.columns):
        s = df[c]
        vals = s.dropna()
        if vals.empty:
            types[c] = "text"
            continue
        kinds = {type(v) for v in set(vals.tolist())} if vals.dtype == object else {None}
        if kinds == {str}:
            native_dates = native_nums = pd.Series(False, index=vals.index)
        else:
            native_dates = vals.map(lambda v: isinstance(v, (dt.datetime, dt.date)))
            native_nums = vals.map(lambda v: isinstance(v, (int, float, np.number)) and not isinstance(v, bool))
        if kinds != {str} and vals.map(lambda v: isinstance(v, bool)).all():
            df[c] = s.map({True: "Yes", False: "No"})
            types[c] = "text"
            continue

        text = vals if kinds == {str} else vals[~native_dates & ~native_nums].map(str).astype(object)
        codes, values = _distinct(text)
        failed = _flags(codes, values, lambda v: v.strip().casefold() in FAILED_CELLS, text.index)
        judged = len(vals) - int(failed.sum())      # "ERROR" says nothing about what the column holds
        if not judged:
            failed, judged = failed & False, len(vals)
        sure = text[~failed]
        # Dates
        if native_dates.any() or (len(sure) and _mostly(*_distinct(sure), _is_date_text, 0.6) and _flags(*_distinct(sure), _is_date_text, sure.index).mean() > 0.6):
            compact = not native_dates.any() and text.str.match(r"^\d{8}$").all() and not re.search(r"date|day", c, re.I)
            if not compact:
                parsed, info = _parse_dates(text, opts["date_order"])
                got = int(parsed.notna().sum()) + int(native_dates.sum())
                if got / judged >= TYPE_THRESHOLD:
                    col = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
                    if native_dates.any():
                        col[vals.index[native_dates]] = vals[native_dates].map(_moment).astype("datetime64[ns]")
                    col[parsed.index] = parsed
                    bad = vals[col[vals.index].isna()]
                    df[c] = col
                    types[c] = "date"
                    if info.get("ambiguous") or info.get("conflict"):
                        shown = "day/month/year" if info["order"] == "dmy" else "month/day/year"
                        why = "Every date also fits the other order" if info.get("ambiguous") else "The column mixes both orders"
                        log("date_order", c, len(parsed), f"{why}. Read as {shown}. Change the date order in cleaning options if that is wrong.", "warning")
                    elif len(text):
                        log("dates", c, len(parsed), f"Converted {len(parsed):,} text value(s) to dates.",
                            examples=_examples(text, parsed, lambda v: f"{v.day} {v:%b %Y}"))
                    if len(bad):
                        log("bad_dates", c, len(bad), f"{len(bad):,} value(s) weren't valid dates and were left empty: {_samples(bad)}.", "warning")
                    continue

        # Numbers
        leading_zero = any(len(v) > 1 and v[0] == "0" and v.isdecimal() for v in values)
        long_digits = any(len(v) >= 12 and v.isdecimal() for v in values)
        # Most columns of words or codes are ruled out by their first few hundred values.
        hopeful = native_nums.any() or not len(sure) or _mostly(*_distinct(sure), _may_be_number, TYPE_THRESHOLD)
        if hopeful and not leading_zero and not long_digits:
            unit, extra = None, 0
            if len(text):
                bare, unit, extra = (text, None, 0) if looks_like_id(c) else _strip_units(sure)
                parsed, info = _parse_number(bare.reindex(text.index).fillna(text))
            else:
                parsed, info = pd.Series(dtype=float), {}
            got = int(parsed.notna().sum()) + int(native_nums.sum())
            if got / judged >= TYPE_THRESHOLD:
                col = pd.Series(np.nan, index=s.index, dtype=float)
                if native_nums.any():
                    col[vals.index[native_nums]] = vals[native_nums].astype(float)
                col[parsed.index] = parsed
                bad = vals[col[vals.index].isna()]
                present = col.dropna()
                whole = bool(len(present)) and bool((present % 1 == 0).all()) and bool((present.abs() < 2**53).all())
                df[c] = col.astype("Int64") if whole else col
                types[c] = "integer" if whole else "number"
                formats[c] = {k: info[k] for k in ("currency", "percent") if k in info}
                untidy = ~_flags(codes, values, _NUM.match, text.index)
                messy = int(untidy.sum()) - len(bad) if len(text) else 0
                if messy > 0:
                    log("numbers", c, messy, f"Converted {messy:,} formatted value(s) such as {_samples(text[untidy], 2)} to numbers.",
                        examples=_examples(text[untidy], parsed[untidy], lambda v: f"{v:,.12g}"))
                if unit:
                    more = f" {extra:,} of them had more words after the unit, which were left out." if extra else ""
                    log("unit", c, int(text.str.match(_WITH_UNIT).sum()), f"Every value is in the same unit ({unit}), so the numbers were kept without it.{more}", "warning" if extra else "info")
                if len(bad):
                    log("bad_numbers", c, len(bad), f"{len(bad):,} value(s) weren't numbers and were left empty: {_samples(bad)}.", "warning")
                if info.get("mixed_currency"):
                    log("mixed_currency", c, len(vals), f"Contains several currencies ({' '.join(info['mixed_currency'])}). Amounts were not converted, so totals mix currencies.", "warning")
                if info.get("mixed_percent"):
                    log("mixed_percent", c, info["mixed_percent"], "Some values have a % sign and some don't. " + ("The numbers are on the same scale, so the sign was ignored."
                        if info.get("percent_sign_ignored") else "Those with % were divided by 100."), "warning")
                continue

        # Text
        s = s.map(lambda v: None if v is None or v != v else str(int(v)) if isinstance(v, float) and v % 1 == 0 else str(v))
        uniq = s.dropna().str.casefold().unique()
        if set(uniq) <= {"yes", "no", "y", "n", "true", "false"} and len(uniq) > 1:
            s = s.map(lambda v: None if v is None or v != v else "Yes" if v.casefold() in ("yes", "y", "true") else "No")
        if not looks_like_id(c):
            s, changed, ex = _harmonise(s)
            if changed:
                shown = "; ".join(f"'{a}' to '{b}'" for a, b in ex)
                log("labels", c, changed, f"Merged {changed:,} label(s) that differed only by case or spacing ({shown}).", examples=ex)
        df[c] = s
        types[c] = "text"

    # 4. Exact duplicate rows, compared after cleaning so formatting can't hide them.
    dup = df.duplicated()
    if dup.any():
        n = int(dup.sum())
        if opts["remove_duplicates"]:
            df = df[~dup]
            log("duplicates", None, n, f"Removed {n:,} row(s) identical to another row in every column. Turn this off if repeats are genuine.", "warning")
        else:
            log("duplicates", None, n, f"{n:,} row(s) are identical to another row. They were kept.", "warning")

    # 5. Gaps and misspellings that the other rows prove.
    if opts["repair"]:
        df, repairs = repair(df, types)
        for r in repairs:
            if r["kind"] == "restored":
                shown = "; ".join(f"'{a}' to '{b}'" for a, b in r["examples"])
                log("repair_letters", r["column"], r["count"], f"Restored {r['count']:,} value(s) where another character had replaced letters ({shown}).", "warning", r["examples"])
                continue
            by = max(r["by"], key=r["by"].get)
            if r["kind"] == "split":
                log("repair_split", r["column"], r["count"], f"Moved the {by} out of {r['count']:,} {r['column']} value(s) and into its own column.", examples=r["examples"])
                continue
            if r["kind"] == "filled":
                log("repair_gaps", r["column"], r["count"], f"Filled {r['count']:,} empty value(s) from other rows with the same {by}, which all agree.")
            else:
                shown = "; ".join(f"'{a}' to '{b}'" for a, b in r["examples"])
                log("repair_spelling", r["column"], r["count"], f"Corrected {r['count']:,} misspelt value(s) to match other rows with the same {by} ({shown}).", examples=r["examples"])
    for c in [c for c in df.columns if types[c] == "text" and not looks_like_id(c)]:
        near = look_alikes(df[c])
        if near:
            n, shown = int(df[c].isin(near).sum()), "; ".join(f"'{a}' and '{b}'" for a, b in list(near.items())[:3])
            if opts["merge_similar"]:
                df[c] = df[c].map(lambda v, near=near: near.get(v, v))
                log("merge_similar", c, n, f"Merged {n:,} label(s) one letter away from a common one ({shown}).", "warning", [list(x) for x in list(near.items())[:3]])
            else:
                log("similar", c, n, f"Some labels may be misspelt: {shown}. They were left as they are. Turn on 'Merge look-alike labels' to combine them.", "warning")

    # 6. Missing values.
    missing = {c: int(df[c].isna().sum()) for c in df.columns}
    for c, n in missing.items():
        if not n:
            continue
        pct = n / max(1, len(df))
        if types[c] == "text":
            if opts["fill_text"] and not looks_like_id(c):
                df[c] = df[c].where(df[c].notna(), UNKNOWN)
                log("fill_text", c, n, f"Labelled {n:,} empty value(s) ({pct:.0%}) '{UNKNOWN}'.", examples=[["(empty)", UNKNOWN]])
        elif types[c] in ("integer", "number"):
            if opts["fill_numbers"] == "median":
                med = float(df[c].median())
                df[c] = df[c].astype(float).fillna(med)
                types[c] = "number"
                log("fill_numbers", c, n, f"Filled {n:,} empty value(s) with the median, {med:,.2f}. Totals include these estimates.", "warning")
            elif opts["fill_numbers"] == "zero":
                df[c] = df[c].fillna(0)
                log("fill_numbers", c, n, f"Filled {n:,} empty value(s) with 0.", "warning")
            else:
                log("missing", c, n, f"{n:,} value(s) ({pct:.0%}) are empty. They are left out of totals and averages, not guessed.",
                    "warning" if pct > 0.05 else "info")
        else:
            log("missing", c, n, f"{n:,} date(s) ({pct:.0%}) are empty. Those rows don't appear in time charts.", "warning" if pct > 0.05 else "info")

    # 7. Flag, never change, extreme values.
    for c in df.columns:
        if types[c] in ("integer", "number") and not looks_like_id(c):
            v = df[c].dropna().astype(float)
            if len(v) >= 20:
                q1, q3 = v.quantile([0.25, 0.75])
                iqr = q3 - q1
                if iqr > 0:
                    out = v[(v < q1 - 3 * iqr) | (v > q3 + 3 * iqr)]
                    if len(out):
                        extreme = out.loc[(out - v.median()).abs().idxmax()]
                        log("outliers", c, len(out), f"{len(out):,} unusually large or small value(s), the most extreme being {extreme:,.2f}. Kept as they are.", "warning")

    df = df.reset_index(drop=True)
    cells = max(1, rows_in * cols_in)
    report = {
        "options": opts, "steps": steps, "types": types, "formats": formats, "missing": missing,
        "rows_in": rows_in, "rows_out": len(df), "columns_in": cols_in, "columns_out": df.shape[1],
        # Dates are left out: reading a well-formed date isn't a correction.
        "fixes": sum(s["count"] for s in steps if s["action"] in ("labels", "numbers", "repair_gaps", "repair_spelling", "repair_letters", "repair_split", "merge_similar", "fill_text", "fill_numbers")) + rows_in - len(df),
        "completeness": round(1 - float(sum(_empty_cells(raw[c], c in labels) for c in raw.columns)) / cells, 4),
    }
    return df, report
