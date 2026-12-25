"""Plain-language findings, each computed from the data rather than written by a language model."""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from .model import dimensions, measure
from .query import evaluate, full_months, time_key


def fmt(v: float | None, f: dict) -> str:
    if v is None or pd.isna(v):
        return "no value"
    if f["style"] == "percent":
        return f"{v * 100:,.1f}%"
    a = abs(v)
    for cut, unit in ((1e9, "B"), (1e6, "M"), (1e4, "K")):
        if a >= cut:
            body = f"{a / {'B': 1e9, 'M': 1e6, 'K': 1e3}[unit]:,.1f}{unit}"
            break
    else:
        body = f"{a:,.0f}" if float(a).is_integer() or a >= 1000 else f"{a:,.2f}"
    return ("-" if v < 0 else "") + (f.get("symbol", "") if f["style"] == "currency" else "") + body


def _month(t: str) -> str:
    return dt.datetime.strptime(t, "%Y-%m").strftime("%B %Y")


def build_insights(df: pd.DataFrame, model: dict, steps: list[dict]) -> list[dict]:
    out: list[dict] = []
    p = measure(model, model["roles"]["primary"])
    name, f = p["name"], p["format"]
    dims = sorted((d for d in dimensions(model) if not d.get("list")), key=lambda d: d["distinct"])

    def add(kind, title, detail, tone="neutral"):
        out.append({"kind": kind, "title": title, "detail": detail, "tone": tone})

    if model["date"]:
        months = full_months(df, model)
        if len(months) >= 2:
            key = time_key(df, model, "month")
            s = evaluate(df, model, p["id"], [key]).reindex(months)
            if p["additive"]:
                s = s.fillna(0)
            a, b = s.iloc[-1], s.iloc[-2]
            if pd.notna(a) and pd.notna(b) and b:
                ch = (a - b) / abs(b)
                word = "rose" if ch > 0 else "fell"
                detail = f"{fmt(a, f)} in {_month(months[-1])} against {fmt(b, f)} in {_month(months[-2])}."
                if p["additive"] and abs(ch) >= 0.02:
                    best = None
                    for d in dims:
                        if d["distinct"] > 200:
                            continue
                        g = evaluate(df, model, p["id"], [key, df[d["name"]].rename("d")]).unstack("d").reindex(months[-2:]).fillna(0)
                        diff = g.iloc[1] - g.iloc[0]
                        share = diff / (a - b)
                        top = share.idxmax()
                        excess = share[top] - 1 / max(2, d["distinct"])
                        if best is None or excess > best[0]:
                            best = (excess, d["name"], top, diff[top])
                    if best and best[0] > 0.1:
                        detail += f" The biggest part of that was {best[1]} '{best[2]}', which moved by {fmt(best[3], f)}."
                good = (ch > 0) != p["lower_is_better"]
                add("change", f"{name} {word} {abs(ch):.0%} in the latest full month" if abs(ch) >= 0.005 else f"{name} was flat in the latest full month",
                    detail, "neutral" if abs(ch) < 0.02 else "good" if good else "bad")
        if len(months) >= 6 and s.notna().all():
            hi, lo = s.idxmax(), s.idxmin()
            add("range", f"{_month(hi)} was the strongest month", f"{fmt(s[hi], f)}, compared with {fmt(s[lo], f)} in the weakest month, {_month(lo)}.")
        if len(months) >= 8 and s.notna().all():
            resid = s - s.rolling(3, center=True, min_periods=2).median()
            mad = (resid - resid.median()).abs().median() * 1.4826
            if mad > 0:
                z = (resid - resid.median()) / mad
                t = z.abs().idxmax()
                if abs(z[t]) > 5 and abs(resid[t]) > 0.25 * s.abs().median():
                    add("anomaly", f"{_month(t)} looks unusual", f"{name} was {fmt(s[t], f)}, far {'above' if z[t] > 0 else 'below'} the months around it. Check for a one-off event or a data problem.", "warning")

    if p["additive"]:
        total = evaluate(df, model, p["id"])
        found = []
        for d in dims:
            g = evaluate(df, model, p["id"], [df[d["name"]]]).dropna().sort_values(ascending=False)
            if len(g) < 3 or not total or (g < 0).any() or d.get("ordinal"):
                continue
            share = g.iloc[0] / total
            if d["distinct"] <= 30 and share > 1.4 / len(g):
                found.append((share * len(g), f"{g.index[0]} leads {d['name']}", f"It brings in {share:.0%} of {name} ({fmt(g.iloc[0], f)}). Lowest is {g.index[-1]} at {fmt(g.iloc[-1], f)}."))
            elif d["distinct"] > 30:
                k = max(1, round(len(g) * 0.2))
                top = g.iloc[:k].sum() / total
                if top >= 0.5:
                    found.append((top * 5, f"{name} depends on a small group of {d['name']} values", f"The top 20% ({k:,} of {len(g):,}) make up {top:.0%}."))
        for _, t, x in sorted(found, reverse=True)[:3]:
            add("concentration", t, x)

    margin, revenue, profit = (model["roles"][k] for k in ("margin", "revenue", "profit"))
    if margin:
        overall = evaluate(df, model, margin)
        worst = None
        for d in dims:
            if not 2 <= d["distinct"] <= 200:
                continue
            rev = evaluate(df, model, revenue, [df[d["name"]]])
            m = evaluate(df, model, margin, [df[d["name"]]])[rev / rev.sum() >= 0.03].dropna()
            if len(m) > 1 and overall is not None and overall - m.min() > 0.03 and (worst is None or m.min() < worst[0]):
                worst = (m.min(), d["name"], m.idxmin())
        if worst:
            add("margin", f"{worst[2]} has the weakest profit margin",
                f"{worst[1]} '{worst[2]}' keeps {worst[0]:.1%} of revenue as profit, against {overall:.1%} overall.", "bad")
        for d in dims:
            if 5 <= d["distinct"]:
                g = evaluate(df, model, profit, [df[d["name"]]])
                losing = g[g < 0]
                if len(losing):
                    add("loss", f"{len(losing):,} of {len(g):,} {d['name']} values lose money",
                        f"Together they lost {fmt(abs(losing.sum()), measure(model, profit)['format'])}. The largest loss is '{losing.idxmin()}'.", "bad")
                    break

    cols = [x["name"] for x in model["fields"] if x["role"] == "measure" and not x.get("flag")][:15]
    if len(cols) > 1 and len(df) >= 30:
        c = df[cols].corr(min_periods=30).to_numpy(copy=True)
        c[np.triu_indices(len(cols))] = np.nan
        c[np.abs(c) > 0.995] = np.nan
        if not np.isnan(c).all():
            i, j = np.unravel_index(np.nanargmax(np.abs(c)), c.shape)
            if abs(c[i, j]) >= 0.6:
                add("relation", f"{cols[j]} and {cols[i]} move {'together' if c[i, j] > 0 else 'in opposite directions'}",
                    f"Correlation is {c[i, j]:.2f}. That shows a pattern, not that one causes the other.")

    risky = [s for s in steps if s["action"] in ("date_order", "mixed_currency", "bad_numbers", "bad_dates", "mixed_percent", "duplicates")
             or (s["action"] == "missing" and s["level"] == "warning" and field_exists(model, s["column"]))]
    for s in risky[:3]:
        add("quality", f"Check {s['column']}" if s["column"] else "Check repeated rows", s["detail"], "warning")
    return out


def field_exists(model: dict, name: str | None) -> bool:
    return any(x["name"] == name for x in model["fields"])


