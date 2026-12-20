# -*- coding: utf-8 -*-
"""Read CSV / XLSX / XLS export files into rows and find the header row.

Report exports from Busy and Zoho Books start with title rows (company name, report
name, period) before the real header, so the header is found by scoring rows against
the known column names of each file kind (see ``profiles.py``).
"""
import csv
import io

from .parsing import norm

MAX_HEADER_SCAN = 30


class FileFormatError(ValueError):
    pass


def _decode(data):
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16")
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _read_csv(data):
    text = _decode(data)
    sample = "\n".join(text.splitlines()[:50])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    return [row for row in csv.reader(io.StringIO(text), delimiter=delimiter)]


def _read_xlsx(data):
    try:
        import openpyxl
    except ImportError:  # pragma: no cover - openpyxl ships with Odoo
        raise FileFormatError("Reading .xlsx files needs the Python package openpyxl.")
    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    sheet = book.worksheets[0]
    rows = [list(row) for row in sheet.iter_rows(values_only=True)]
    book.close()
    return rows


def _read_xls(data):
    try:
        import xlrd
    except ImportError:  # pragma: no cover
        raise FileFormatError("Reading .xls files needs the Python package xlrd; save as .xlsx or .csv.")
    book = xlrd.open_workbook(file_contents=data)
    sheet = book.sheet_by_index(0)
    rows = []
    for r in range(sheet.nrows):
        row = []
        for c in range(sheet.ncols):
            cell = sheet.cell(r, c)
            if cell.ctype == xlrd.XL_CELL_DATE:
                row.append(xlrd.xldate.xldate_as_datetime(cell.value, book.datemode))
            else:
                row.append(cell.value)
        rows.append(row)
    return rows


def read_rows(data, filename=""):
    """Return the file's first sheet as a list of rows (lists of cell values)."""
    if not data:
        return []
    name = (filename or "").lower()
    if data[:4] == b"PK\x03\x04" or name.endswith((".xlsx", ".xlsm")):
        return _read_xlsx(data)
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" or name.endswith(".xls"):
        return _read_xls(data)
    return _read_csv(data)


def detect_header(rows, profile, overrides=None):
    """Find the header row and map fields to column indexes.

    :param profile: ``{field: [synonym, ...]}`` in priority order.
    :param overrides: ``{field: header text}`` chosen by the user; wins over synonyms.
    :returns: ``(header_index, {field: column}, header_cells)``; header_index is -1 if no
              row scores at least two fields (or one, for single-column overrides).
    """
    overrides = {f: norm(h) for f, h in (overrides or {}).items() if h}
    synonyms = {field: {norm(s) for s in names} for field, names in profile.items()}
    best = (-1, {}, [])
    best_score = 0
    for index, row in enumerate(rows[:MAX_HEADER_SCAN]):
        cells = [norm(c) for c in row]
        mapping = {}
        used = set()
        for field, header in overrides.items():
            if header in cells:
                col = cells.index(header)
                mapping[field] = col
                used.add(col)
        for field, names in synonyms.items():
            if field in mapping:
                continue
            for col, cell in enumerate(cells):
                if col not in used and cell and cell in names:
                    mapping[field] = col
                    used.add(col)
                    break
        score = len(mapping)
        if score > best_score:
            best_score = score
            best = (index, mapping, [str(c) if c is not None else "" for c in row])
    if best_score < 2 and not overrides:
        return -1, {}, []
    return best


def iter_records(rows, header_index, mapping):
    """Yield ``(row_number, {field: value})`` for data rows below the header.

    ``row_number`` is 1-based, as a spreadsheet shows it. Blank rows are skipped.
    """
    for offset, row in enumerate(rows[header_index + 1:], start=header_index + 2):
        if not any(c not in (None, "") and str(c).strip() for c in row):
            continue
        record = {}
        for field, col in mapping.items():
            record[field] = row[col] if col < len(row) else None
        yield offset, record
