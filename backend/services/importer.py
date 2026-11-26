"""Bounded CSV/XLSX parsing, followed by whole-file validation."""

import csv
import io
import re
import zipfile
from xml.etree import ElementTree
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_ROWS = 10_000
MAX_COLUMNS = 100
MAX_XLSX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_XLSX_ENTRIES = 1_000
REQUIRED_COLUMNS = ("source_cpse", "source_material_code", "description")
COLUMNS = (*REQUIRED_COLUMNS, "category", "uom")
csv.field_size_limit(MAX_UPLOAD_BYTES)


class ImportValidationError(ValueError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _check_workbook_archive(content: bytes) -> None:
    """Inspect actual decompressed bytes before openpyxl parses any XML."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_XLSX_ENTRIES:
            raise ImportValidationError("Workbook contains too many archive entries.", 413)
        if sum(entry.file_size for entry in entries) > MAX_XLSX_UNCOMPRESSED_BYTES:
            raise ImportValidationError("Decompressed workbook exceeds 50 MB.", 413)
        if len({entry.filename for entry in entries}) != len(entries):
            raise ImportValidationError("Workbook contains duplicate archive entries.")
        total = 0
        for entry in entries:
            if entry.flag_bits & 1:
                raise ImportValidationError("Encrypted workbooks are not supported.")
            with archive.open(entry) as stream:
                tail = b""
                while chunk := stream.read(64 * 1024):
                    total += len(chunk)
                    if total > MAX_XLSX_UNCOMPRESSED_BYTES:
                        raise ImportValidationError("Decompressed workbook exceeds 50 MB.", 413)
                    # Reject entity declarations, including UTF-16/32 XML encodings.
                    scan = (tail + chunk).replace(b"\x00", b"").upper()
                    if b"<!DOCTYPE" in scan or b"<!ENTITY" in scan:
                        raise ImportValidationError("XML entity declarations are not allowed.")
                    tail = chunk[-64:]
        # Inspect sparse cell coordinates too: bounded openpyxl iteration must
        # never silently discard a value stored beyond the supported columns.
        for entry in entries:
            if entry.filename.startswith("xl/worksheets/") and entry.filename.endswith(".xml"):
                with archive.open(entry) as stream:
                    for _, element in ElementTree.iterparse(stream, events=("end",)):
                        if element.tag.rsplit("}", 1)[-1] == "c":
                            coordinate = element.attrib.get("r", "")
                            match = re.fullmatch(r"([A-Z]+)([1-9][0-9]*)", coordinate)
                            if not match:
                                raise ImportValidationError("Workbook contains an invalid cell coordinate.")
                            column = 0
                            for letter in match[1]:
                                column = column * 26 + ord(letter) - ord("A") + 1
                            if column > MAX_COLUMNS:
                                raise ImportValidationError("Files may contain at most 100 columns.")
                            if int(match[2]) > MAX_ROWS + 1:
                                raise ImportValidationError("Files may contain at most 10,000 data rows.", 413)
                        element.clear()


def _cell_text(cell) -> str:
    value = cell.value
    if value is None:
        return ""
    if cell.data_type in ("f", "e"):
        raise ImportValidationError("Excel formulas and error cells are not supported; use plain values.")
    if isinstance(value, (date, datetime, bool)):
        raise ImportValidationError("Excel material fields must contain text or numbers, not dates or booleans.")
    if isinstance(value, (int, float)):
        # Excel may store 00042 as the number 42 with a '00000' display format.
        if re.fullmatch(r"0+", cell.number_format) and float(value).is_integer():
            return format(int(value), f"0{len(cell.number_format)}d")
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
    return str(value)


def _xlsx_rows(content: bytes) -> list[list[str]]:
    _check_workbook_archive(content)
    workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False, keep_links=False)
    try:
        if len(workbook.worksheets) != 1:
            raise ImportValidationError("Upload a workbook containing exactly one worksheet.")
        sheet = workbook.worksheets[0]
        # Ignore misleading dimensions; bounded iteration checks actual cells.
        sheet.reset_dimensions()
        rows = []
        for cells in sheet.iter_rows(max_col=MAX_COLUMNS + 1):
            if len(rows) >= MAX_ROWS + 1:
                raise ImportValidationError("Files may contain at most 10,000 data rows.", 413)
            row = [_cell_text(cell) for cell in cells]
            while row and row[-1] == "":
                row.pop()
            if len(row) > MAX_COLUMNS:
                raise ImportValidationError("Files may contain at most 100 columns.")
            rows.append(row)
        return rows
    finally:
        workbook.close()


def _csv_rows(content: bytes) -> list[list[str]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportValidationError("CSV files must use UTF-8 encoding.") from exc
    rows = []
    for row in csv.reader(io.StringIO(text, newline=""), strict=True):
        if len(rows) >= MAX_ROWS + 1:
            raise ImportValidationError("Files may contain at most 10,000 data rows.", 413)
        if len(row) > MAX_COLUMNS:
            raise ImportValidationError("Files may contain at most 100 columns.")
        rows.append(row)
    return rows


def parse_materials(content: bytes, filename: str) -> list[dict]:
    if len(content) > MAX_UPLOAD_BYTES:
        raise ImportValidationError("Upload exceeds 5 MB.", 413)
    if not content:
        raise ImportValidationError("The uploaded file is empty.")
    extension = Path(filename).suffix.lower()
    if extension not in (".csv", ".xlsx"):
        raise ImportValidationError("Only .csv and .xlsx files are supported.", 415)
    try:
        rows = _csv_rows(content) if extension == ".csv" else _xlsx_rows(content)
    except ImportValidationError:
        raise
    except Exception as exc:
        # Parser details are not helpful to API clients and may reveal internals.
        raise ImportValidationError("The file is malformed or is not a valid CSV/XLSX file.") from exc
    if len(rows) < 2:
        raise ImportValidationError("The file must contain a header and at least one data row.")
    headers = [header.strip() for header in rows[0]]
    if not all(headers) or len(set(headers)) != len(headers):
        raise ImportValidationError("Column names must be nonempty and unique.")
    missing = set(REQUIRED_COLUMNS) - set(headers)
    if missing:
        raise ImportValidationError("Missing required columns: " + ", ".join(sorted(missing)))
    errors = []
    records = []
    for row_number, row in enumerate(rows[1:], start=2):
        # XLSX omits empty trailing cells; CSV must explicitly match its header.
        if extension == ".xlsx" and len(row) < len(headers):
            row += [""] * (len(headers) - len(row))
        if len(row) != len(headers):
            error = f"Row {row_number}: column count does not match the header."
        elif any("\x00" in value for value in row):
            error = f"Row {row_number}: NUL characters are not allowed."
        else:
            record = dict(zip(headers, row))
            empty = [name for name in REQUIRED_COLUMNS if not record[name].strip()]
            error = f"Row {row_number}: required values missing: {', '.join(empty)}." if empty else None
            if not error:
                records.append({name: record.get(name) or None for name in COLUMNS})
        if error and len(errors) < 20:
            errors.append(error)
    if errors:
        raise ImportValidationError("Validation failed (first 20 errors): " + " ".join(errors))
    # Pandas provides a consistent table without type inference or NA conversion.
    return pd.DataFrame(records, columns=COLUMNS, dtype=object).to_dict(orient="records")
