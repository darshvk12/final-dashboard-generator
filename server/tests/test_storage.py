import json
import threading
import time

import pandas as pd
import pytest

from app import storage
from app.db import new_id
from app.engine.cleaning import clean
from app.engine.loader import load_table


def test_saved_data_reads_back_identical():
    text = 'id,when,qty,price,note\n007,2024-01-05 13:45,3,0.1,"a ""quoted"", line\nbreak"\n008,2024-02-01 00:00,,0.30000000000000004,\n009,,5,2,é ₹\n'
    df, rep = clean(load_table(text.encode(), "t.csv")[0], {"fill_text": False})
    i, r = new_id(), new_id()
    storage.save_clean(i, r, df, rep["types"])
    back = storage.load_clean(i, r)
    for c in df.columns:
        assert [None if pd.isna(v) else v for v in back[c]] == [None if pd.isna(v) else v for v in df[c]], c


def test_empty_cells_in_a_single_column_keep_their_row():
    i = new_id()
    storage.save_clean(i, "one", pd.DataFrame({"a": ["x", None, "y"]}, dtype=object), {"a": "text"})
    assert len(storage.load_clean(i, "one")) == 3


@pytest.fixture
def reads(monkeypatch):
    """The files read from storage, in order."""
    seen, real = [], storage.files.read
    monkeypatch.setattr(storage.files, "read", lambda i, name: seen.append(name.split(".", 1)[1]) or real(i, name))
    return seen


TABLE = pd.DataFrame({"note": ["long, text", None, "NA"], "qty": pd.array([1, None, 3], dtype="Int64"), "more": ["a", "b", None], "region": ["N", "S", None]}).astype({"note": object, "more": object, "region": object})
TYPES = {"note": "text", "qty": "integer", "more": "text", "region": "text"}


def same(a, b):
    pd.testing.assert_frame_equal(a, b, check_dtype=False)


def test_long_text_is_kept_apart_and_put_back_in_place(reads):
    i = new_id()
    used = storage.save_clean(i, "one", TABLE, TYPES, ["qty", "region"])
    same(used, storage.load_used(i, "one"))
    assert list(used.columns) == ["qty", "region"] and "later.csv.gz" not in reads
    whole = storage.load_clean(i, "one")
    assert list(whole.columns) == list(TABLE.columns) and "later.csv.gz" in reads
    same(whole, TABLE)


def test_tables_saved_before_the_split_still_open():
    i = new_id()
    storage.files.write(i, {"clean-one.csv.gz": storage._pack(TABLE), "clean-one.json": json.dumps(TYPES).encode()})
    same(storage.load_clean(i, "one"), TABLE)
    same(storage.load_used(i, "one"), TABLE)


def test_requests_at_the_same_time_share_one_load():
    memory, loads = storage.Memory(), []

    def load():
        loads.append(1)
        time.sleep(.1)
        return TABLE
    got = []
    threads = [threading.Thread(target=lambda: got.append(memory.get(("a", "1", "table"), load))) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(loads) == 1 and len(got) == 6 and not memory.turns
    got[0]["qty"] = 0       # one request's changes never reach another
    same(memory.get(("a", "1", "table"), load), TABLE)


def test_memory_has_a_limit_and_forgets():
    memory = storage.Memory(tables=3, cells=TABLE.size * 2)
    for n in "abc":
        memory.put((n, "1", "table"), TABLE)
    assert [k[0] for k in memory.held] == ["b", "c"]
    memory.get(("d", "1", "table"), lambda: memory.forget("d") or TABLE)       # deleted while it was loading
    assert [k[0] for k in memory.held] == ["b", "c"]
    with pytest.raises(FileNotFoundError):
        memory.get(("e", "1", "table"), lambda: storage.files.read(new_id(), "none"))
    assert not memory.turns
    memory.put(("c", "2", "table"), TABLE)
    memory.forget("c", keep="2")
    assert ("c", "2", "table") in memory.held and ("c", "1", "table") not in memory.held
