"""Dataset files, on disk or in the database: the original upload and the cleaned table."""
from __future__ import annotations

import gzip
import io
import json
import re
import shutil
from functools import lru_cache
from pathlib import Path

import pandas as pd
from sqlalchemy import delete as delete_rows
from sqlalchemy import select

from . import config
from .db import DatasetFile, SessionLocal


def _checked(dataset_id: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{32}", dataset_id):
        raise ValueError("bad dataset id")
    return dataset_id


class Disk:
    def folder(self, dataset_id: str) -> Path:
        return config.DATA_DIR / "datasets" / _checked(dataset_id)

    def write(self, dataset_id: str, files: dict[str, bytes]):
        d = self.folder(dataset_id)
        d.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            (d / name).write_bytes(content)

    def read(self, dataset_id: str, name: str) -> bytes:
        return (self.folder(dataset_id) / name).read_bytes()

    def names(self, dataset_id: str) -> list[str]:
        return [p.name for p in self.folder(dataset_id).glob("*")]

    def remove(self, dataset_id: str, names: list[str]):
        for n in names:
            (self.folder(dataset_id) / n).unlink(missing_ok=True)

    def remove_all(self, dataset_id: str):
        shutil.rmtree(self.folder(dataset_id), ignore_errors=True)


class Database:
    """For hosts such as Vercel that don't keep files between requests."""

    def write(self, dataset_id: str, files: dict[str, bytes]):
        with SessionLocal.begin() as s:
            s.add_all(DatasetFile(dataset_id=_checked(dataset_id), name=n, content=c) for n, c in files.items())

    def read(self, dataset_id: str, name: str) -> bytes:
        with SessionLocal() as s:
            found = s.get(DatasetFile, (_checked(dataset_id), name))
        if not found:
            raise FileNotFoundError(name)
        return found.content

    def names(self, dataset_id: str) -> list[str]:
        with SessionLocal() as s:
            return list(s.scalars(select(DatasetFile.name).where(DatasetFile.dataset_id == _checked(dataset_id))))

    def remove(self, dataset_id: str, names: list[str]):
        with SessionLocal.begin() as s:
            s.execute(delete_rows(DatasetFile).where(DatasetFile.dataset_id == _checked(dataset_id), DatasetFile.name.in_(names)))

    def remove_all(self, dataset_id: str):
        with SessionLocal.begin() as s:
            s.execute(delete_rows(DatasetFile).where(DatasetFile.dataset_id == _checked(dataset_id)))


files = Database() if config.FILES_IN_DATABASE else Disk()


def save_original(dataset_id: str, content: bytes, ext: str):
    files.write(dataset_id, {f"original{ext}": content})


def original(dataset_id: str) -> bytes:
    return files.read(dataset_id, next(n for n in files.names(dataset_id) if n.startswith("original.")))


def save_clean(dataset_id: str, revision: str, df: pd.DataFrame, types: dict):
    table = gzip.compress(df.to_csv(index=False).encode("utf-8"), compresslevel=1)
    files.write(dataset_id, {f"clean-{revision}.csv.gz": table, f"clean-{revision}.json": json.dumps(types).encode("utf-8")})


@lru_cache(maxsize=16)
def load_clean(dataset_id: str, revision: str) -> pd.DataFrame:
    """Shared between requests: callers must not modify it."""
    types = json.loads(files.read(dataset_id, f"clean-{revision}.json"))
    kinds = {"integer": "Int64", "number": "float64", "text": "object"}
    # Only a truly empty cell is missing: a label such as "NA" that survived cleaning must stay text.
    df = pd.read_csv(io.BytesIO(files.read(dataset_id, f"clean-{revision}.csv.gz")), compression="gzip", dtype={c: kinds.get(t, "object") for c, t in types.items()}, encoding="utf-8",
                     keep_default_na=False, na_values=[""], skip_blank_lines=False)
    for c, t in types.items():
        if t == "date":
            df[c] = pd.to_datetime(df[c], format="ISO8601").astype("datetime64[ns]")
    return df


def drop_other_revisions(dataset_id: str, keep: str):
    files.remove(dataset_id, [n for n in files.names(dataset_id) if n.startswith("clean-") and not n.startswith(f"clean-{keep}.")])


def delete(dataset_id: str):
    files.remove_all(dataset_id)
    load_clean.cache_clear()  # deleted data must not stay in memory
