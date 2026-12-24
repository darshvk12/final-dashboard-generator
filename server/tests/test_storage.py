import pandas as pd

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
