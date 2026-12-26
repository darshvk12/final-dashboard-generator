"""The cleaned table as an Excel workbook, with real numbers and dates.

The file is written directly: openpyxl took two minutes for a table this does in seconds.
"""
from __future__ import annotations

import io
import re
import zipfile
from xml.sax.saxutils import escape

import numpy as np
import pandas as pd

MAX_CELLS, MAX_ROWS = 5_000_000, 1_048_575      # a request's time limit, and Excel's own (one row is the header)
LONGEST = 32_767            # characters Excel allows in one cell
CHUNK = 20_000
_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_CODE = re.compile(r"_(?=x[0-9A-Fa-f]{4}_)")    # Excel would read _x0041_ as the letter A
_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACK = "http://schemas.openxmlformats.org/package/2006"
_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
PARTS = {
    "[Content_Types].xml": f'<Types xmlns="{_PACK}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                           f'<Override PartName="/xl/workbook.xml" ContentType="{_TYPE}.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{_TYPE}.worksheet+xml"/>'
                           f'<Override PartName="/xl/styles.xml" ContentType="{_TYPE}.styles+xml"/></Types>',
    "_rels/.rels": f'<Relationships xmlns="{_PACK}/relationships"><Relationship Id="rId1" Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
    "xl/workbook.xml": f'<workbook xmlns="{_MAIN}" xmlns:r="{_REL}"><sheets><sheet name="Cleaned data" sheetId="1" r:id="rId1"/></sheets></workbook>',
    "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{_PACK}/relationships"><Relationship Id="rId1" Type="{_REL}/worksheet" Target="worksheets/sheet1.xml"/>'
                                  f'<Relationship Id="rId2" Type="{_REL}/styles" Target="styles.xml"/></Relationships>',
    # Cell styles: 0 plain, 1 header, 2 date, 3 date and time
    "xl/styles.xml": f'<styleSheet xmlns="{_MAIN}"><numFmts count="2"><numFmt numFmtId="164" formatCode="yyyy\\-mm\\-dd"/><numFmt numFmtId="165" formatCode="yyyy\\-mm\\-dd\\ hh:mm:ss"/></numFmts>'
                     '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                     '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
                     '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                     '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
                     '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
                     '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>',
}


def too_big(rows: int, columns: int) -> bool:
    return rows > MAX_ROWS or rows * columns > MAX_CELLS


def _letters(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _text(v, style: str = "") -> str:
    """Always marked as text, so nothing from a file can run as a formula."""
    s = _CODE.sub("_x005F_", _BAD.sub("", str(v).replace("\r\n", "\n")))
    if len(s) > LONGEST // 2:       # Excel counts an emoji as two
        s = s.encode("utf-16-le")[:LONGEST * 2].decode("utf-16-le", "ignore")
    return f'{style} t="inlineStr"><is><t xml:space="preserve">{escape(s)}</t></is></c>'


def _cells(s: pd.Series, field: dict) -> list[str | None]:
    """What follows the cell's address, or None for an empty cell."""
    empty = s.isna().to_numpy()
    if field["type"] == "date":
        full = bool(field.get("has_time"))
        days = (s - pd.Timestamp("1899-12-30")) / pd.Timedelta(days=1)
        old = (s < pd.Timestamp("1900-03-01")).to_numpy()       # Excel has no dates before 1900, and miscounts its first two months
        style, words = (' s="3"', "%Y-%m-%d %H:%M:%S") if full else (' s="2"', "%Y-%m-%d")
        return [None if e else _text(v.strftime(words)) if o else f"{style}><v>{d!r}</v></c>" for e, o, v, d in zip(empty, old, s, days.to_numpy(dtype=float, na_value=np.nan).tolist())]
    if field["type"] in ("integer", "number"):
        # Excel keeps 15 digits, so a longer whole number would be changed
        return [None if e or v in (float("inf"), float("-inf")) else _text(v) if isinstance(v, int) and abs(v) >= 10 ** 15 else f"><v>{v!r}</v></c>" for e, v in zip(empty, s.astype(object).tolist())]
    known: dict = {}
    return [None if e else known.get(v) or known.setdefault(v, _text(v)) for e, v in zip(empty, s.astype(object).tolist())]


def _sheet(df: pd.DataFrame, model: dict):
    fields = {f["name"]: f for f in model["fields"]}
    letters = [_letters(i) for i in range(1, df.shape[1] + 1)]
    yield (f'{_HEAD}<worksheet xmlns="{_MAIN}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>')
    for i, c in enumerate(df.columns, 1):
        longest = df[c].head(200).map(lambda v: len(str(v)), na_action="ignore").max() if len(df) else 0
        yield f'<col min="{i}" max="{i}" width="{min(45, max(11, len(str(c)) + 4, 0 if pd.isna(longest) else int(longest) + 2))}" customWidth="1"/>'
    yield '</cols><sheetData><row r="1">' + "".join(f'<c r="{a}1"' + _text(c, ' s="1"') for a, c in zip(letters, df.columns)) + "</row>"
    for start in range(0, len(df), CHUNK):
        part = df.iloc[start:start + CHUNK]
        columns = [_cells(part[c], fields.get(c, {"type": "text"})) for c in df.columns]
        yield "".join(f'<row r="{n}">' + "".join([f'<c r="{a}{n}"{v}' for a, v in zip(letters, row) if v is not None]) + "</row>" for n, row in enumerate(zip(*columns), start + 2))
    yield f'</sheetData><autoFilter ref="A1:{letters[-1]}{len(df) + 1}"/></worksheet>'


def workbook(df: pd.DataFrame, model: dict) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
        for name, xml in PARTS.items():
            z.writestr(name, _HEAD + xml)
        with z.open("xl/worksheets/sheet1.xml", "w", force_zip64=True) as f:
            for text in _sheet(df, model):
                f.write(text.encode("utf-8"))
    return out.getvalue()
