"""Dataset files, in Supabase, on disk or in the database: the original upload and the cleaned table."""
from __future__ import annotations

import datetime as dt
import gzip
import io
import json
import logging
import re
import shutil
import threading
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path

import httpx
import pandas as pd
from sqlalchemy import delete as delete_rows
from sqlalchemy import select, update

from . import config
from .db import Dataset, DatasetFile, SessionLocal, StoredFolder, new_id, now

log = logging.getLogger("dashgen")


class StorageError(Exception):
    """File storage can't be reached or refused. The message is safe to show."""


def _checked(dataset_id: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{32}", dataset_id):
        raise ValueError("bad dataset id")
    return dataset_id


class Memory:
    """The tables used last. Everyone who asks for one while it is being loaded waits for that one load."""

    def __init__(self, tables: int = 16, cells: int = 30_000_000):
        self.tables, self.cells = tables, cells
        self.held: OrderedDict[tuple[str, str, str], pd.DataFrame] = OrderedDict()
        self.turns: dict[tuple[str, str, str], threading.Lock] = {}
        self.lock, self.forgotten = threading.Lock(), 0

    def get(self, key: tuple[str, str, str], load: Callable[[], pd.DataFrame]) -> pd.DataFrame:
        with self.lock:
            if key in self.held:
                self.held.move_to_end(key)
                return self.held[key].copy(deep=False)
            turn = self.turns.setdefault(key, threading.Lock())
        with turn:
            with self.lock:
                if key in self.held:
                    return self.held[key].copy(deep=False)
                before = self.forgotten
            try:
                table = load()
                with self.lock:
                    if before == self.forgotten:        # otherwise it may have been deleted meanwhile
                        self._hold(key, table)
            finally:
                with self.lock:
                    self.turns.pop(key, None)
        return table.copy(deep=False)

    def put(self, key: tuple[str, str, str], table: pd.DataFrame):
        with self.lock:
            self._hold(key, table)

    def _hold(self, key, table):
        self.held[key] = table
        self.held.move_to_end(key)
        while len(self.held) > 1 and (len(self.held) > self.tables or sum(t.size for t in self.held.values()) > self.cells):
            self.held.popitem(last=False)

    def forget(self, dataset_id: str | None = None, keep: str | None = None):
        """Drop one dataset, except the revision to keep, or everything."""
        with self.lock:
            self.forgotten += 1
            for key in [k for k in self.held if dataset_id in (None, k[0]) and k[1] != keep]:
                del self.held[key]


memory = Memory()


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


class Supabase:
    """A private Supabase Storage bucket. `older` is where files were kept before, so datasets made then still open."""

    def __init__(self, url: str, key: str, bucket: str, older=None, transport=None):
        self.base, self.bucket, self.older = f"{url}/storage/v1", bucket, older
        # The older kind of key is a token and has to be sent as one too.
        headers = {"apikey": key, **({"Authorization": f"Bearer {key}"} if key.startswith("eyJ") else {})}
        self.http = httpx.Client(headers=headers, timeout=httpx.Timeout(60, connect=10), transport=transport or httpx.HTTPTransport(retries=2))

    def _call(self, method: str, path: str, **kw) -> httpx.Response:
        try:
            r = self.http.request(method, f"{self.base}/{path}", **kw)
        except httpx.HTTPError as e:
            log.error("Supabase storage: %s %s", method, type(e).__name__)
            raise StorageError("File storage can't be reached right now. Try again in a minute.") from None
        if r.is_success:
            return r
        try:
            told = r.json()
        except ValueError:
            told = {}
        # Supabase answers 400 and puts the real status in the body.
        status = str(told.get("statusCode") or r.status_code) if isinstance(told, dict) else str(r.status_code)
        if status == "404":
            raise FileNotFoundError(path)
        log.error("Supabase storage: %s answered %s (%s)", method, r.status_code, status)
        if status == "413":
            raise StorageError("This file is too large to store. Try a smaller one.")
        raise StorageError("File storage isn't working right now. Try again in a minute.")

    def _path(self, dataset_id: str, name: str) -> str:
        return f"{self.bucket}/{_checked(dataset_id)}/{name}"

    def write(self, dataset_id: str, files: dict[str, bytes]):
        for name, content in files.items():
            self._call("POST", f"object/{self._path(dataset_id, name)}", content=content, headers={"Content-Type": "application/octet-stream", "x-upsert": "true"})

    def read(self, dataset_id: str, name: str) -> bytes:
        try:
            return self._call("GET", f"object/authenticated/{self._path(dataset_id, name)}").content
        except FileNotFoundError:
            if not self.older:
                raise
            return self.older.read(dataset_id, name)

    def _own(self, dataset_id: str) -> list[str]:
        found = self._call("POST", f"object/list/{self.bucket}", json={"prefix": _checked(dataset_id), "limit": 1000, "offset": 0}).json()
        return [f["name"] for f in found]

    def names(self, dataset_id: str) -> list[str]:
        own = self._own(dataset_id)
        return own + [n for n in (self.older.names(dataset_id) if self.older else []) if n not in own]

    def _drop(self, dataset_id: str, names: list[str]):
        if names:
            self._call("DELETE", f"object/{self.bucket}", json={"prefixes": [f"{_checked(dataset_id)}/{n}" for n in names]})

    def remove(self, dataset_id: str, names: list[str]):
        if self.older:
            self.older.remove(dataset_id, names)
        self._drop(dataset_id, names)

    def remove_all(self, dataset_id: str):
        if self.older:
            self.older.remove_all(dataset_id)
        self._drop(dataset_id, self._own(dataset_id))

    def upload_url(self, dataset_id: str, name: str) -> str:
        """An address that takes this one file, once, without the key. Supabase keeps it open for two hours."""
        return self.base + self._call("POST", f"object/upload/sign/{self._path(dataset_id, name)}").json()["url"]

    def set_up(self, max_mb: int) -> str:
        """Create the bucket, or bring an existing one in line: private, with the upload limit."""
        rules = {"id": self.bucket, "name": self.bucket, "public": False, "file_size_limit": max_mb * 1024 * 1024}
        try:
            self._call("GET", f"bucket/{self.bucket}")
        except FileNotFoundError:
            self._call("POST", "bucket", json=rules)
            return "created"
        self._call("PUT", f"bucket/{self.bucket}", json=rules)
        return "ready"


files = Database() if config.FILES_IN_DATABASE else Disk()
if config.SUPABASE_URL:
    files = Supabase(config.SUPABASE_URL, config.SUPABASE_SECRET_KEY, config.SUPABASE_BUCKET, older=files)

# Longer than an upload address stays open, so nothing can arrive after the last look.
UPLOAD_LIFE = dt.timedelta(hours=3)


def start_upload(user_id: str, ext: str) -> tuple[str, str]:
    """Reserve a folder for the browser to send one file to."""
    folder = new_id()
    url = files.upload_url(folder, f"original{ext}")
    with SessionLocal.begin() as s:
        s.add(StoredFolder(id=folder, user_id=user_id, ext=ext))
    return folder, url


def claim_upload(folder: str, user_id: str) -> str | None:
    """The file's extension, once: a second call, another person or a late one gets None."""
    with SessionLocal.begin() as s:
        return s.scalar(update(StoredFolder).where(StoredFolder.id == folder, StoredFolder.user_id == user_id, StoredFolder.used.is_(False),
                                                   StoredFolder.created_at > now() - UPLOAD_LIFE).values(used=True).returning(StoredFolder.ext))


def forget_uploads(user_id: str):
    """Remove what a closed account was still sending. The rows stay for tidy, without the account's id."""
    if not isinstance(files, Supabase):
        return
    with SessionLocal.begin() as s:
        ids = s.scalars(select(StoredFolder.id).where(StoredFolder.user_id == user_id)).all()
        s.execute(update(StoredFolder).where(StoredFolder.user_id == user_id).values(user_id="", used=True))
    for i in ids:
        delete(i)


def tidy():
    """Remove files left by uploads nobody finished and by deletions that failed. Runs when someone uploads."""
    if not isinstance(files, Supabase):
        return
    with SessionLocal() as s:
        old = s.scalars(select(StoredFolder.id).where(StoredFolder.created_at < now() - UPLOAD_LIFE).order_by(StoredFolder.created_at).limit(10)).all()
        in_use = set(s.scalars(select(Dataset.id).where(Dataset.id.in_(old))))
    try:
        for i in old:
            if i not in in_use:
                files.remove_all(i)
            with SessionLocal.begin() as s:
                s.execute(delete_rows(StoredFolder).where(StoredFolder.id == i))
    except StorageError:
        pass  # logged; tried again next time


def save_original(dataset_id: str, content: bytes, ext: str):
    files.write(dataset_id, {f"original{ext}": content})


def original(dataset_id: str) -> bytes:
    return files.read(dataset_id, next(n for n in files.names(dataset_id) if n.startswith("original.")))


def _pack(df: pd.DataFrame) -> bytes:
    return gzip.compress(df.to_csv(index=False).encode("utf-8"), compresslevel=1)


def _unpack(content: bytes, types: dict) -> pd.DataFrame:
    kinds = {"integer": "Int64", "number": "float64", "text": "object"}
    # Only a truly empty cell is missing: a label such as "NA" that survived cleaning must stay text.
    df = pd.read_csv(io.BytesIO(content), compression="gzip", dtype={c: kinds.get(t, "object") for c, t in types.items()}, encoding="utf-8",
                     keep_default_na=False, na_values=[""], skip_blank_lines=False)
    for c in df.columns:
        if types[c] == "date":
            df[c] = pd.to_datetime(df[c], format="ISO8601").astype("datetime64[ns]")
    return df


def save_clean(dataset_id: str, revision: str, df: pd.DataFrame, types: dict, used: list[str] | None = None) -> pd.DataFrame:
    """Keep the cleaned table. Columns the charts never use, such as comments, go in a file of their own, as they are most of the size.

    Returns the columns the charts use, exactly as load_used will.
    """
    later = [c for c in df.columns if c not in used] if used else []
    main = _pack(df.drop(columns=later))
    about = {"columns": list(df.columns), "types": types, "later": later}
    files.write(dataset_id, {f"clean-{revision}.csv.gz": main, **({f"clean-{revision}.later.csv.gz": _pack(df[later])} if later else {}),
                             f"clean-{revision}.json": json.dumps(about).encode("utf-8")})
    return _unpack(main, types)


def _about(dataset_id: str, revision: str) -> dict:
    about = json.loads(files.read(dataset_id, f"clean-{revision}.json"))
    # Files saved before the table was split hold only the types.
    return about if isinstance(about.get("columns"), list) else {"columns": list(about), "types": about, "later": []}


def load_used(dataset_id: str, revision: str) -> pd.DataFrame:
    """The columns the charts use. Not kept in memory: callers keep what they make of it."""
    return _unpack(files.read(dataset_id, f"clean-{revision}.csv.gz"), _about(dataset_id, revision)["types"])


def load_clean(dataset_id: str, revision: str) -> pd.DataFrame:
    """The whole cleaned table."""
    def load():
        about = _about(dataset_id, revision)
        df = _unpack(files.read(dataset_id, f"clean-{revision}.csv.gz"), about["types"])
        if about["later"]:
            df = pd.concat([df, _unpack(files.read(dataset_id, f"clean-{revision}.later.csv.gz"), about["types"])], axis=1)[about["columns"]]
        return df
    return memory.get((dataset_id, revision, "table"), load)


def drop_other_revisions(dataset_id: str, keep: str):
    memory.forget(dataset_id, keep)
    files.remove(dataset_id, [n for n in files.names(dataset_id) if n.startswith("clean-") and not n.startswith(f"clean-{keep}.")])


def delete(dataset_id: str):
    memory.forget(dataset_id)  # deleted data must not stay in memory
    try:
        files.remove_all(dataset_id)
    except StorageError:
        # The dataset is already gone from the person's list, so finish the job later.
        with SessionLocal.begin() as s:
            if not s.get(StoredFolder, dataset_id):
                s.add(StoredFolder(id=dataset_id, used=True, created_at=now() - UPLOAD_LIFE))


if __name__ == "__main__":
    if not isinstance(files, Supabase):
        raise SystemExit("Supabase isn't set up. Fill in SUPABASE_URL and SUPABASE_SECRET_KEY in server/.env and save the file.")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.ERROR)
    test = "0" * 32
    try:
        state = files.set_up(config.MAX_UPLOAD_MB)
        files.remove_all(test)
        reply = httpx.put(files.upload_url(test, "original.csv"), content=b"ok", headers={"Content-Type": "application/octet-stream"}, timeout=30)
        works = reply.is_success and files.read(test, "original.csv") == b"ok"
        files.remove_all(test)
    except (StorageError, FileNotFoundError, httpx.HTTPError) as e:
        raise SystemExit(f"Supabase did not accept the test: {e} 401 or 403 means the secret key is wrong. "
                         "413 means MAX_UPLOAD_MB is above the project's own limit, which is 50 on the free plan.") from None
    if not works:
        raise SystemExit(f"The test upload was refused ({reply.status_code}).")
    print(f"Supabase is working. The private bucket '{config.SUPABASE_BUCKET}' is {state} and takes files up to {config.MAX_UPLOAD_MB} MB.")
