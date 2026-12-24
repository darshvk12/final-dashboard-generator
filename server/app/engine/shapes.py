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


def forecast(s: pd.Series, steps: int, season: int | None) -> tuple[np.ndarray, np.ndarray]:
    """Damped trend (Holt), plus a repeating yearly pattern once there are two full years.

    Returns the forecast and the half-width of a range meant to hold about 8 in 10 outcomes.
    """
    y = s.to_numpy(dtype=float)
    seasonal = np.zeros(len(y))
    ahead = np.zeros(steps)
    if season and len(y) >= 2 * season:
        t = np.arange(len(y))
        flat = y - np.polyval(np.polyfit(t, y, 2), t)
        # Shrunk by half: two or three years are too few to trust the pattern fully.
        pattern = np.array([flat[i::season].mean() for i in range(season)]) * 0.5
        pattern -= pattern.mean()
        seasonal = pattern[t % season]
        ahead = pattern[(len(y) + np.arange(steps)) % season]
    z, phi = y - seasonal, 0.9

    def fit(a, b):
        level, trend = z[0], z[1] - z[0]
        errors = []
        for v in z[1:]:
            guess = level + phi * trend
            errors.append(v - guess)
            new = a * v + (1 - a) * guess
            trend = b * (new - level) + (1 - b) * phi * trend
            level = new
        return np.array(errors), level, trend

    a, b = min(((a, b) for a in np.arange(0.1, 1, 0.1) for b in np.arange(0.05, 0.55, 0.1)), key=lambda p: np.square(fit(*p)[0]).sum())
    errors, level, trend = fit(a, b)
    h = np.arange(1, steps + 1)
    damp = np.cumsum(phi ** h)
    sigma = np.sqrt(np.square(errors).mean())
    return level + damp * trend + ahead, 1.28 * sigma * np.sqrt(1 + (h - 1) * a * a)
