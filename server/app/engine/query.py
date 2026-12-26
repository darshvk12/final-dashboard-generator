"""Evaluate a chart request against the cleaned data, and write the same request as DAX."""
from __future__ import annotations

import calendar
import datetime as dt
import operator

import numpy as np
import pandas as pd

from . import shapes
from .charts import CATALOG, country_id, lat_lon, ohlc, raw_columns, start_end
from .situation import dated
from .model import _derived_values, TABLE, TIME_KINDS, all_fields, col_ref, column_measure, derived_dax, explode, field, follow, measure, measure_dax, split_list, year_column

GRAINS = {"day": ("%Y-%m-%d", "'Date'[Date]"), "week": ("%Y-%m-%d", "'Date'[Week Start]"), "quarter": ("", "'Date'[Year Quarter]"), "month": ("%Y-%m", "'Date'[Year Month]"), "year": ("%Y", "'Date'[Year]")}
# How many groups to split by before the rest become "Other". Five unless listed.
SPLIT = {"heatmap": 12, "matrix": 12, "sankey": 12, "network": 12, "chord": 8, "sunburst": 8, "tree": 6, "bump": 8, "slope": 8, "multiples": 9}
NO_OTHER = ("bump", "slope", "multiples")
WITH_OTHER = {"donut": 5, "pie": 5, "waffle": 5, "treemap": 24, "pareto": 15, "waterfall": 10}
AHEAD = {"day": 14, "week": 8, "quarter": 4, "month": 6, "year": 2}


COMPARE = {"<>": operator.ne, ">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le, "=": operator.eq}


class QueryError(ValueError):
    pass


def default_grain(model: dict) -> str:
    days = (model["span"] or {}).get("days", 0)
    return "day" if days <= 62 else "month" if days <= 365 * 6 else "year"


def _target(t) -> dict | None:
    if not isinstance(t, dict):
        return None
    try:
        v = float(t.get("value"))
    except (TypeError, ValueError):
        return None
    if not np.isfinite(v) or v <= 0 or v > 1e15:
        raise QueryError("A target must be a number above zero.")
    return {"value": v, "per": t.get("per") if t.get("per") in ("month", "year") else "all"}


def validate(model: dict, q: dict) -> dict:
    """Return a clean copy of an untrusted query, or raise QueryError."""
    ids = {m["id"] for m in model["measures"] if m["kind"] not in TIME_KINDS}
    for mid in {str(m) for m in q.get("measures") or []} - {m["id"] for m in model["measures"]}:
        try:
            ids.add(column_measure(model, mid)["id"])
        except KeyError:
            pass
    dims = {f["name"] for f in all_fields(model) if f["role"] == "dimension" or f.get("label")}
    kind = q.get("chart", "bar")
    if not isinstance(kind, str) or kind not in CATALOG:
        raise QueryError("Unknown chart type.")
    spec = CATALOG[kind]
    lo, hi = spec["n"]
    out = {"chart": kind, "measures": list(dict.fromkeys(str(m) for m in q.get("measures") or []))[:hi], "dimension": q.get("dimension") or None,
           "series": q.get("series") or None, "grain": q.get("grain") or None, "sort": "asc" if q.get("sort") == "asc" else "desc", "target": _target(q.get("target"))}
    if any(m not in ids for m in out["measures"]) or (lo and not out["measures"]):
        raise QueryError("Pick a measure that exists in this dataset.")
    if len(out["measures"]) < lo:
        raise QueryError(f"{spec['label']} needs {lo} different measures.")
    for k in ("dimension", "series"):
        if out[k] and out[k] not in dims:
            raise QueryError(f"'{out[k]}' can't be used to group this chart.")
    if q.get("date") in {f["name"] for f in model["fields"] if f["role"] == "date"} and q["date"] != model["date"]:
        out["date"] = q["date"]
    if out["grain"] and (out["grain"] not in GRAINS or not model["date"]):
        raise QueryError("This dataset has no date column for a time chart.")

    x = spec["x"]
    if x == "time":
        if kind == "yoy":
            out["grain"] = "month" if model["date"] else None
        elif kind == "calendar":
            out["grain"] = "day" if model["date"] else None
        if not out["grain"]:
            raise QueryError("This chart needs a date column and a time step.")
        out["dimension"] = None
    elif x == "any":
        if not (out["dimension"] or out["grain"]):
            raise QueryError("Choose a column to group by.")
        if out["grain"]:
            out["dimension"] = None
    elif x == "dim":
        if not out["dimension"]:
            raise QueryError("Choose a column to group by.")
        out["grain"] = None
    else:
        out["grain"] = None
        if x != "maybe":
            out["dimension"] = None
    if not spec["series"]:
        out["series"] = None
    elif not out["series"]:
        raise QueryError(f"{spec['label']} needs two groupings.")
    elif out["series"] == out["dimension"]:
        raise QueryError("Choose two different columns to group by.")

    ms = [measure(model, m) for m in out["measures"]]
    if kind == "stacked" and not ms[0]["additive"]:
        out["chart"] = "grouped"    # averages and ratios can't be stacked on top of each other
    if spec["needs"] in ("total", "sum") and not ms[0]["additive"]:
        raise QueryError(f"{spec['label']} needs a measure that adds up. {ms[0]['name']} doesn't.")
    if spec["needs"] == "same" and len({(m["format"]["style"], m["format"].get("symbol")) for m in ms}) > 1:
        raise QueryError(f"{spec['label']} needs two measures in the same unit.")
    if spec["rows"] and any(m["kind"] not in ("sum", "avg") for m in ms):
        raise QueryError(f"{spec['label']} needs {'two numeric columns' if lo == 2 else 'a numeric column'}.")
    if kind == "points" and not lat_lon(model):
        raise QueryError("A point map needs latitude and longitude columns.")
    if kind == "candlestick" and not ohlc(model):
        raise QueryError("Candlesticks need open, high, low and close columns.")
    if kind == "gantt" and not start_end(model):
        raise QueryError("A timeline needs a start date and an end date column.")
    try:
        out["top"] = max(1, min(int(q.get("top") or 10), 50))
    except (TypeError, ValueError):
        raise QueryError("'top' must be a number.") from None
    return out


def clean_filters(model: dict, f: dict | None) -> dict:
    f = f or {}
    dims = {x["name"] for x in all_fields(model) if x["role"] == "dimension" or x.get("label")}
    out: dict = {"values": {}, "exclude": {}, "where": [], "groups": [], "blank": [], "all": {}, "date": None, "from": None, "to": None}
    for part in ("values", "exclude"):
        for c, vals in (f.get(part) or {}).items():
            if c in dims and isinstance(vals, list) and vals:
                out[part][c] = [str(v) for v in vals[:200]]
    numeric = {x["name"] for x in all_fields(model) if x["type"] in ("integer", "number")}
    for w in (f.get("where") or [])[:10]:
        if isinstance(w, dict) and w.get("column") in numeric and w.get("op") in COMPARE:
            if w.get("other") in numeric:       # one column against another, such as revenue below spend
                out["where"].append({"column": w["column"], "op": w["op"], "other": w["other"]})
                continue
            try:
                out["where"].append({"column": w["column"], "op": w["op"], "value": float(w["value"])})
            except (KeyError, TypeError, ValueError):
                raise QueryError("A condition needs a number.") from None
    dates = {x["name"] for x in model["fields"] if x["role"] == "date"}
    if f.get("date") in dates and f["date"] != model["date"]:
        out["date"] = f["date"]
    for b in (f.get("blank") or [])[:5]:
        if isinstance(b, dict) and b.get("column") in dates | numeric:
            out["blank"].append({"column": b["column"], "is": bool(b.get("is"))})
    for c, vals in (f.get("all") or {}).items():
        if c in dims:
            out["all"][c] = [str(v) for v in vals][:20]
    pers = dims | {x["name"] for x in model["fields"] if x["role"] == "id"}
    for g in (f.get("groups") or [])[:5]:
        try:
            if g["per"] in pers and g["op"] in COMPARE:
                out["groups"].append({"per": g["per"], "measure": measure(model, str(g["measure"]))["id"], "op": g["op"], "value": float(g["value"])})
        except (KeyError, TypeError, ValueError):
            raise QueryError("That limit doesn't fit this dataset.") from None
    for k in ("from", "to"):
        if f.get(k) and (model["date"] or year_column(model)):
            try:
                out[k] = dt.date.fromisoformat(str(f[k])).isoformat()
            except ValueError:
                raise QueryError("Dates must look like 2024-01-31.") from None
    return out


def matches(df: pd.DataFrame, model: dict, column: str, vals: list[str]) -> pd.Series:
    """Rows with any of these values, looking inside cells that hold lists."""
    sep = field(model, column).get("list")
    if sep:
        want = set(vals)
        vals = [c for c in df[column].cat.categories if want & {c, *split_list(c, sep)}]
    return df[column].isin(vals)


def apply_filters(df: pd.DataFrame, model: dict, f: dict) -> pd.DataFrame:
    if moved := follow(model, f.get("date")):
        df = df.assign(**{x["name"]: _derived_values(df, x) for x in moved})
    for c, vals in f["values"].items():
        df = df[matches(df, model, c, vals)]
    for c, vals in f.get("exclude", {}).items():
        df = df[~matches(df, model, c, vals)]
    for w in f.get("where", []):
        left, right = (pd.to_numeric(df[w[k]] if pd.api.types.is_numeric_dtype(df[w[k]]) else df[w[k]].astype(str), errors="coerce") if k in w else w["value"] for k in ("column", "other"))
        keep = COMPARE[w["op"]](left, right).fillna(False) & left.notna()
        df = df[(keep & right.notna() if "other" in w else keep).to_numpy(dtype=bool)]
    for c, vals in f.get("all", {}).items():
        for v in vals:
            df = df[matches(df, model, c, [v])]
    for b in f.get("blank", []):
        df = df[df[b["column"]].isna() == b["is"]]
    model = dated(model, f.get("date"), df)
    if f["from"] and model["date"]:
        df = df[df[model["date"]] >= pd.Timestamp(f["from"])]
    if f["to"] and model["date"]:
        df = df[df[model["date"]] < pd.Timestamp(f["to"]) + pd.Timedelta(days=1)]
    if (f["from"] or f["to"]) and not model["date"]:
        y = pd.to_numeric(df[year_column(model)].astype(str), errors="coerce")
        df = df[(y >= int((f["from"] or "0000")[:4])) & (y <= int((f["to"] or "9999")[:4]))]
    for g in f.get("groups", []):       # limits on a whole order or customer, not on one row of it
        total = evaluate(df, model, g["measure"], [df[g["per"]]])
        df = df[df[g["per"]].isin(total.index[COMPARE[g["op"]](total, g["value"]).fillna(False)])]
    return df


def evaluate(df: pd.DataFrame, model: dict, mid: str, keys: list | None = None):
    """Value of a measure: a float (or None) without keys, a Series indexed by group with keys."""
    m = measure(model, mid)
    k = m["kind"]
    if k in ("diff", "ratio"):
        a, b = evaluate(df, model, m["num"], keys), evaluate(df, model, m["den"], keys)
        if keys is None:
            if k == "diff":
                return None if a is None and b is None else (a or 0) - (b or 0)
            return a / b if a is not None and b else None
        if k == "diff":
            return a.sub(b, fill_value=0)
        return a / b.where(b != 0)
    if keys is None:
        if k == "count":
            return float(len(df)) if len(df) else None
        if k == "product":
            v = (df[m["column"]] * df[m["column2"]]).sum(min_count=1)
        elif k == "distinct":
            v = df[m["column"]].nunique() or np.nan
        else:
            v = df[m["column"]].sum(min_count=1) if k == "sum" else df[m["column"]].agg({"avg": "mean"}.get(k, k))
        return None if pd.isna(v) else float(v)
    if k == "count":
        return df.groupby(keys, observed=True).size().astype(float)
    if k == "product":
        return (df[m["column"]] * df[m["column2"]]).groupby(keys, observed=True).sum(min_count=1)
    g = df[m["column"]].groupby(keys, observed=True)
    return g.nunique().astype(float) if k == "distinct" else g.sum(min_count=1) if k == "sum" else g.agg({"avg": "mean"}.get(k, k))


def time_key(df: pd.DataFrame, model: dict, grain: str) -> pd.Series:
    return _label(df[model["date"]], grain).rename("t")


def _label(d: pd.Series, grain: str) -> pd.Series:
    """The period each date falls in. Worked out once per day, as many rows share one."""
    codes, days = pd.factorize(d.dt.normalize())
    labels = _label_days(pd.Series(days), grain)
    return pd.Series(labels.array.take(codes, allow_fill=True), index=d.index, name=d.name)


def _label_days(d: pd.Series, grain: str) -> pd.Series:
    if grain == "quarter":
        return (d.dt.year.astype("Int64").astype(str) + "-Q" + d.dt.quarter.astype("Int64").astype(str)).where(d.notna())
    if grain == "week":         # weeks start on Monday and carry its date
        d = d - pd.to_timedelta(d.dt.dayofweek, unit="D")
    return d.dt.strftime(GRAINS[grain][0])


def _starts(label: str) -> pd.Timestamp:
    return pd.Timestamp(int(label[:4]), int(label[-1]) * 3 - 2, 1) if "Q" in label else pd.Timestamp(label)


def _periods(first: str, last: str, grain: str) -> list[str]:
    freq = {"day": "D", "week": "7D", "month": "MS", "quarter": "QS", "year": "YS"}[grain]
    return list(_label(pd.Series(pd.date_range(_starts(first), _starts(last), freq=freq)), grain))


def full_months(df: pd.DataFrame, model: dict) -> list[str]:
    """Months fully covered by the data, so a half-finished month is never compared to a whole one."""
    d = df[model["date"]].dropna()
    if d.empty:
        return []
    months = _periods(d.min().strftime("%Y-%m"), d.max().strftime("%Y-%m"), "month")
    if (d.dt.day == 1).all() or d.dt.is_month_end.all():
        return months
    lo, hi = d.min(), d.max()
    if hi.day < calendar.monthrange(hi.year, hi.month)[1] - 2:
        months = months[:-1]
    if lo.day > 3:
        months = months[1:]
    return months


def _sort_dimension(s: pd.Series, f: dict, q: dict) -> pd.Series:
    if f.get("order"):
        return s.sort_index(key=lambda i: [f["order"].get(str(x), 99) for x in i])
    if f.get("ordinal"):
        return s.sort_index(key=lambda i: pd.to_numeric(pd.Index([str(x) for x in i]), errors="coerce"))
    return s.sort_values(ascending=q["sort"] == "asc", kind="stable")


_num = shapes.num


def _target_state(df: pd.DataFrame, model: dict, q: dict, m: dict) -> dict:
    """The part of the data a target is about: everything in view, the latest full month, or the latest year."""
    t, period = q["target"], None
    if t["per"] != "all" and model["date"] and len(df):
        if t["per"] == "month":
            months = full_months(df, model)
            period = months[-1] if months else None
        else:
            last = df[model["date"]].max()
            period = None if pd.isna(last) else str(last.year)
        if period:
            df = df[time_key(df, model, t["per"]) == period]
    v = _num(evaluate(df, model, m["id"]))
    return {**t, "actual": v, "period": period, "share": None if v is None else _num(v / t["value"]), "lower_is_better": m["lower_is_better"]}


def _run_raw(df: pd.DataFrame, model: dict, q: dict, base: dict) -> dict:
    """Charts drawn from the columns themselves."""
    k = q["chart"]
    cols = raw_columns(model, q)
    if k == "correlation":
        if len(cols) < 2:
            raise QueryError("This needs at least two number columns.")
        c = df[cols].corr(min_periods=10)
        base["series"] = [{"key": f"s{i}", "name": n} for i, n in enumerate(cols)]
        base["measures"] = [{"key": "m0", "id": "", "name": "Correlation", "format": {"style": "number", "decimals": 2}}]
        base["rows"] = [{"label": a, **{f"s{i}": _num(c.at[a, b]) for i, b in enumerate(cols)}} for a in cols]
        return base
    if k == "points":
        pts = df[cols].dropna()
        pts = pts[pts[cols[0]].between(-90, 90) & pts[cols[1]].between(-180, 180)]
        if len(pts) > 1500:
            base["note"] = f"Showing a random 1,500 of {len(pts):,} rows."
            pts = pts.sample(1500, random_state=1)
        plain = {"style": "number", "decimals": 4}
        base["measures"] = [{"key": f"m{i}", "id": "", "name": c, "format": plain} for i, c in enumerate(cols)]
        base["rows"] = [{"m0": _num(a), "m1": _num(b)} for a, b in pts.itertuples(index=False)]
        return base
    if k == "candlestick":
        date, o, h, lo, c = cols
        d = df[cols].dropna().sort_values(date, kind="stable")
        g = d.groupby(time_key(d, model, q["grain"]))
        t = g.agg(**{"m0": (o, "first"), "m1": (h, "max"), "m2": (lo, "min"), "m3": (c, "last")})
        if len(t) > 250:
            base["note"] = f"The latest 250 of {len(t):,} periods."
            t = t.tail(250)
        fmt = next(m["format"] for m in model["measures"] if m.get("column") == o)
        base["measures"] = [{"key": f"m{i}", "id": "", "name": n, "format": fmt} for i, n in enumerate(("Open", "High", "Low", "Close"))]
        base["rows"] = [{"label": i, **{x: _num(v) for x, v in r.items()}} for i, r in t.iterrows()]
        return base
    by, a, b = cols     # gantt
    d = df[cols].dropna()
    t = d.groupby(by, observed=True).agg(start=(a, "min"), end=(b, "max"))
    t = t[t["end"] >= t["start"]].sort_values("start")
    if len(t) > 30:
        base["note"] = f"The first 30 of {len(t):,}, by start date."
        t = t.head(30)
    day = {"style": "date"}
    base["measures"] = [{"key": "start", "id": "", "name": a, "format": day}, {"key": "end", "id": "", "name": b, "format": day}]
    base["rows"] = [{"label": str(i), "start": r["start"].strftime("%Y-%m-%d"), "end": r["end"].strftime("%Y-%m-%d")} for i, r in t.iterrows()]
    return base


def _run_split(df: pd.DataFrame, model: dict, q: dict, base: dict, key: pd.Series, order: list | None) -> dict:
    """One value for each pair of groups."""
    m, k = measure(model, q["measures"][0]), q["chart"]
    limit = SPLIT.get(k, 5)
    sf = field(model, q["series"])
    tot = evaluate(df, model, m["id"], [df[q["series"]]]).sort_values(ascending=False)
    keep = [str(x) for x in tot.index[:limit]]
    if sf.get("ordinal"):
        keep = [str(x) for x in _sort_dimension(tot[[x in keep for x in tot.index.astype(str)]], sf, q).index]
    rest = [x for x in tot.index.astype(str) if x not in keep]
    notes = []
    ser = df[q["series"]].astype(str)
    if rest and m["additive"] and k not in NO_OTHER:
        ser = ser.where(ser.isin(keep), "Other")
        keep = keep + ["Other"]
    elif rest:
        notes.append(f"Top {limit} of {len(tot):,} {q['series']} values.")
    table = evaluate(df, model, m["id"], [key.astype(str).rename("k"), ser.rename("s")]).unstack("s")
    if order is None:
        totals = evaluate(df, model, m["id"], [key.astype(str).rename("k")])
        everything = _sort_dimension(totals, field(model, q["dimension"]), q).index
        order = [str(x) for x in everything[: q["top"]]]
        if len(everything) > len(order):
            notes.append(f"{'Bottom' if q['sort'] == 'asc' else 'Top'} {len(order)} of {len(everything):,} {q['dimension']} values.")
    table = table.reindex(index=order, columns=keep)
    if CATALOG[k]["needs"] == "total" and (table < 0).any().any():
        raise QueryError(f"{m['name']} has negative values, which {CATALOG[k]['label'].lower()} can't show. Use a heatmap or clustered columns.")
    if k == "bump":
        table = (table.fillna(0) if m["additive"] else table).rank(axis=1, ascending=False, method="first")
        base["measures"][0].update(name=f"Rank by {m['name']}", format={"style": "number", "decimals": 0})
    if k == "slope":
        whole = [t for t in order if t in full_months(df, model)] if q["grain"] == "month" else order
        whole = whole if len(whole) > 1 else order
        table = table.loc[[whole[0], whole[-1]] if len(whole) > 1 else whole]
    base["series"] = [{"key": f"s{i}", "name": n} for i, n in enumerate(keep)]
    base["rows"] = [{"label": t, **{f"s{i}": _num(v) for i, v in enumerate(row)}} for t, row in zip(table.index, table.to_numpy())]
    base["note"] = " ".join(notes) or None
    return base


def _run_time(df: pd.DataFrame, model: dict, q: dict, base: dict, s: pd.Series) -> dict | None:
    """Charts that work out something more from one measure over time. s holds every period, in order."""
    m, k = measure(model, q["measures"][0]), q["chart"]
    if k == "cumulative":
        s = s.fillna(0).cumsum()
    elif k == "yoy":
        years = sorted({t[:4] for t in s.index})[-5:]
        names = [calendar.month_abbr[i] for i in range(1, 13)]
        base["series"] = [{"key": f"s{i}", "name": y} for i, y in enumerate(years)]
        base["rows"] = [{"label": n, **{f"s{i}": _num(s.get(f"{y}-{j:02d}")) for i, y in enumerate(years)}} for j, n in enumerate(names, 1)]
        return base
    elif k == "calendar" and len(s) > 731:
        base["note"] = "The latest two years."
        s = s.tail(731)
    elif k == "waterfall":
        whole = [t for t in s.index if t in full_months(df, model)] if q["grain"] == "month" else list(s.index)
        s = s.reindex(whole).fillna(0)
        if len(s) < 2:
            raise QueryError("There aren't two full periods to compare yet.")
        s = s.tail(13)
        steps = s.diff()
        base["rows"] = [{"label": s.index[0], "m0": _num(s.iloc[0]), "kind": "total"}, *({"label": t, "m0": _num(v), "kind": "step"} for t, v in steps.iloc[1:].items()),
                        {"label": f"{s.index[-1]} total", "m0": _num(s.iloc[-1]), "kind": "total"}]
        return base
    elif k == "forecast":
        last = df[model["date"]].max()
        part = (q["grain"] == "month" and s.index[-1] not in full_months(df, model)) or (q["grain"] == "year" and (last.month, last.day) < (12, 28))
        if q["grain"] in ("week", "quarter"):
            ends = _starts(s.index[-1]) + (pd.Timedelta(days=6) if q["grain"] == "week" else pd.offsets.QuarterEnd(0))
            part = last < ends - pd.Timedelta(days=1 if q["grain"] == "week" else 3)
        used = s.iloc[:-1] if part else s
        used = used.dropna()
        if len(used) < 6:
            raise QueryError(f"A forecast needs at least 6 full {q['grain']}s of data.")
        n = AHEAD[q["grain"]]
        mid, half = shapes.forecast(used, n, {"month": 12, "day": 7, "quarter": 4, "week": 52}.get(q["grain"]))
        floor = 0 if (used >= 0).all() else -np.inf
        step = {"months": 3 * n} if q["grain"] == "quarter" else {q["grain"] + "s": n}
        until = _label(pd.Series([_starts(used.index[-1]) + pd.DateOffset(**step)]), q["grain"]).iloc[0]
        ahead = _periods(used.index[-1], until, q["grain"])[1:]
        meta = base["measures"][0]
        base["measures"] = [meta, *({"key": x, "id": meta["id"], "name": nm, "format": meta["format"]} for x, nm in (("f", "Forecast"), ("lo", "Likely low"), ("hi", "Likely high")))]
        base["rows"] = [{"label": t, "m0": _num(v), "f": None, "lo": None, "hi": None} for t, v in used.items()]
        base["rows"][-1].update(f=base["rows"][-1]["m0"], lo=base["rows"][-1]["m0"], hi=base["rows"][-1]["m0"])
        base["rows"] += [{"label": t, "m0": None, "f": _num(max(floor, a)), "lo": _num(max(floor, a - h)), "hi": _num(max(floor, a + h))} for t, a, h in zip(ahead, mid, half)]
        base["note"] = "An estimate that assumes recent patterns continue. The shaded range is where about 8 in 10 results should land." + (f" The unfinished {q['grain']} is left out." if part else "")
        return base
    else:
        return None
    base["rows"] = [{"label": t, "m0": _num(v)} for t, v in s.items()]
    return base


def run(df: pd.DataFrame, model: dict, q: dict) -> dict:
    """df is the prepared, filtered frame; q has been through validate()."""
    model = dated(model, q.get("date"), df)
    lists = [c for c in (q["dimension"], q["series"]) if c and field(model, c).get("list")]
    for c in lists:
        df = explode(df, model, c)
    out = _run(df, model, q)
    if lists:
        note = f"A row with several {' and '.join(lists)} values counts under each of them, so the parts add up to more than the total."
        out["note"] = f"{out['note']} {note}" if out.get("note") else note
    return out


def _run(df: pd.DataFrame, model: dict, q: dict) -> dict:
    """df is the prepared, filtered frame; q has been through validate()."""
    ms = [measure(model, i) for i in q["measures"]]
    meta = [{"key": f"m{i}", "id": m["id"], "name": m["name"], "format": m["format"]} for i, m in enumerate(ms)]
    base = {"measures": meta, "rows": [], "note": None}
    first = ms[0] if ms else None
    if CATALOG[q["chart"]]["n"][1] == 0:
        return _run_raw(df, model, q, base)
    if q["chart"] in ("kpi", "gauge"):
        out = {**base, "value": _num(evaluate(df, model, first["id"])), "delta": None, "spark": []}
        if out["value"] is None and first["kind"] in ("count", "distinct"):
            out["value"] = 0.0      # none is an answer
        if model["date"] and len(df):
            months = full_months(df, model)
            if len(months) >= 2:
                s = evaluate(df, model, first["id"], [time_key(df, model, "month")])
                s = s.reindex(months, fill_value=0 if first["additive"] else np.nan)
                out["spark"] = [{"t": t, "v": _num(v)} for t, v in s.tail(12).items()]
                a, b = s.iloc[-1], s.iloc[-2]
                if pd.notna(a) and pd.notna(b):
                    d = {"current": months[-1], "previous": months[-2], "lower_is_better": first["lower_is_better"]}
                    if first["format"]["style"] == "percent":
                        out["delta"] = {**d, "points": _num((a - b) * 100)}
                    elif b != 0:
                        out["delta"] = {**d, "change": _num((a - b) / abs(b))}
        if q["target"]:
            out["target"] = _target_state(df, model, q, first)
        elif q["chart"] == "gauge" and first["format"]["style"] != "percent":
            raise QueryError("Set a target to use a gauge.")
        return out

    if q["chart"] in ("boxplot", "violin", "strip"):
        base["rows"], base["note"] = shapes.spread(df, first["column"], q["dimension"], q["chart"], q["top"])
        return base
    if CATALOG[q["chart"]]["rows"]:
        cols = [m["column"] for m in ms]
        pts = df[list(dict.fromkeys(cols))].dropna()
        if q["chart"] == "histogram":
            v = pts[cols[0]]
            if len(v):
                counts, edges = np.histogram(v, bins=min(20, max(5, int(np.sqrt(len(v))))))
                base["rows"] = [{"label": f"{edges[i]:,.6g} to {edges[i + 1]:,.6g}", "m0": int(n)} for i, n in enumerate(counts)]
            base["measures"] = [{"key": "m0", "id": "rows", "name": "Rows", "format": {"style": "number", "decimals": 0}}]
            return base
        if q["chart"] == "density":
            v = pts[cols[0]].to_numpy()
            if len(v) > 1:
                lo, hi = np.percentile(v, [1, 99])
                grid = np.linspace(lo, hi, 80) if hi > lo else np.array([lo - 0.5, lo, lo + 0.5])
                base["rows"] = [{"label": f"{x:,.6g}", "x": _num(x), "m0": _num(y)} for x, y in zip(grid, shapes.density(v, grid))]
            base["axis"] = first["format"]
            base["measures"] = [{"key": "m0", "id": "", "name": "Density", "format": {"style": "number", "decimals": 4}}]
            return base
        if q["chart"] == "hexbin":
            if len(pts):
                base["grid"] = shapes.grid2d(pts[cols[0]].to_numpy(), pts[cols[-1]].to_numpy())
                g = base["grid"]
                base["rows"] = [{"m0": g["x"][i], "m1": g["y"][j], "n": n} for i, j, n in g["cells"]]
                base["measures"] = [*meta, {"key": "n", "id": "", "name": "Rows", "format": {"style": "number", "decimals": 0}}]
            return base
        if len(pts) > 600:
            base["note"] = f"Showing a random 600 of {len(pts):,} rows."
            pts = pts.sample(600, random_state=1)
        base["rows"] = [{"m0": _num(a), "m1": _num(b)} for a, b in zip(pts[cols[0]], pts[cols[-1]])]
        return base

    if df.empty:
        return base
    if q["grain"]:
        df = df[df[model["date"]].notna()]
        if df.empty:
            return base
        key = time_key(df, model, q["grain"])
        order = _periods(key.min(), key.max(), q["grain"])
        if len(order) > 1500:
            raise QueryError("That time range has too many points. Use months or years.")
    else:
        key = df[q["dimension"]]
        order = None

    if q["series"]:
        return _run_split(df, model, q, base, key, order)

    vals = {f"m{i}": evaluate(df, model, m["id"], [key]) for i, m in enumerate(ms)}
    s0 = vals["m0"]
    if order is not None:
        idx = order
        fill = lambda m: 0.0 if m["additive"] or m["kind"] == "distinct" else np.nan  # noqa: E731
        vals = {k: v.reindex(idx).fillna(fill(ms[i])) if fill(ms[i]) == 0 else v.reindex(idx) for i, (k, v) in enumerate(vals.items())}
        special = _run_time(df, model, q, base, vals["m0"])
        if special:
            return special
        if q["target"] and q["grain"] == q["target"]["per"]:
            base["target"] = {"value": q["target"]["value"]}
    else:
        f = field(model, q["dimension"])
        s0 = _sort_dimension(s0.dropna(), f, q)
        k, total = q["chart"], len(s0)
        if CATALOG[k]["needs"] == "total" and (s0 < 0).any():
            raise QueryError(f"{first['name']} has negative values, which {CATALOG[k]['label'].lower()} can't show. Use bars for this measure.")
        if k == "map":
            ids = {str(i): country_id(i) for i in s0.index}
            base["rows"] = [{"label": str(i), "geo": ids[str(i)], "m0": _num(v)} for i, v in s0.items() if ids[str(i)]]
            missed = [i for i, c in ids.items() if not c and i not in ("(blank)",)]
            if not base["rows"]:
                raise QueryError(f"No country names were recognised in {q['dimension']}.")
            base["note"] = f"Not on the map: {', '.join(missed[:5])}{' and more' if len(missed) > 5 else ''}." if missed else None
            return base
        shown = 30 if f.get("ordinal") and k not in WITH_OTHER else q["top"]
        if k in WITH_OTHER:
            shown = max(shown, WITH_OTHER[k]) if k == "treemap" else min(shown, WITH_OTHER[k])
        if f.get("ordinal") and total > shown:      # the largest ones, still in their own order
            best = set(s0.sort_values(ascending=q["sort"] == "asc", kind="stable").index[:shown])
            s0 = s0[[i in best for i in s0.index]]
        idx = list(s0.index)[:shown]
        rows = [{"label": str(i), **{x: _num(v.get(i)) for x, v in vals.items()}} for i in idx]
        if total > shown and k in WITH_OTHER:
            rows.append({"label": "Other", "m0": _num(s0.iloc[shown:].sum())})
        elif total > shown:
            base["note"] = f"{'Bottom' if q['sort'] == 'asc' else 'Top'} {shown} of {total:,}."
        if k == "pareto":
            run_, all_ = 0.0, sum(r["m0"] for r in rows) or 1
            for r in rows:
                run_ += r["m0"]
                r["c"] = _num(run_ / all_)
            base["measures"].append({"key": "c", "id": "", "name": "Running share", "format": {"style": "percent", "decimals": 1}})
        if k == "waterfall":
            rows = [{**r, "kind": "step"} for r in rows] + [{"label": "Total", "m0": _num(s0.sum()), "kind": "total"}]
        base["rows"] = rows
        return base
    base["rows"] = [{"label": str(i), **{k: _num(v.get(i)) for k, v in vals.items()}} for i in idx]
    return base


def _dax_text(v: str) -> str:
    return '"' + v.replace('"', '""') + '"'


def query_dax(model: dict, q: dict, filters: dict | None = None) -> str:
    """The request as a query for Power BI's DAX query view."""
    f = filters or {}
    have = {m["id"] for m in model["measures"]}
    ids = [*q["measures"], *(g["measure"] for g in f.get("groups", []))]
    extra = [measure(model, i) for i in dict.fromkeys(ids) if i not in have]
    for m in list(extra):       # a ratio or difference of two measures needs both
        extra = [measure(model, m[k]) for k in ("num", "den") if m["kind"] in ("ratio", "diff") and m[k] not in have and m[k] not in {e["id"] for e in extra}] + extra
    made = {x["name"]: x for x in [*model.get("derived", []), *follow(model, q.get("date") or f.get("date"))]}
    named = [q["dimension"], q["series"], *f.get("values", {}), *f.get("exclude", {}), *(w[k] for w in f.get("where", []) for k in ("column", "other") if k in w), *(m.get("column") for m in extra)]
    define = "".join(f"    COLUMN '{TABLE}'[{c}] = {derived_dax(made[c])}\n" for c in dict.fromkeys(named) if c in made)
    define += "".join(f"    MEASURE '{TABLE}'[{m['name']}] = {measure_dax(model, m)}\n" for m in extra)
    body = _evaluate_dax(model, q, filters)
    other = q.get("date") or f.get("date")
    if other:       # the Date table follows the main date, so another date gets its own columns
        d = col_ref(other)
        for made_, dax in (("Year Month", f'FORMAT ( {d}, "yyyy-mm", "en-US" )'), ("Year Quarter", f'YEAR ( {d} ) & "-Q" & QUARTER ( {d} )'), ("Week Start", f"INT ( {d} ) - WEEKDAY ( {d}, 2 ) + 1"), ("Year", f"YEAR ( {d} )")):
            if f"'Date'[{made_}]" in body:
                body = body.replace(f"'Date'[{made_}]", f"'{TABLE}'[{made_} of {other}]")
                define += f"    COLUMN '{TABLE}'[{made_} of {other}] = {dax}\n"
        body = body.replace("'Date'[Date]", d)
    return (f"DEFINE\n{define}" if define else "") + body


def _list_test(model: dict, column: str, item: str) -> str:
    """Whether a cell holding a list contains an item, matching whole items only."""
    sep, c = field(model, column)["list"], col_ref(column)
    tidy = f'SUBSTITUTE ( SUBSTITUTE ( {c}, " {sep}", "{sep}" ), "{sep} ", "{sep}" )'
    return f'CONTAINSSTRINGEXACT ( "{sep}" & {tidy} & "{sep}", "{sep}" & {item} & "{sep}" )'


def _evaluate_dax(model: dict, q: dict, filters: dict | None) -> str:
    ms = [measure(model, i) for i in q["measures"]]
    cond = []
    for part in ("values", "exclude"):
        for c, vals in (filters or {}).get(part, {}).items():
            if field(model, c).get("list"):
                test = " || ".join(_list_test(model, c, _dax_text(v)) for v in vals)
                cond.append(f"FILTER ( ALL ( {col_ref(c)} ), {test if part == 'values' else f'NOT ( {test} )'} )")
                continue
            is_num = field(model, c)["type"] in ("integer", "number")
            items = ", ".join(("BLANK ()" if v == "(blank)" else v if is_num else _dax_text(v)) for v in vals)
            cond.append(f"TREATAS ( {{ {items} }}, {col_ref(c)} )" if part == "values" else f"FILTER ( ALL ( {col_ref(c)} ), NOT {col_ref(c)} IN {{ {items} }} )")
    for w in (filters or {}).get("where", []):
        c = col_ref(w["column"])
        if "other" in w:
            o = col_ref(w["other"])
            cond.append(f"FILTER ( ALL ( {c}, {o} ), NOT ISBLANK ( {c} ) && NOT ISBLANK ( {o} ) && {c} {w['op']} {o} )")
            continue
        blank = f"NOT ISBLANK ( {c} ) && " if w["op"] != ">" else ""      # Power BI treats an empty cell as 0
        cond.append(f"FILTER ( ALL ( {c} ), {blank}{c} {w['op']} {w['value']:.15g} )")
    for b in (filters or {}).get("blank", []):
        c = col_ref(b["column"])
        cond.append(f"FILTER ( ALL ( {c} ), {'' if b['is'] else 'NOT '}ISBLANK ( {c} ) )")
    for c, vals in (filters or {}).get("all", {}).items():
        cond.append(f"FILTER ( ALL ( {col_ref(c)} ), {' && '.join(_list_test(model, c, _dax_text(v)) for v in vals)} )")
    lo, hi = (filters or {}).get("from"), (filters or {}).get("to")
    if (lo or hi) and not model["date"]:
        c = col_ref(year_column(model))
        cond.append(f"FILTER ( ALL ( {c} ), {' && '.join(t for t in (lo and f'{c} >= {int(lo[:4])}', hi and f'{c} <= {int(hi[:4])}') if t)} )")
    elif lo or hi:
        d = lambda x: "DATE ( {}, {}, {} )".format(*(int(p) for p in x.split("-")))  # noqa: E731
        test = " && ".join(t for t in (lo and f"'Date'[Date] >= {d(lo)}", hi and f"'Date'[Date] <= {d(hi)}") if t)
        cond.append(f"FILTER ( ALL ( 'Date'[Date] ), {test} )")
    limits = [f"FILTER ( VALUES ( {col_ref(g['per'])} ), [{measure(model, g['measure'])['name']}] {g['op']} {g['value']:.15g} )" for g in (filters or {}).get("groups", [])]
    if not limits:
        return _shape_dax(model, q, ms, cond)
    # The limit is worked out inside the other filters, on each group's whole total.
    head, _, tail = _shape_dax(model, q, ms, []).partition("\nORDER BY")
    table = f"CALCULATETABLE ( {head.removeprefix('EVALUATE').strip()}, {', '.join(limits)} )"
    return "EVALUATE\n" + (f"CALCULATETABLE ( {table}, {', '.join(cond)} )" if cond else table) + (f"\nORDER BY{tail}" if tail else "")


def _list_dax(model: dict, q: dict, ms: list[dict], cond: list[str], column: str) -> str:
    """Groups by the items inside a list column. Power BI has no list type, so each cell is split first."""
    sep, c = field(model, column)["list"], col_ref(column)
    items = (f"DISTINCT ( SELECTCOLUMNS ( GENERATE ( FILTER ( VALUES ( {c} ), NOT ISBLANK ( {c} ) ), VAR Cell = SUBSTITUTE ( {c}, \"{sep}\", \"|\" ) "
             f"RETURN ADDCOLUMNS ( GENERATESERIES ( 1, PATHLENGTH ( Cell ) ), \"@Item\", TRIM ( PATHITEM ( Cell, [Value] ) ) ) ), \"Item\", [@Item] ) )")
    other = [GRAINS[q["grain"]][1]] if q["grain"] else [col_ref(x) for x in (q["dimension"], q["series"]) if x and x != column]
    rows = f"CROSSJOIN ( {items}, VALUES ( {other[0]} ) )" if other else items
    pairs = ", ".join(f'"@{m["name"]}", VAR Wanted = [Item] RETURN CALCULATE ( [{m["name"]}], FILTER ( VALUES ( {c} ), {_list_test(model, column, "Wanted")} ) )' for m in ms)
    table = f"ADDCOLUMNS ( {rows}, {pairs} )"
    table = f"CALCULATETABLE ( {table}, {', '.join(cond)} )" if cond else table
    if other:
        return f"EVALUATE\n{table}\nORDER BY [Item]"
    return f"EVALUATE\nTOPN ( {q['top']}, {table}, [@{ms[0]['name']}], {q['sort'].upper()} )\nORDER BY [@{ms[0]['name']}] {q['sort'].upper()}"


def _shape_dax(model: dict, q: dict, ms: list[dict], cond: list[str]) -> str:
    spec = CATALOG[q["chart"]]
    if spec["rows"] or spec["n"][1] == 0:
        cols = raw_columns(model, q)
        inner = f"SELECTCOLUMNS ( '{TABLE}', " + ", ".join(f'"{c}", {col_ref(c)}' for c in cols) + " )"
        return "EVALUATE\n" + (f"CALCULATETABLE ( {inner}, {', '.join(cond)} )" if cond else inner)
    pairs = [f'"@{m["name"]}", [{m["name"]}]' for m in ms]
    split = [c for c in (q["dimension"], q["series"]) if c and field(model, c).get("list")]
    if split and q["chart"] not in ("kpi", "gauge"):
        return _list_dax(model, q, ms, cond, split[0])
    groups = ([GRAINS[q["grain"]][1]] if q["grain"] else [col_ref(q["dimension"])] if q["dimension"] else []) + ([col_ref(q["series"])] if q["series"] else [])
    if q["chart"] in ("kpi", "gauge") or not groups:
        row = f"ROW ( {', '.join(pairs)} )"
        return "EVALUATE\n" + (f"CALCULATETABLE ( {row}, {', '.join(cond)} )" if cond else row)
    body = "SUMMARIZECOLUMNS (\n    " + ",\n    ".join(groups + cond + pairs) + "\n)"
    ordered = q["grain"] or field(model, q["dimension"]).get("ordinal")
    if ordered or q["series"]:
        return f"EVALUATE\n{body}\nORDER BY {', '.join(groups)}"
    if q["chart"] in ("map", "waterfall", "pareto"):    # these use every group, not only the largest
        return f"EVALUATE\n{body}\nORDER BY [@{ms[0]['name']}] {q['sort'].upper()}"
    way = q["sort"].upper()
    inner = body.replace("\n", "\n    ")
    return f"EVALUATE\nTOPN (\n    {q['top']},\n    {inner},\n    [@{ms[0]['name']}], {way}\n)\nORDER BY [@{ms[0]['name']}] {way}"
