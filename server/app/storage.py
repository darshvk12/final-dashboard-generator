"""Dataset files on disk: the original upload and the cleaned table."""
from __future__ import annotations

import json
import re
import shutil
from functools import lru_cache
from pathlib import Path

import pandas as pd

from . import config


def folder(dataset_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", dataset_id):
        raise ValueError("bad dataset id")
    return config.DATA_DIR / "datasets" / dataset_id


def save_original(dataset_id: str, content: bytes, ext: str):
    d = folder(dataset_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"original{ext}").write_bytes(content)


def original(dataset_id: str) -> Path:
    return next(folder(dataset_id).glob("original.*"))


def save_clean(dataset_id: str, revision: str, df: pd.DataFrame, types: dict):
    d = folder(dataset_id)
    d.mkdir(parents=True, exist_ok=True)
    df.to_csv(d / f"clean-{revision}.csv.gz", index=False, encoding="utf-8", compression={"method": "gzip", "compresslevel": 1})
    (d / f"clean-{revision}.json").write_text(json.dumps(types), encoding="utf-8")


@lru_cache(maxsize=16)
def load_clean(dataset_id: str, revision: str) -> pd.DataFrame:
    """Shared between requests: callers must not modify it."""
    d = folder(dataset_id)
    types = json.loads((d / f"clean-{revision}.json").read_text(encoding="utf-8"))
    kinds = {"integer": "Int64", "number": "float64", "text": "object"}
    # Only a truly empty cell is missing: a label such as "NA" that survived cleaning must stay text.
    df = pd.read_csv(d / f"clean-{revision}.csv.gz", dtype={c: kinds.get(t, "object") for c, t in types.items()}, encoding="utf-8",
                     keep_default_na=False, na_values=[""], skip_blank_lines=False)
    for c, t in types.items():
        if t == "date":
            df[c] = pd.to_datetime(df[c], format="ISO8601").astype("datetime64[ns]")
    return df


def drop_other_revisions(dataset_id: str, keep: str):
    for p in folder(dataset_id).glob("clean-*"):
        if not p.name.startswith(f"clean-{keep}."):
            p.unlink(missing_ok=True)


def delete(dataset_id: str):
    shutil.rmtree(folder(dataset_id), ignore_errors=True)
    load_clean.cache_clear()  # deleted data must not stay in memory
