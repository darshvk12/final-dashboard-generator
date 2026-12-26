"""Work out what each column means, and build one set of measures from that.

Each measure is a small definition. `query.py` evaluates it with pandas and `measure_dax`
writes it as DAX, so the web dashboard and Power BI use the same formula.
"""
from __future__ import annotations

import re
from functools import lru_cache

import numpy as np
import pandas as pd

from .cleaning import looks_like_id

TABLE = "Data"
DATE_KEY = "DateKey"

_AVG = re.compile(r"\b(price|rate|ratio|percent|pct|percentage|score|rating|age|avg|average|mean|temperature|temp|humidity|height|weight|bmi|margin|discount|tenure|duration|speed|index|grade|gpa|satisfaction|unit cost|cost per|per unit|salary|experience)\b|%", re.I)
_REVENUE = re.compile(r"\b(revenue|sales|turnover|gmv|net amount|total amount|order value|order total|line total|amount|income|billing|total price|total)\b", re.I)
_PROFIT = re.compile(r"\b(profit|net income|earnings)\b", re.I)
_COST = re.compile(r"\b(cost|costs|cogs|expense|expenses|expenditure|spend)\b", re.I)
_QTY = re.compile(r"\b(quantity|qty|units|unit sold|units sold|pieces|volume)\b", re.I)
_PRICE = re.compile(r"\b(unit price|price|rate per unit|selling price|mrp)\b", re.I)
_ORDER = re.compile(r"\b(order|invoice|transaction|booking|bill|ticket|receipt)\b", re.I)
_LOWER_BETTER = re.compile(r"\b(cost|costs|cogs|expense|expenses|spend|return|returns|refund|refunds|churn|defect|defects|complaint|complaints|delay|error|errors|cancel\w*|downtime|discount|attrition)\b", re.I)
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def words(name: str) -> str:
    """'unitPrice' / 'unit_price' -> 'unit price', so the name patterns above can match."""
    return re.sub(r"[_\-./]+", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", name)).strip()


def _rank_in(values, names) -> dict | None:
    ranks = {}
    for v in values:
        k = str(v).lower().strip(".")
        hit = next((i for i, n in enumerate(names) if k == n or (len(k) >= 3 and n.startswith(k))), None)
        if hit is None:
            return None
        ranks[str(v)] = hit
    return ranks


def describe_fields(df: pd.DataFrame, types: dict, formats: dict) -> list[dict]:
    fields = []
    n = max(1, len(df))
    for i, c in enumerate(df.columns):
        t, s, w = types[c], df[c].dropna(), words(c)
        distinct = int(s.nunique())
        f = {"name": c, "type": t, "distinct": distinct, "missing": int(df[c].isna().sum()), **formats.get(c, {})}
        if t == "date":
            f["role"] = "date"
            f["has_time"] = bool(len(s)) and bool((s.dt.normalize() != s).any())
        elif t in ("integer", "number"):
            lo, hi = (float(s.min()), float(s.max())) if len(s) else (0.0, 0.0)
            sequential = t == "integer" and i == 0 and distinct == len(s) and n > 5 and hi - lo + 1 <= 1.05 * n
            if looks_like_id(c) or sequential:
                f["role"] = "id"
            elif re.search(r"\b(lat|latitude|lon|lng|long|longitude)\b", w, re.I):
                f["role"] = "ignore"
            elif t == "integer" and ((re.search(r"\b(year|yr|fy)\b", w, re.I) and 1900 <= lo and hi <= 2100)
                                     or (re.search(r"\b(month|quarter|week|weekday|hour|day of week)\b", w, re.I) and 0 <= lo and hi <= 53)):
                f.update(role="dimension", ordinal=True)
            elif distinct == 2 and set(s.astype(float).unique()) == {0.0, 1.0}:
                f.update(role="measure", agg="avg", flag=True)
            else:
                f.update(role="measure", agg="avg" if f.get("percent") or _AVG.search(w) else "sum")
        else:
            sep = None if looks_like_id(c) or len(s) < 6 else _list_separator(s)
            if looks_like_id(c):
                f["role"] = "id"
            elif sep:
                f.update(role="dimension", list=sep, distinct=int(s.astype(str).str.split(sep).explode().str.strip().nunique()))
            elif distinct > 50 and distinct / n > 0.9 or (len(s) and s.str.len().mean() > 60):
                f["role"] = "text"
                if len(s) and s.str.len().mean() <= 60:
                    f["label"] = True       # names and titles: a question can ask for the top ones
            else:
                f["role"] = "dimension"
                order = _rank_in(s.unique()[:20], _MONTHS) if 2 < distinct <= 12 else None
                order = order or (_rank_in(s.unique()[:20], _WEEKDAYS) if 2 < distinct <= 7 else None)
                if order:
                    f.update(ordinal=True, order=order)
        fields.append(f)
    return fields


def split_list(cell: str, sep: str) -> list[str]:
    """The items of a cell such as "Comedy, Drama"."""
    return list(dict.fromkeys(p for p in (x.strip() for x in str(cell).split(sep)) if p)) or ["(blank)"]


def _list_separator(s: pd.Series) -> str | None:
    """The separator when cells hold lists of repeating items, as in a genre of "Comedy, Drama"."""
    v = s.astype(str)
    for sep in ("|", ";", ","):
        has = v.str.contains(sep, regex=False)
        if has.mean() < 0.02 or has.sum() < 3:
            continue
        parts = v.str.split(sep).map(lambda p: [x.strip() for x in p if x.strip()])
        first, later = parts.str[0].dropna(), parts.str[1:].explode().dropna()
        if later.empty or parts.explode().str.len().mean() > 30 or later.str.contains(r"\d").mean() > 0.2:
            continue
        # In a list, what comes second also comes first somewhere else. In "Austin, TX" or "Chair, Black" it doesn't.
        lead, rest = first.value_counts(), later.value_counts()
        either = rest[lead.reindex(rest.index).fillna(0) >= 0.05 * rest]
        if either.sum() / len(later) >= 0.3 and len(first) + len(later) >= 1.3 * parts.explode().nunique():
            return sep
    return None


def _fmt(field: dict | None, ratio=False, average=False) -> dict:
    if ratio or (field and (field.get("percent") or field.get("flag"))):
        return {"style": "percent", "decimals": 1}
    out = {"style": "number", "decimals": 2 if average else 0}
    if field and field.get("currency"):
        out.update(style="currency", symbol=field["currency"])
    return out


def format_string(fmt: dict) -> str:
    dec = "." + "0" * fmt["decimals"] if fmt["decimals"] else ""
    if fmt["style"] == "percent":
        return f"0{dec}%"
    prefix = f"\\{fmt['symbol']}" if fmt["style"] == "currency" else ""
    return f"{prefix}#,0{dec}"


def build_model(df: pd.DataFrame, types: dict, formats: dict) -> dict:
    fields = describe_fields(df, types, formats)
    # When the file uses one currency, money columns without the symbol are in it too.
    for f in fields:       # "Monthly Price (USD)"
        if f["role"] == "measure" and not f.get("currency") and (code := re.search(r"\b(USD|EUR|GBP|INR)\b", f["name"])):
            f["currency"] = {"USD": "$", "EUR": "\u20ac", "GBP": "\u00a3", "INR": "\u20b9"}[code[1]]
    symbols = {f["currency"] for f in fields if f.get("currency")}
    if len(symbols) == 1:
        for f in fields:
            w = words(f["name"])
            if (f["role"] == "measure" and not f.get("percent") and not f.get("flag") and not _QTY.search(w)
                    and not re.search(r"%|\b(rate|ratio|pct|percent|margin)\b", w, re.I)
                    and any(rx.search(w) for rx in (_REVENUE, _PROFIT, _COST, _PRICE))):
                f.setdefault("currency", next(iter(symbols)))
    taken = {c.lower() for c in df.columns} | {DATE_KEY.lower()}
    measures: list[dict] = []

    def add(mid, name, kind, fmt, about, alt=None, **kw) -> dict:
        label = name if name.lower() not in taken else (alt or f"{name} Value")
        base, k = label, 2
        while label.lower() in taken:
            label, k = f"{base} {k}", k + 1
        taken.add(label.lower())
        m = {"id": mid, "name": label, "kind": kind, "format": fmt, "description": about,
             "additive": kind in ("sum", "count", "product", "diff"), "lower_is_better": bool(_LOWER_BETTER.search(words(name))), **kw}
        measures.append(m)
        return m

    by_col: dict[str, dict] = {}
    numeric = [f for f in fields if f["role"] == "measure"]
    for f in numeric:
        c, title = f["name"], words(f["name"])
        title = title if title != title.lower() else title.title()
        if f["agg"] == "sum":
            by_col[c] = add(f"sum:{c}", title if re.match(r"total\b", title, re.I) else f"Total {title}", "sum",
                            _fmt(f), f"Sum of {c}.", alt=f"Sum of {title}", column=c)
        elif f.get("flag"):
            by_col[c] = add(f"avg:{c}", f"{title} Rate", "avg", _fmt(f), f"Share of rows where {c} is 1.", column=c)
        else:
            name = title if re.match(r"(avg|average|mean)\b", title, re.I) else f"Average {title}"
            by_col[c] = add(f"avg:{c}", name, "avg", _fmt(f, average=True), f"Average of {c} across rows.", alt=f"Mean {title}", column=c)

    rows = add("rows", "Row Count", "count", {"style": "number", "decimals": 0}, "Number of rows in the cleaned data.")
    orders = None
    for f in fields:
        if f["role"] == "id" and 1 < f["distinct"] < len(df):
            title = re.sub(r"\s*\b(id|ids|no|num|number|code|key)\b\s*$", "", words(f["name"]), flags=re.I).strip() or words(f["name"])
            m = add(f"distinct:{f['name']}", f"{title.title() if title == title.lower() else title} Count", "distinct",
                    {"style": "number", "decimals": 0}, f"Number of different {f['name']} values.", column=f["name"])
            if _ORDER.search(words(f["name"])) and not orders:
                orders = m

    def pick(rx, pool=numeric, agg="sum"):
        return next((f for f in pool if (agg is None or f["agg"] == agg) and rx.search(words(f["name"]))), None)

    profit_f = pick(_PROFIT)
    cost_f = pick(_COST)
    # Net sales before gross: margins and order values are worked out on what was actually earned.
    revenue_f = next((f for f in sorted(numeric, key=lambda f: bool(re.search(r"\bgross\b", words(f["name"]), re.I))) if f["agg"] == "sum" and _REVENUE.search(words(f["name"])) and f is not profit_f and f is not cost_f
                      and not _QTY.search(words(f["name"]))), None)
    qty_f, price_f = pick(_QTY), pick(_PRICE, agg="avg")
    revenue = by_col[revenue_f["name"]] if revenue_f else None
    if not revenue and qty_f and price_f:
        revenue = add("product:revenue", "Calculated Revenue", "product", _fmt(price_f),
                      f"{qty_f['name']} x {price_f['name']}, added up row by row. Your file has no revenue column, so this was derived.",
                      column=qty_f["name"], column2=price_f["name"])
    profit = by_col[profit_f["name"]] if profit_f else None
    if revenue and not profit and cost_f and re.search(r"\b(revenue|sales|turnover)\b", words(revenue["name"]), re.I):
        profit = add("diff:profit", "Gross Profit", "diff", dict(revenue["format"]),
                     f"{revenue['name']} minus {by_col[cost_f['name']]['name']}.", num=revenue["id"], den=by_col[cost_f["name"]]["id"])
    margin = None
    if revenue and profit:
        margin = add("ratio:margin", "Profit Margin %", "ratio", _fmt(None, ratio=True),
                     f"{profit['name']} divided by {revenue['name']}.", num=profit["id"], den=revenue["id"])
    aov = None
    if revenue and orders:
        what = re.sub(r"\s*Count$", "", orders["name"])
        aov = add("ratio:aov", f"Average {what} Value", "ratio", {**revenue["format"], "decimals": 2},
                  f"{revenue['name']} divided by {orders['name']}.", num=revenue["id"], den=orders["id"])
    if revenue and qty_f and not price_f:
        add("ratio:perunit", "Revenue per Unit", "ratio", {**revenue["format"], "decimals": 2},
            f"{revenue['name']} divided by {by_col[qty_f['name']]['name']}.", num=revenue["id"], den=by_col[qty_f["name"]]["id"])

    first_sum = next((by_col[f["name"]] for f in numeric if f["agg"] == "sum"), None)
    first_any = next(iter(by_col.values()), None)
    primary = revenue or profit or (by_col[qty_f["name"]] if qty_f else None) or first_sum or first_any or rows

    dates = sorted((f for f in fields if f["role"] == "date" and f["distinct"] > 1),
                   key=lambda f: (f["missing"], not re.search(r"\b(order|date|invoice|transaction|sale)\b", words(f["name"]), re.I)))
    date = dates[0]["name"] if dates else None
    span = None
    if date:
        d = df[date].dropna()
        span = {"min": d.min().strftime("%Y-%m-%d"), "max": d.max().strftime("%Y-%m-%d"), "days": int((d.max() - d.min()).days)}
        base = primary
        t = {"base": base["id"], "additive": False}
        n = base["name"]
        chg = {"style": "percent", "decimals": 1}
        if base["additive"]:
            add("time:ytd", f"{n} YTD", "ytd", base["format"], "Running total since 1 January of the year in view.", **t)
        if span["days"] > 31:
            add("time:pm", f"{n} Previous Month", "prev_month", base["format"], "Same measure one month earlier.", **t)
            add("time:mom", f"{n} MoM %", "mom", chg, "Change against the previous month.", **t)
        if span["days"] > 366:
            add("time:py", f"{n} Previous Year", "prev_year", base["format"], "Same measure one year earlier.", **t)
            add("time:yoy", f"{n} YoY %", "yoy", chg, "Change against the same period last year.", **t)
        for m in measures:
            if m["kind"] in TIME_KINDS:
                m["additive"] = False

    for f in fields:       # "which patient": an ID is the only thing to call them by when the file has no names
        who = [t for t in words(f["name"]).lower().split() if t not in ("id", "no", "number", "code", "ref", "key")]
        if f["role"] == "id" and f["type"] == "text" and len(who) == 1 and 1 < f["distinct"] < 0.9 * len(df) and not any(x is not f and x["role"] in ("dimension", "text") and who[0] in words(x["name"]).lower().split() for x in fields):
            f["label"] = True
    return {"derived": derive(df, fields, date), "fields": fields, "measures": measures, "date": date, "span": span, "rows": len(df),
            "roles": {k: v["id"] if v else None for k, v in
                      dict(primary=primary, revenue=revenue, profit=profit, margin=margin, orders=orders, aov=aov,
                           quantity=by_col.get(qty_f["name"]) if qty_f else None).items()}}


def _is_clock(s: pd.Series) -> bool:
    v = s.dropna().astype(str)
    return len(v) > 0 and bool(v.str.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d(:[0-5]\d)?").all())


def derive(df: pd.DataFrame, fields: list[dict], date: str | None) -> list[dict]:
    """Columns worked out from the dates, so questions can use weekdays, hours and the time between two dates."""
    taken, out = {f["name"].lower() for f in fields}, []

    def add(name, **kw):
        out.append({"name": name if name.lower() not in taken else f"{name} ({kw['source']})", "missing": 0, **kw})

    if date:
        f = next(f for f in fields if f["name"] == date)
        d = df[date].dropna()
        for name, kind, names in (("Weekday", "weekday", _WEEKDAYS), ("Month of Year", "month", _MONTHS)):
            add(name, derived=kind, source=date, type="text", role="dimension", ordinal=True, order={n.title(): i for i, n in enumerate(names)},
                distinct=int((d.dt.dayofweek if kind == "weekday" else d.dt.month).nunique()))
        clock = next((x for x in fields if x["role"] == "dimension" and x["type"] == "text" and _is_clock(df[x["name"]])), None)
        if clock and not f.get("has_time"):       # a "Start Time" column next to a date without times
            hours = df[clock["name"]].dropna().astype(str).str.split(":").str[0].astype(int)
            add("Hour", derived="hour", clock=True, source=clock["name"], type="integer", role="dimension", ordinal=True, distinct=int(hours.nunique()))
        if f.get("has_time"):
            add("Hour", derived="hour", source=date, type="integer", role="dimension", ordinal=True, distinct=int(d.dt.hour.nunique()))
    dates = [f for f in fields if f["role"] == "date" and not re.search(r"birth|dob|born", words(f["name"]), re.I)][:4]
    for a in dates:
        for b in dates:
            gap = (df[b["name"]] - df[a["name"]]).dropna()
            if a is b or not len(gap) or (gap < pd.Timedelta(0)).mean() > 0.02 or not (gap > pd.Timedelta(0)).any():
                continue
            timed = a.get("has_time") and b.get("has_time")
            unit = "Minutes" if timed and gap.median() < pd.Timedelta(hours=3) else "Hours" if timed else "Days"
            add(f"{unit} from {words(a['name'])} to {words(b['name'])}", derived=unit.lower(), source=a["name"], source2=b["name"], type="number", role="measure", agg="avg", distinct=int(gap.nunique()), unit={"Minutes": "min", "Hours": "hr", "Days": "day"}[unit])
    return out


def derived_dax(f: dict) -> str:
    a = col_ref(f["source"])
    if f["derived"] == "weekday":
        return f'FORMAT ( {a}, "dddd", "en-US" )'
    if f["derived"] == "month":
        return f'FORMAT ( {a}, "mmmm", "en-US" )'
    if f["derived"] == "hour":
        return f"HOUR ( TIMEVALUE ( {a} ) )" if f.get("clock") else f"HOUR ( {a} )"
    b = col_ref(f["source2"])
    span = f"DATEDIFF ( {a}, {b}, DAY )" if f["derived"] == "days" else f"( {b} - {a} ) * {24 if f['derived'] == 'hours' else 1440}"
    return f"IF ( NOT ISBLANK ( {a} ) && NOT ISBLANK ( {b} ), {span} )"


def _derived_values(df: pd.DataFrame, f: dict) -> pd.Series:
    d = df[f["source"]]
    if f.get("clock"):
        t = d.astype(str)
        return t.where(~t.str.contains(":"), t.str.split(":").str[0].str.lstrip("0").replace("", "0")).astype("category")
    if f["derived"] == "days":
        return (df[f["source2"]].dt.normalize() - d.dt.normalize()).dt.days.astype("float64")
    if f["derived"] in ("minutes", "hours"):
        return (df[f["source2"]] - d).dt.total_seconds() / (60 if f["derived"] == "minutes" else 3600)
    v = d.dt.day_name() if f["derived"] == "weekday" else d.dt.month_name() if f["derived"] == "month" else d.dt.hour.map(lambda h: None if pd.isna(h) else str(int(h)))
    return v.where(d.notna(), "(blank)").astype("category")


def follow(model: dict, date: str | None) -> list[dict]:
    """The weekday, month and hour columns, taken from the date a question goes by instead of the main one."""
    if not date or date == model["date"]:
        return []
    timed = any(f["name"] == date and f.get("has_time") for f in model["fields"])
    return [{**f, "source": date} for f in model.get("derived", []) if f["source"] == model["date"] and (f["derived"] in ("weekday", "month") or f["derived"] == "hour" and timed)]


def all_fields(model: dict) -> list[dict]:
    return model["fields"] + model.get("derived", [])


def groupable(model: dict) -> list[dict]:
    """Every column a question can group by or filter on, including names, titles and the ones made from dates."""
    return [f for f in all_fields(model) if (f["role"] == "dimension" and f["distinct"] > 1) or f.get("label")]


def year_column(model: dict) -> str | None:
    """A column of years, used for "in 1994" when the file has no dates."""
    if model["date"]:
        return None
    return next((f["name"] for f in model["fields"] if f["role"] == "dimension" and f["type"] == "integer" and re.search(r"\byear\b", words(f["name"]), re.I)), None)


def explode(df: pd.DataFrame, model: dict, column: str) -> pd.DataFrame:
    """One row per item for a column of lists, so "Comedy, Drama" counts under both."""
    sep = field(model, column).get("list")
    if not sep or df.empty:
        return df
    lists = [split_list(c, sep) for c in df[column].cat.categories]
    codes = df[column].cat.codes.to_numpy()
    out = df.iloc[np.repeat(np.arange(len(df)), np.array([len(x) for x in lists])[codes])].copy()
    out[column] = pd.Categorical([x for c in codes for x in lists[c]])
    return out


def labels_of(df: pd.DataFrame, model: dict, column: str) -> list[str]:
    """The values a person can pick or name in a column."""
    return list(_labels(tuple(df[column].cat.categories.tolist()), field(model, column).get("list")))


@lru_cache(maxsize=128)
def _labels(cats: tuple, sep: str | None) -> tuple[str, ...]:
    return tuple(dict.fromkeys(x for c in cats for x in split_list(c, sep))) if sep else tuple(str(v) for v in cats)


COLUMN_KINDS = {"sum": "Total", "avg": "Average", "median": "Median", "max": "Largest", "min": "Smallest"}
TIME_KINDS = ("ytd", "prev_month", "mom", "prev_year", "yoy")


def measure(model: dict, mid: str) -> dict:
    return next((m for m in model["measures"] if m["id"] == mid), None) or column_measure(model, mid)


def column_measure(model: dict, mid: str) -> dict:
    """An average, largest or smallest value a question asked for, which isn't among the ready-made measures."""
    kind, _, column = mid.partition(":")
    if kind == "per":
        a, _, b = column.partition("|")
        top, under = measure(model, a), measure(model, b)
        paid = lambda m: bool(_REVENUE.search(m["name"].removeprefix("Total ")) or _COST.search(m["name"]) or _PROFIT.search(m["name"]))  # noqa: E731
        share = paid(top) == paid(under) and (top["format"] == under["format"] and top["format"]["style"] == "currency" or top["kind"] == under["kind"] == "sum" and under["id"] != model["roles"]["quantity"])
        short = lambda m: re.sub(r"^(Total|Sum of) ", "", m["name"])  # noqa: E731
        each = "Row" if b == "rows" else re.sub(r" Count$", "", short(under))
        each = re.sub(r"(?<=[^s\W])s$", "", each)
        return {"id": mid, "name": f"{short(top)} as % of {short(under)}" if share else f"{short(top)} per {each}", "kind": "ratio", "num": a, "den": b, "additive": False,
                "format": {"style": "percent", "decimals": 1} if share else {**top["format"], "decimals": 2}, "lower_is_better": False, "description": f"{top['name']} divided by {under['name']}."}
    if kind == "minus":
        a, _, b = column.partition("|")
        top, less = measure(model, a), measure(model, b)
        short = lambda m: re.sub(r"^(Total|Sum of) ", "", m["name"])  # noqa: E731
        return {"id": mid, "name": f"{short(top)} minus {short(less)}", "kind": "diff", "num": a, "den": b, "additive": top["additive"] and less["additive"], "format": top["format"],
                "lower_is_better": False, "description": f"{top['name']} minus {less['name']}."}
    if kind == "distinct" and any(f["name"] == column for f in groupable(model)):
        return {"id": mid, "name": f"{words(column)} Count", "kind": "distinct", "column": column, "format": {"style": "number", "decimals": 0}, "additive": False, "lower_is_better": False, "description": f"Different values in {column}."}
    f = next((f for f in all_fields(model) if f["name"] == column and f["role"] == "measure"), None)
    if kind not in COLUMN_KINDS or not f:
        raise KeyError(mid)
    title = words(column)
    name = f"{COLUMN_KINDS[kind]} {title if title != title.lower() else title.title()}"
    if name.lower() in {m["name"].lower() for m in model["measures"]} | {x["name"].lower() for x in model["fields"]}:
        name += " per Row"
    return {"id": mid, "name": name, "kind": kind, "column": column, "format": _fmt(f, average=f["type"] == "number" or kind in ("avg", "median")), "additive": kind == "sum",
            "lower_is_better": bool(_LOWER_BETTER.search(title)), "description": f"{COLUMN_KINDS[kind]} {column}{' in a single row' if kind != 'median' else ', the middle value'}." if kind in ("max", "min", "median") else f"{'Sum' if kind == 'sum' else 'Average'} of {column} across rows."}


def with_column_measures(model: dict, queries: list[dict]) -> dict:
    """The model plus any such measures that these charts use, for the Power BI export."""
    have = {m["id"] for m in model["measures"]}
    extra = dict.fromkeys(i for q in queries for i in q["measures"] if i not in have)
    for i in [i for i in extra if i.startswith(("per:", "minus:"))]:
        extra = {**dict.fromkeys(x for x in i.partition(":")[2].split("|") if x not in have), **extra}
    named = {c for q in queries for c in (q["dimension"], q["series"])} | {column_measure(model, i).get("column") for i in extra}
    used = [f for f in model.get("derived", []) if f["name"] in named]
    return {**model, "derived_used": used, "measures": [*model["measures"], *(column_measure(model, i) for i in extra)]}


def field(model: dict, name: str) -> dict:
    return next(f for f in all_fields(model) if f["name"] == name)


def dimensions(model: dict) -> list[dict]:
    return [f for f in model["fields"] if f["role"] == "dimension" and f["distinct"] > 1]


def col_ref(name: str) -> str:
    return f"'{TABLE}'[{name}]"


def measure_dax(model: dict, m: dict) -> str:
    k = m["kind"]
    ref = lambda mid: f"[{measure(model, mid)['name']}]"  # noqa: E731
    if k == "sum":
        return f"SUM ( {col_ref(m['column'])} )"
    if k == "avg":
        return f"AVERAGE ( {col_ref(m['column'])} )"
    if k in ("max", "min", "median"):
        return f"{k.upper()} ( {col_ref(m['column'])} )"
    if k == "count":
        return f"COUNTROWS ( '{TABLE}' )"
    if k == "distinct":
        return f"DISTINCTCOUNTNOBLANK ( {col_ref(m['column'])} )"
    if k == "product":
        return f"SUMX ( '{TABLE}', {col_ref(m['column'])} * {col_ref(m['column2'])} )"
    if k == "diff":
        return f"{ref(m['num'])} - {ref(m['den'])}"
    if k == "ratio":
        return f"DIVIDE ( {ref(m['num'])}, {ref(m['den'])} )"
    b = ref(m["base"])
    if k == "ytd":
        return f"TOTALYTD ( {b}, 'Date'[Date] )"
    if k == "prev_month":
        return f"CALCULATE ( {b}, DATEADD ( 'Date'[Date], -1, MONTH ) )"
    if k == "prev_year":
        return f"CALCULATE ( {b}, SAMEPERIODLASTYEAR ( 'Date'[Date] ) )"
    if k in ("mom", "yoy"):
        prev = f"CALCULATE ( {b}, DATEADD ( 'Date'[Date], -1, {'MONTH' if k == 'mom' else 'YEAR'} ) )"
        return (f"VAR CurrentValue = {b}\nVAR PreviousValue = {prev}\nRETURN\n"
                f"    IF (\n        NOT ISBLANK ( CurrentValue ) && NOT ISBLANK ( PreviousValue ),\n"
                f"        DIVIDE ( CurrentValue - PreviousValue, ABS ( PreviousValue ) )\n    )")
    raise ValueError(k)


def date_table_dax(model: dict) -> str:
    y0, y1 = model["span"]["min"][:4], model["span"]["max"][:4]
    return (f"ADDCOLUMNS (\n    CALENDAR ( DATE ( {y0}, 1, 1 ), DATE ( {y1}, 12, 31 ) ),\n"
            "    \"Year\", YEAR ( [Date] ),\n    \"Quarter\", \"Q\" & QUARTER ( [Date] ),\n"
            "    \"Month Number\", MONTH ( [Date] ),\n    \"Month\", FORMAT ( [Date], \"mmm\", \"en-US\" ),\n"
            "    \"Year Month\", FORMAT ( [Date], \"yyyy-mm\", \"en-US\" ),\n"
            "    \"Year Quarter\", YEAR ( [Date] ) & \"-Q\" & QUARTER ( [Date] ),\n    \"Week Start\", [Date] - WEEKDAY ( [Date], 2 ) + 1,\n"
            "    \"Weekday\", FORMAT ( [Date], \"ddd\", \"en-US\" )\n)")


def numeric_columns(model: dict) -> list[str]:
    return [f["name"] for f in all_fields(model) if f["type"] in ("integer", "number")]


def used_columns(model: dict) -> list[str]:
    """The columns prepare reads. The rest is long text, shown only in the table itself."""
    return [f["name"] for f in model["fields"] if f["role"] != "text" or f.get("label")]


def prepare(df: pd.DataFrame, model: dict) -> pd.DataFrame:
    """Frame used for calculations: float measures, text dimensions."""
    out, used = {}, set(used_columns(model))
    for f in model["fields"]:
        if f["name"] not in used:
            continue
        s = df[f["name"]]
        if f["role"] in ("measure", "ignore"):
            out[f["name"]] = s.astype("float64")
        elif f["role"] == "id":
            out[f["name"]] = s.map(lambda v: None if pd.isna(v) else str(v).casefold())
            if f.get("label"):      # shown as first written, still counting "a1" and "A1" once
                first = dict(zip(out[f["name"]][::-1], s[::-1].astype(str)))
                out[f["name"]] = out[f["name"]].map(lambda v: first.get(v) if v is not None and v == v else None).astype("category")
        elif f["role"] == "dimension" or f.get("label"):
            out[f["name"]] = s.map(lambda v: "(blank)" if pd.isna(v) else str(v)).astype("category")
        elif f["role"] == "date":
            out[f["name"]] = s
    if "derived" not in model:      # analysed before these existed
        model["derived"] = derive(df, model["fields"], model["date"])
    for f in model["derived"]:
        out[f["name"]] = _derived_values(df, f)
    return pd.DataFrame(out, index=df.index) if out else pd.DataFrame(index=df.index)


