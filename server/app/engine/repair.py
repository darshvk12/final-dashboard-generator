"""Fill gaps and correct misspellings that other rows of the same file prove.

If every hospital number goes with one phone number, a row missing the phone can take it from its neighbours.
Nothing is estimated: a cell changes only when the rows that share its key agree.
"""
from __future__ import annotations

import re
from collections import Counter

import numpy as np
import pandas as pd

MAX_ROWS, MAX_KEYS = 200_000, 14
FILL, FIX, HINT = 0.97, 0.9, 0.8       # how reliably a key has to predict a column before it may fill or correct it.
#                                     Above HINT it may still fill a gap when five or more rows agree without exception.


def distance(a: str, b: str, limit: int) -> int:
    """Letters to add, remove or change to get from a to b, giving up above the limit."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
        if min(row) > limit:
            return limit + 1
    return row[-1]


def misspelt(wrong: str, right: str) -> bool:
    """Whether one text is a slip of the other. Two different numbers never are: "Model 5" isn't a typo for "Model 6"."""
    a, b = wrong.casefold(), right.casefold()
    limit = max(1, len(b) // 6)
    if len(a) == len(b):
        differ = [(x, y) for x, y in zip(a, b) if x != y]
        return 0 < len(differ) <= limit and not any(x.isdigit() for x, _ in differ)
    digits = lambda t: "".join(c for c in t if c.isdigit())  # noqa: E731
    return len(b) >= 5 and digits(a) == digits(b) and distance(a, b, limit) <= limit


def tally_of(s: pd.Series) -> Counter:
    return Counter(str(v) for v in s.tolist() if isinstance(v, str))


def _swapped(wrong: str, right: str) -> str | None:
    """The one character written over letters of `right`: "sm?th" and "smith" give "?"."""
    if len(wrong) != len(right) or wrong == right:
        return None
    odd = {x for x, y in zip(wrong, right) if x != y}
    return odd.pop() if len(odd) == 1 else None


def broken_letters(df: pd.DataFrame, types: dict) -> tuple[pd.DataFrame, list[dict]]:
    """Undo a character that was written over letters all through a file, as a bad export does with "?" or "\ufffd".

    It counts as broken when it turns common values into rare ones again and again. A cell is only restored when one value fits.
    """
    cols = [c for c in df.columns if types[c] == "text"]
    counts = {c: tally_of(df[c]) for c in cols}
    tally = Counter()
    for c, n in counts.items():
        by_size: dict[int, list[str]] = {}
        for v in [v for v, k in n.most_common(40) if k >= 5]:
            by_size.setdefault(len(v), []).append(v)
        rare = [v for v, k in n.items() if k <= 2] if by_size else []
        for v in rare[:: max(1, len(rare) // 200)]:
            fits = [(w, ch) for w in by_size.get(len(v), []) if (ch := _swapped(v, w)) and sum(a != b for a, b in zip(v, w)) <= max(1, 0.4 * len(w))]
            tally.update({ch for _, ch in fits})
    broken = {ch for ch, k in tally.items() if ch == "\ufffd" or k >= (5 if ch == "?" else 25) and k >= 0.5 * sum(tally.values())}
    out, found = df, []
    for c in cols if broken else []:
        swap, n = {}, counts[c]
        sizes: dict[int, list[str]] = {}
        for w in n:
            sizes.setdefault(len(w), []).append(w)
        few = max([2, *(0.05 * k for k in n.values())])
        for v in [v for v, k in n.items() if k <= few and any(ch in v for ch in broken)][:3000]:
            here = [ch for ch in broken if ch in v]
            fits = [w for w in sizes[len(v)] if n[w] >= max(3, 5 * n[v]) and (ch := _swapped(v, w)) in here and sum(a != b for a, b in zip(v, w)) <= max(1, 0.4 * len(w))]
            if len(fits) == 1:
                # Any other value that could be underneath, even a rare one, leaves it undecided.
                ch = _swapped(v, fits[0])
                rx = re.compile("".join("." if x == ch else re.escape(x) for x in v), re.S)
                if not any(rx.fullmatch(w) for w in sizes[len(v)] if w not in (v, fits[0]) and w.count(ch) < v.count(ch)):
                    swap[v] = fits[0]
        if swap:
            out = out.copy() if out is df else out
            hit = out[c].isin(swap)
            out[c] = out[c].map(lambda v, swap=swap: swap.get(v, v))
            found.append({"column": c, "kind": "restored", "count": int(hit.sum()), "by": {}, "examples": [list(x) for x in list(swap.items())[:3]]})
    return out, found


def _majority(k: np.ndarray, c: np.ndarray, nk: int, nc: int):
    """For each key: rows with a value, its commonest value, and how many rows have that one."""
    ok = (k >= 0) & (c >= 0)
    pair = np.sort(k[ok].astype(np.int64) * nc + c[ok])
    start = np.flatnonzero(np.r_[True, pair[1:] != pair[:-1]]) if len(pair) else np.zeros(0, int)
    n, pair = np.diff(np.r_[start, len(pair)]), pair[start]
    key, val = pair // nc, pair % nc
    order = np.lexsort((n, key))
    key, val, n = key[order], val[order], n[order]
    last = np.r_[key[1:] != key[:-1], True] if len(key) else np.zeros(0, bool)
    size, top, votes = np.zeros(nk, int), np.full(nk, -1), np.zeros(nk, int)
    np.add.at(size, key, n)
    top[key[last]], votes[key[last]] = val[last], n[last]
    return size, top, votes


def _words(v) -> set[str]:
    return set(re.findall(r"[^\W_]+", str(v).casefold()))


def _codes(s: pd.Series) -> tuple[np.ndarray, np.ndarray]:
    codes, values = pd.factorize(s)
    return codes, np.asarray(values, dtype=object)


def split_joined(df: pd.DataFrame, types: dict) -> tuple[pd.DataFrame, list[dict]]:
    """Move "CA" out of "San Francisco CA" when another column holds just such values and is empty or the same in that row."""
    text = [c for c in df.columns if types[c] == "text"]
    values = {c: set(tally_of(df[c])) for c in text}
    out, found = df, []
    for c in text:
        if len(values[c]) < 10:
            continue
        ends = {v: m.groups() for v in values[c] if (m := re.fullmatch(r"(.*\S)[ ,]+(\S+)", v))}
        lasts = Counter(e[1] for e in ends.values())
        for d in text:
            if d == c or not 3 <= len(values[d]) <= 300 or not any(x in lasts for x in values[d]):
                continue
            if sum(n for x, n in lasts.items() if x in values[d]) < 2:
                continue
            last = out[c].map(lambda v, ends=ends: ends.get(v, ("", None))[1]).astype(object)
            head = out[c].map(lambda v, ends=ends: ends.get(v, ("", None))[0]).astype(object)
            hit = last.isin(values[d]) & (out[d].isna() | (out[d] == last))
            # The rest has to be a value of its own often enough, or "New York" would lose its "York".
            if hit.sum() < 5 or head[hit].isin(values[c]).mean() < 0.4 or out[d][hit].isna().mean() < 0.5 or hit.mean() > 0.5:
                continue
            out = out.copy() if out is df else out
            before = out.loc[hit, c].head(3).tolist()
            gaps = hit & out[d].isna()
            out.loc[gaps, d] = last[gaps]
            out.loc[hit, c] = head[hit].str.rstrip(" ,")
            found.append({"column": c, "kind": "split", "count": int(hit.sum()), "by": {d: int(hit.sum())}, "examples": [[b, b.rsplit(" ", 1)[0].rstrip(" ,")] for b in before]})
    return out, found


def repair(df: pd.DataFrame, types: dict, passes: int = 3) -> tuple[pd.DataFrame, list[dict]]:
    """Return the repaired table and, per column, what was filled and corrected and which column proved it."""
    done: dict[tuple[str, str], dict] = {}
    if not 20 <= len(df) <= MAX_ROWS:
        return df, []
    cols = [c for c in df.columns if types[c] in ("text", "integer", "number")]
    df, joined = split_joined(df, types)
    df, restored = broken_letters(df, types)
    df = df.copy()
    common = Counter()          # words seen again and again are real words, so "ak" is never a slip for "al"
    for c in cols:
        if types[c] == "text":
            for v, n in tally_of(df[c]).items():
                common.update(dict.fromkeys(_words(v), int(n)))
    for _ in range(passes):
        coded = {c: _codes(df[c]) for c in cols}
        sizes = {c: np.bincount(k[k >= 0], minlength=len(v)) for c, (k, v) in coded.items()}
        # Keys repeat, but have many values. A key with three or more rows in ten groups or more can prove something.
        keys = [c for c in cols if types[c] != "number" and (sizes[c] >= 3).sum() >= 8]
        keys = sorted(keys, key=lambda c: -int((sizes[c] >= 3).sum()))[:MAX_KEYS]
        changed = 0
        for c in cols:
            codes, values = coded[c]
            if len(values) < 2:
                continue
            base = sizes[c].max() / max(1, sizes[c].sum())
            gap, says, by = codes < 0, [], []
            for k in keys:
                if k == c:
                    continue
                kc = coded[k][0]
                size, top, votes = _majority(kc, codes, len(coded[k][1]), len(values))
                big = size >= 3
                if big.sum() < 8 or len(np.unique(top[big])) < 2:
                    continue
                agree = votes[big].sum() / size[big].sum()
                sure = (agree - base) / (1 - base) if base < 1 else 0      # better than always saying the commonest value
                if min(sure, agree) < HINT or (types[c] == "number" and agree < 0.995):
                    continue
                solid = (votes >= 2) & (votes >= 0.75 * size)
                word = np.where((kc >= 0) & solid[kc], top[kc], -1)
                proof = (votes >= 2) if min(sure, agree) >= FILL else (votes >= 5) & (votes == size)
                word = np.where(gap & ~proof[kc], -1, word)
                word = np.where(~gap & ((votes[kc] < 3) | (min(sure, agree) < FIX)), -1, word)
                says.append(word)
                by.append(k)
            if not says:
                continue
            says = np.array(says)
            best = says.max(axis=0)
            split = ((says >= 0) & (says != best)).any(axis=0)      # two keys that disagree prove nothing
            backing = (says >= 0).sum(axis=0)
            rows = np.flatnonzero((best >= 0) & ~split & (gap | (best != codes)))
            if not len(rows):
                continue
            out = df[c].to_numpy(dtype=object, copy=True)
            slips: dict[tuple[int, int], bool] = {}
            for i in rows:
                right = values[best[i]]
                if not gap[i]:
                    if types[c] != "text" or sizes[c][codes[i]] > max(2, 0.02 * sizes[c][best[i]]):
                        continue
                    pair = (codes[i], best[i])
                    if pair not in slips:
                        slips[pair] = misspelt(str(values[codes[i]]), str(right)) and not any(common[w] > 5 for w in _words(values[codes[i]]) - _words(right))
                    if not slips[pair] or len(str(right)) < 4 and backing[i] < 2:
                        continue
                kind = "filled" if gap[i] else "corrected"
                why = by[int(np.flatnonzero(says[:, i] >= 0)[0])]
                d = done.setdefault((c, kind), {"column": c, "kind": kind, "count": 0, "by": {}, "examples": []})
                d["count"] += 1
                d["by"][why] = d["by"].get(why, 0) + 1
                if not gap[i] and len(d["examples"]) < 3:
                    d["examples"].append([str(values[codes[i]]), str(right)])
                out[i] = right
                changed += 1
            df[c] = pd.Series(out, index=df.index).astype(df[c].dtype) if types[c] != "text" else pd.Series(out, index=df.index, dtype=object)
        if not changed:
            break
    return df, joined + restored + list(done.values())


def look_alikes(s: pd.Series) -> dict[str, str]:
    """Rare labels one letter away from a common one. Nothing in the file proves they are slips, so a person decides."""
    n = tally_of(s)
    if len(n) > 300 or len(n) < 2 or sum(n.values()) < 5 * len(n):
        return {}
    common = [v for v in n if n[v] >= 20 and len(v) >= 5]
    out = {}
    for rare in [v for v, k in n.items() if k <= 3]:
        near = [v for v in common if v != rare and n[v] >= 20 * n[rare] and misspelt(rare, v) and distance(rare.casefold(), v.casefold(), 1) == 1]
        if len(near) == 1:
            out[rare] = near[0]
    return out
