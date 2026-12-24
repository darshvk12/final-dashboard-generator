"""Automatic cleaning.

Rule: never invent or rescale a number. Anything that changes what totals add up to is
either logged with a count, or only flagged for the user to decide.
"""
from __future__ import annotations

import datetime as dt
import re

import numpy as np
import pandas as pd

NULL_TOKENS = {"", "na", "n/a", "#n/a", "nan", "null", "none", "nil", "-", "--", "?", "#value!", "#ref!",
               "#div/0!", "#name?", "#null!", "#num!", "missing", "not available"}
DEFAULT_OPTIONS = {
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


def looks_like_id(name: str) -> bool:
    """'Order ID', 'orderId', 'Zip Code' are identifiers; 'Number of Orders' and 'Invoice Amount' are not."""
    words = re.findall(r"[a-z]+|\d+", re.sub(r"([a-z])([A-Z])", r"\1 \2", name).lower())
    return bool(words) and (words[-1] in _ID_WORDS or words[0] in {"id", "sku", "uuid"})


def _samples(s: pd.Series, n: int = 3) -> str:
    return ", ".join(f"'{str(v)[:30]}'" for v in pd.unique(s)[:n])


def _parse_number(text: pd.Series) -> tuple[pd.Series, dict]:
    """Parse text cells to numbers. Returns (floats with NaN where unparseable, info)."""
    info: dict = {}
    t = text.astype(str).str.strip()
    symbols = t.str.extract(r"([$€£¥₹₩])", expand=False).dropna().unique()
    if len(symbols) > 1:
        info["mixed_currency"] = sorted(symbols)
    if len(symbols):
        info["currency"] = symbols[0]
    neg = t.str.match(r"^\(.*\)$") | t.str.match(r"^[^-]*\d-$")
    pct = t.str.endswith("%")
    t = t.str.replace(r"^\((.*)\)$", r"\1", regex=True).str.replace(r"-$", "", regex=True)
    t = t.str.replace(_CURRENCY, "", regex=True).str.replace("%", "", regex=False)
    t = t.str.replace(r"[\s\u00a0'\u2019]", "", regex=True).str.replace("\u2212", "-", regex=False)
    grouped = t.str.match(_GROUPED)
    # "1.234,56" style: needs a real decimal comma as evidence and nothing that contradicts it.
    euro = t.str.match(_EURO) & t.str.contains(",", regex=False)
    if euro.any() and not (grouped | t.str.match(r"^[+-]?\d+\.\d{1,2}$")).any():
        t = t.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
        info["decimal_comma"] = True
    else:
        t = t.where(~grouped, t.str.replace(",", "", regex=False))
    ok = t.str.match(_NUM)
    out = pd.to_numeric(t.where(ok), errors="coerce").astype(float)
    out = out.where(~neg, -out)
    if pct.any():
        if (pct | ~ok).all():
            out = out / 100
            info["percent"] = True
        else:
            info["mixed_percent"] = int(pct.sum())
            out = out.where(~pct, out / 100)
    out = out.replace([np.inf, -np.inf], np.nan)
    return out, info


def _parse_dates(vals: pd.Series, order: str) -> tuple[pd.Series, dict]:
    """Parse text cells to dates; decides day/month order for the whole column, not per cell."""
    out = pd.Series(pd.NaT, index=vals.index, dtype="datetime64[ns]")
    info: dict = {}
    t = vals.astype(str).str.strip()

    ymd = t.str.match(_YMD)
    if ymd.any():
        parsed = pd.to_datetime(t[ymd], errors="coerce", format="mixed", utc=True)
        out[ymd] = parsed.dt.tz_localize(None).astype("datetime64[ns]")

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
        out[is_dmy] = pd.to_datetime(pd.DataFrame({"year": y, "month": m, "day": d}), errors="coerce").astype("datetime64[ns]")

    named = t.str.contains(_MONTH_NAME) & t.str.contains(r"\d") & out.isna()
    if named.any():
        parsed = pd.to_datetime(t[named].str.replace(r"(\d)(st|nd|rd|th)\b", r"\1", regex=True),
                                errors="coerce", format="mixed", utc=True)
        out[named] = parsed.dt.tz_localize(None).astype("datetime64[ns]")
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
        groups.setdefault(re.sub(r"\s+", " ", label).strip(" .").casefold(), []).append(label)
    mapping = {v: labels[0] for labels in groups.values() if len(labels) > 1 for v in labels[1:]}
    if not mapping:
        return s, 0, []
    changed = int(s.isin(mapping).sum())
    return s.replace(mapping), changed, [[a, b] for a, b in list(mapping.items())[:3]]


def clean(raw: pd.DataFrame, options: dict | None = None) -> tuple[pd.DataFrame, dict]:
    opts = {**DEFAULT_OPTIONS, **(options or {})}
    steps: list[dict] = []

    def log(action: str, column: str | None, count: int, detail: str, level: str = "info", examples: list | None = None):
        steps.append({"action": action, "column": column, "count": int(count), "detail": detail, "level": level, "examples": examples or []})

    df = raw.copy()
    rows_in, cols_in = df.shape

    # 1. Trim text and recognise the many spellings of "empty".
    tokens = 0
    for c in df.columns:
        s = df[c]
        is_str = s.map(lambda v: isinstance(v, str))
        if is_str.any():
            t = s[is_str].str.replace(r"[\s\u00a0]+", " ", regex=True).str.strip()
            nul = t.str.casefold().isin(NULL_TOKENS)
            tokens += int((nul & (t != "")).sum())
            s = s.copy()
            s[is_str] = t.where(~nul, None)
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
        native_dates = vals.map(lambda v: isinstance(v, (dt.datetime, dt.date)))
        native_nums = vals.map(lambda v: isinstance(v, (int, float, np.number)) and not isinstance(v, bool))
        if vals.map(lambda v: isinstance(v, bool)).all():
            df[c] = s.map({True: "Yes", False: "No"})
            types[c] = "text"
            continue

        text = vals[~native_dates & ~native_nums].map(str)
        # Dates
        if native_dates.any() or (len(text) and (text.str.match(_DMY) | text.str.match(_YMD) | text.str.contains(_MONTH_NAME)).mean() > 0.6):
            compact = not native_dates.any() and text.str.match(r"^\d{8}$").all() and not re.search(r"date|day", c, re.I)
            if not compact:
                parsed, info = _parse_dates(text, opts["date_order"])
                got = int(parsed.notna().sum()) + int(native_dates.sum())
                if got / len(vals) >= TYPE_THRESHOLD:
                    col = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
                    if native_dates.any():
                        col[vals.index[native_dates]] = pd.to_datetime(
                            vals[native_dates].map(lambda v: pd.Timestamp(v).tz_localize(None)), errors="coerce").astype("datetime64[ns]")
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
        all_text = vals.map(lambda v: v if isinstance(v, str) else repr(float(v)) if native_nums.any() else str(v))
        plain = text.str.match(r"^\d+$") if len(text) else pd.Series(dtype=bool)
        leading_zero = bool(len(text)) and bool(text.str.match(r"^0\d+$").any())
        long_digits = bool(len(text)) and bool((plain & (text.str.len() >= 12)).any())
        if not leading_zero and not long_digits:
            if len(text):
                parsed, info = _parse_number(text)
            else:
                parsed, info = pd.Series(dtype=float), {}
            got = int(parsed.notna().sum()) + int(native_nums.sum())
            if got / len(vals) >= TYPE_THRESHOLD:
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
                messy = int((~text.str.match(_NUM)).sum()) - len(bad) if len(text) else 0
                if messy > 0:
                    log("numbers", c, messy, f"Converted {messy:,} formatted value(s) such as {_samples(text[~text.str.match(_NUM)], 2)} to numbers.",
                        examples=_examples(text[~text.str.match(_NUM)], parsed[~text.str.match(_NUM)], lambda v: f"{v:,.12g}"))
                if len(bad):
                    log("bad_numbers", c, len(bad), f"{len(bad):,} value(s) weren't numbers and were left empty: {_samples(bad)}.", "warning")
                if info.get("mixed_currency"):
                    log("mixed_currency", c, len(vals), f"Contains several currencies ({' '.join(info['mixed_currency'])}). Amounts were not converted, so totals mix currencies.", "warning")
                if info.get("mixed_percent"):
                    log("mixed_percent", c, info["mixed_percent"], "Some values have a % sign and some don't. Those with % were divided by 100.", "warning")
                continue

        # Text
        s = s.map(lambda v: None if v is None or v != v else str(int(v)) if isinstance(v, float) and v % 1 == 0 else str(v))
        uniq = s.dropna().str.casefold().unique()
        if set(uniq) <= {"yes", "no", "y", "n", "true", "false"} and len(uniq) > 1:
            s = s.map(lambda v: None if v is None else "Yes" if v.casefold() in ("yes", "y", "true") else "No")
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

    # 5. Missing values.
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

    # 6. Flag, never change, extreme values.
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
        "fixes": sum(s["count"] for s in steps if s["action"] in ("labels", "numbers", "fill_text", "fill_numbers")) + rows_in - len(df),
        "completeness": round(1 - float(raw.map(lambda v: v is None or v != v or (isinstance(v, str) and v.strip().casefold() in NULL_TOKENS)).to_numpy().sum()) / cells, 4),
    }
    return df, report
