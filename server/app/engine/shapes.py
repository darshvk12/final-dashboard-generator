"""Calculations behind the statistical, forecast and special chart types."""
from __future__ import annotations

import numpy as np
import pandas as pd


def num(v):
    return None if v is None or pd.isna(v) or np.isinf(v) else round(float(v), 6)


def density(v: np.ndarray, grid: np.ndarray) -> np.ndarray:
    """Gaussian kernel density with Silverman's bandwidth."""
    if len(v) > 2000:
        v = np.random.default_rng(1).choice(v, 2000, replace=False)
    iqr = np.subtract(*np.percentile(v, [75, 25])) / 1.349
    sd = np.std(v)
    spread = min(x for x in (sd, iqr) if x > 0) if max(sd, iqr) > 0 else 1.0
    h = 0.9 * spread * len(v) ** -0.2
    return np.exp(-0.5 * ((grid[:, None] - v[None, :]) / h) ** 2).sum(axis=1) / (len(v) * h * np.sqrt(2 * np.pi))


def spread(df: pd.DataFrame, column: str, by: str | None, kind: str, top: int) -> tuple[list[dict], str | None]:
    """Box plot, violin and dot strip: one row per group."""
    d = df[[column] + ([by] if by else [])].dropna()
    if d.empty:
        return [], None
    groups = [(str(k), g[column].to_numpy()) for k, g in d.groupby(by, observed=True)] if by else [("All rows", d[column].to_numpy())]
    total = len(groups)
    groups = sorted(groups, key=lambda g: -len(g[1]))[: min(top, 12)]
    groups.sort(key=lambda g: -np.median(g[1]))
    note = f"The {len(groups)} groups with the most rows, of {total:,}." if total > len(groups) else None
    # The far tails would flatten everything else, so the curves stop at the 1st and 99th percentile.
    lo, hi = np.percentile(np.concatenate([v for _, v in groups]), [1, 99])
    grid = np.linspace(lo, hi, 48) if hi > lo else np.array([lo - 0.5, lo, lo + 0.5])
    rng = np.random.default_rng(1)
    rows = []
    for label, v in groups:
        q1, mid, q3 = np.percentile(v, [25, 50, 75])
        reach = 1.5 * (q3 - q1)
        inside = v[(v >= q1 - reach) & (v <= q3 + reach)]
        r = {"label": label, "n": len(v), "low": num(inside.min()), "q1": num(q1), "median": num(mid), "q3": num(q3), "high": num(inside.max())}
        if kind == "boxplot":
            out = v[(v < q1 - reach) | (v > q3 + reach)]
            r["outliers"] = len(out)
            r["dots"] = [num(x) for x in (rng.choice(out, 40, replace=False) if len(out) > 40 else out)]
        elif kind == "violin":
            r["curve"] = [[num(x), num(y)] for x, y in zip(grid, density(v, grid))]
        else:
            r["dots"] = [num(x) for x in (rng.choice(v, 120, replace=False) if len(v) > 120 else v)]
        rows.append(r)
    if kind == "strip" and any(len(v) > 120 for _, v in groups):
        note = " ".join(x for x in (note, "Showing up to 120 random rows for each group.") if x)
    return rows, note


def grid2d(x: np.ndarray, y: np.ndarray) -> dict:
    """Counts of rows on a grid, trimmed to the middle 98% so a few extremes don't empty the picture."""
    rx, ry = (np.percentile(v, [1, 99]) for v in (x, y))
    if rx[0] == rx[1]:
        rx = rx + [-0.5, 0.5]
    if ry[0] == ry[1]:
        ry = ry + [-0.5, 0.5]
    n, ex, ey = np.histogram2d(x, y, bins=(24, 14), range=[rx, ry])
    return {"x": [num(v) for v in ex], "y": [num(v) for v in ey], "cells": [[i, j, int(n[i, j])] for i in range(24) for j in range(14) if n[i, j]]}


PHI = 0.9
_A, _B = (g.ravel() for g in np.meshgrid(np.arange(0.1, 1, 0.1), np.arange(0.05, 0.55, 0.1), indexing="ij"))


def _holt(z: np.ndarray, steps: int) -> tuple[np.ndarray, float, float]:
    """Damped trend with the best of 45 settings. Returns the forecast, the typical one-step miss and how fast it adapts."""
    level, trend = np.full(len(_A), z[0]), np.full(len(_A), z[1] - z[0])
    missed = np.zeros(len(_A))
    for v in z[1:]:
        guess = level + PHI * trend
        missed += np.square(v - guess)
        new = _A * v + (1 - _A) * guess
        trend = _B * (new - level) + (1 - _B) * PHI * trend
        level = new
    i = int(missed.argmin())
    return level[i] + np.cumsum(PHI ** np.arange(1, steps + 1)) * trend[i], float(np.sqrt(missed[i] / (len(z) - 1))), float(_A[i])


def _with_pattern(y: np.ndarray, steps: int, season: int | None, keep: float) -> tuple[np.ndarray, float, float]:
    """Holt after taking out a repeating pattern, which is added back scaled by `keep`."""
    if not season or len(y) < 2 * season:
        return _holt(y, steps)
    t = np.arange(len(y))
    flat = y - np.polyval(np.polyfit(t, y, 2), t)
    pattern = np.array([flat[i::season].mean() for i in range(season)]) * keep
    pattern -= pattern.mean()
    mid, sigma, a = _holt(y - pattern[t % season], steps)
    return mid + pattern[(len(y) + np.arange(steps)) % season], sigma, a


def _methods(y: np.ndarray, steps: int, season: int) -> np.ndarray:
    """Three ways to forecast a series with a repeating pattern, one per row."""
    out = [_with_pattern(y, steps, season, 0.5)[0]]
    years = len(y) / season
    if (y > 0).all():       # a pattern that grows with the total, as in most sales
        logs = np.log(y)
        out.append(np.exp(np.clip(_with_pattern(logs, steps, season, years / (years + 1))[0], logs.min() - 2, logs.max() + 2)))
    else:
        out.append(_with_pattern(y, steps, season, years / (years + 1))[0])
    last, before = y[-season:], y[-2 * season:-season]
    growth = np.clip(last.sum() / before.sum(), 0.7, 1.4) - 1 if before.sum() > 0 and last.sum() > 0 else 0
    out.append(last[np.arange(steps) % season] * (1 + 0.7 * growth))
    return np.array(out)


def forecast(s: pd.Series, steps: int, season: int | None) -> tuple[np.ndarray, np.ndarray]:
    """The next values, and the half-width of a range meant to hold about 8 in 10 outcomes.

    With two full years or more, three methods are combined. Those that did better at forecasting the later part
    of this same series count for more, and their misses there set the range.
    """
    y = s.to_numpy(dtype=float)[-400:]
    h = np.arange(1, steps + 1)
    mid, sigma, a = _with_pattern(y, steps, season, 0.5)
    half = 1.28 * sigma * np.sqrt(1 + (h - 1) * a * a)
    if not season or len(y) < 2 * season:
        return mid, half
    now = _methods(y, steps, season)
    first = 2 * season
    cuts = np.unique(np.linspace(first, len(y) - 1, 12).astype(int)) if len(y) - first >= 3 else []
    if not len(cuts):
        return now.mean(axis=0), half
    misses = np.full((len(cuts), len(now), steps), np.nan)
    for i, cut in enumerate(cuts):
        n = min(steps, len(y) - cut)
        misses[i, :, :n] = _methods(y[:cut], steps, season)[:, :n] - y[cut:cut + n]
    score = np.nanmean(np.square(misses), axis=(0, 2))
    # Half the weight is shared equally, because a few past tests can't fully settle which method is best.
    weight = 1 / np.maximum(score, 1e-12 + 1e-6 * score.max())
    weight = 0.5 * weight / weight.sum() + 0.5 / len(now)
    past = np.tensordot(weight, misses, axes=(0, 1))
    if (y > 0).all():       # misses grow with the numbers themselves
        past *= (y[-season:].mean() / np.array([y[cut - season:cut].mean() for cut in cuts]))[:, None]
    seen = past[~np.isnan(past)]
    rms = float(np.sqrt(np.square(seen).mean()))
    # Few tests give a shaky estimate, so it is widened a little and never falls below the one-step miss.
    tested = 1.28 * rms * np.sqrt(1 + 3 / len(cuts)) * np.sqrt(0.7 + 0.6 * (h - 0.5) / steps)
    return weight @ now, np.maximum(tested, 1.28 * min(sigma, rms))
