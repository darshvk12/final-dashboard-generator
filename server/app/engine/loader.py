"""Read an uploaded CSV/Excel file into a table of raw cells, without guessing types."""
from __future__ import annotations

import csv
import datetime as dt
import io
import zipfile

import pandas as pd

TEXT_TYPES, SHEET_TYPES = (".csv", ".txt", ".tsv"), (".xlsx", ".xlsm")
FILE_TYPES = TEXT_TYPES + SHEET_TYPES
UNREADABLE = "Upload a CSV or XLSX file. Older .xls files need to be saved as .xlsx first."
MAX_COLUMNS = 200
MAX_UNZIPPED = 400 * 1024 * 1024


class LoadError(ValueError):
    """The file cannot be used; the message is safe to show to the user."""


def _decode(content: bytes) -> str:
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return content.decode("utf-16", errors="replace")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1")


def _delimiter(text: str) -> str:
    """The delimiter that splits the first lines into the most consistent columns."""
    sample = "\n".join(text.splitlines()[:50])
    best, best_score = ",", 0.0
    for d in (",", ";", "\t", "|"):
        widths = [len(r) for r in csv.reader(io.StringIO(sample), delimiter=d) if any(c.strip() for c in r)]
        if not widths:
            continue
        common = max(set(widths), key=widths.count)
        score = (common - 1) * widths.count(common) / len(widths)
        if score > best_score:
            best, best_score = d, score
    return best


def _blank(v) -> bool:
    return v is None or (isinstance(v, float) and v != v) or (isinstance(v, str) and not v.strip())


def _read_csv(content: bytes, max_rows: int) -> list[list]:
    if b"\x00" in content[:4096] and content[:2] not in (b"\xff\xfe", b"\xfe\xff"):
        raise LoadError("This doesn't look like a text CSV file. Export it again as CSV or XLSX.")
    csv.field_size_limit(1_000_000)
    text = _decode(content)
    rows = []
    try:
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text)):
            if any(c.strip() for c in row):
                rows.append(row)
                if len(rows) > max_rows + 25:
                    raise LoadError(f"This file has more than {max_rows:,} rows, the limit on your plan.")
    except csv.Error as e:
        raise LoadError(f"The CSV file is malformed: {e}") from e
    return rows


def _read_xlsx(content: bytes, max_rows: int) -> tuple[list[list], str, list[str]]:
    from openpyxl import load_workbook

    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise LoadError("This workbook is too large once unpacked.")
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except LoadError:
        raise
    except Exception as e:
        raise LoadError("This Excel file can't be opened. It may be corrupt or password protected.") from e
    best, best_name, best_cells, names = [], "", -1, []
    try:
        for ws in wb.worksheets:
            names.append(ws.title)
            rows, cells = [], 0
            for row in ws.iter_rows(values_only=True):
                filled = sum(not _blank(v) for v in row)
                if filled:
                    rows.append(list(row))
                    cells += filled
                    if len(rows) > max_rows + 25:
                        raise LoadError(f"Sheet '{ws.title}' has more than {max_rows:,} rows, the limit on your plan.")
            if cells > best_cells:
                best, best_name, best_cells = rows, ws.title, cells
    finally:
        wb.close()
    return best, best_name, names


def _header_index(rows: list[list]) -> int:
    """Skip title lines above the real header: the first row about as wide as the table."""
    head = rows[:25]
    filled = [sum(not _blank(v) for v in r) for r in head]
    widest = max(filled)
    for i, n in enumerate(filled):
        if n >= max(1, 0.8 * widest):
            return i
    return 0


def load_table(content: bytes, filename: str, max_rows: int = 1_000_000) -> tuple[pd.DataFrame, list[dict]]:
    """Return (raw table of object cells, notes about what was read)."""
    if not content:
        raise LoadError("The file is empty.")
    notes: list[dict] = []
    name = filename.lower()
    if name.endswith(TEXT_TYPES):
        rows = _read_csv(content, max_rows)
    elif name.endswith(SHEET_TYPES):
        rows, sheet, sheets = _read_xlsx(content, max_rows)
        if len(sheets) > 1:
            others = ", ".join(s for s in sheets if s != sheet)
            notes.append({"action": "sheet", "column": None, "count": 1, "level": "warning",
                          "detail": f"Used sheet '{sheet}', the one with the most data. Not used: {others}."})
    else:
        raise LoadError(UNREADABLE)
    if not rows:
        raise LoadError("The file has no data in it.")

    h = _header_index(rows)
    if h:
        notes.append({"action": "title_rows", "column": None, "count": h, "level": "info",
                      "detail": f"Skipped {h} title line(s) above the column headers."})
    header, body = rows[h], rows[h + 1:]
    if not body:
        raise LoadError("The file has column headers but no rows under them.")
    if len(body) > max_rows:
        raise LoadError(f"This file has {len(body):,} rows. Your plan allows {max_rows:,}.")

    width = len(header)
    extra = sum(any(not _blank(v) for v in r[width:]) for r in body)
    if extra:
        width = max(len(r) for r in body)
        notes.append({"action": "ragged_rows", "column": None, "count": extra, "level": "warning",
                      "detail": f"{extra} row(s) had more values than there are headers. The extra values were kept in unnamed columns."})
    if width > MAX_COLUMNS:
        raise LoadError(f"The file has {width} columns. The limit is {MAX_COLUMNS}.")

    seen: dict[str, int] = {}
    names = []
    for i in range(width):
        v = header[i] if i < len(header) else None
        if isinstance(v, (dt.datetime, dt.date)):
            v = v.strftime("%Y-%m-%d")
        base = " ".join(str(v).split()) if not _blank(v) else f"Column {i + 1}"
        # Brackets and quotes would break DAX references such as 'Data'[Column].
        base = base.replace("[", "(").replace("]", ")").replace('"', "")[:100] or f"Column {i + 1}"
        key, n = base.lower(), 2
        name_i = base
        while key in seen:
            name_i = f"{base} {n}"
            key, n = name_i.lower(), n + 1
        seen[key] = 1
        names.append(name_i)
    body = [(r + [None] * (width - len(r)))[:width] for r in body]
    return pd.DataFrame(body, columns=names, dtype=object), notes
