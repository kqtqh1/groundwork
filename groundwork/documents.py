"""Extract independently citable blocks from local uploads."""
import csv
from collections import Counter
import io
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.table import Table
from openpyxl import load_workbook
from pypdf import PdfReader
import xlrd

FORMATS = {".txt", ".md", ".csv", ".docx", ".xlsx", ".xls", ".pdf"}


class FileProblem(ValueError):
    pass


def decode(data):
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        text = data.decode(encoding)
    except UnicodeError as exc:
        raise FileProblem("Save the file as UTF-8 and try again.") from exc
    if "\0" in text:
        raise FileProblem("Expected a text file. Save it as UTF-8.")
    return text


def table_rows(rows, sheet=""):
    """Use the first nonempty row as headers and retain physical row numbers."""
    headers = None
    for number, cells in enumerate(rows, 1):
        if number > 10000:
            raise FileProblem("Choose a sheet with at most 10,000 rows.")
        values = [str(v).strip() if v is not None else "" for v in cells]
        if not any(values):
            continue
        if headers is None:
            headers = values
            counts = Counter(headers)
            continue
        fields = []
        for i, value in enumerate(values):
            if not value:
                continue
            label = headers[i] if i < len(headers) else ""
            if not label or counts[label] > 1:
                label = f"{label} [column {i+1}]".strip()
            fields.append(f"{label}: {value}")
        yield f"{sheet}Row {number}", " | ".join(fields)


def word_blocks(data):
    doc = Document(io.BytesIO(data))
    for i, item in enumerate(doc.iter_inner_content(), 1):
        if isinstance(item, Table):
            for n, row in enumerate(item.rows, 1):
                yield f"Table {i} · Row {n}", " | ".join(c.text for c in row.cells)
        else:
            yield f"Block {i}", item.text


def blocks(data, ext):
    if ext in {".docx", ".xlsx"}:
        with ZipFile(io.BytesIO(data)) as archive:
            if sum(info.file_size for info in archive.infolist()) > 64 * 1024**2:
                raise FileProblem("This document expands to more than 64 MiB. Upload a smaller copy.")
    if ext == ".pdf":
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted or len(reader.pages) > 150:
            raise FileProblem("Choose an unlocked, readable PDF with up to 150 pages.")
        for n, page in enumerate(reader.pages, 1):
            yield f"Page {n}", page.extract_text()
    elif ext in {".txt", ".md"}:
        yield "", decode(data)
    elif ext == ".docx":
        yield from word_blocks(data)
    elif ext == ".csv":
        for _, rows in sheets(data, ext):
            yield from table_rows(rows)
    elif ext in {".xlsx", ".xls"}:
        for title, rows in sheets(data, ext):
            yield from table_rows(rows, f"{title} · ")


def sheets(data, ext):
    """Yield (sheet title, row iterator) for each visible table. CSV has one untitled sheet."""
    if ext == ".csv":
        text = decode(data)
        try:
            dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        yield "", csv.reader(io.StringIO(text, newline=""), dialect, strict=True)
    elif ext == ".xlsx":
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try:
            for sheet in book.worksheets:
                if sheet.sheet_state == "visible":
                    yield sheet.title, sheet.values
        finally:
            book.close()
    elif ext == ".xls":
        with xlrd.open_workbook(file_contents=data, on_demand=True) as book:
            for sheet in book.sheets():
                if not sheet.visibility:
                    yield sheet.name, (sheet.row_values(i) for i in range(sheet.nrows))


def table_preview(data, ext, limit=2000):
    """Raw cells per visible sheet with physical row numbers, for display only."""
    result = []
    for title, rows in sheets(data, ext):
        table = dict(name=title, rows=[], truncated=False)
        for number, cells in enumerate(rows, 1):
            values = ["" if v is None else str(v) for v in cells]
            if not any(v.strip() for v in values):
                continue
            if len(table["rows"]) >= limit:
                table["truncated"] = True
                break
            table["rows"].append(dict(n=number, cells=values))
        result.append(table)
    return result


def extract(data, name):
    ext = Path(name).suffix.lower()
    if ext not in FORMATS:
        raise FileProblem("Choose a PDF, TXT, MD, DOCX, XLSX, XLS or CSV file.")
    result = []
    length = 0
    try:
        for location, text in blocks(data, ext):
            text = text.strip()
            if not text:
                continue
            length += len(text)
            if length > 1_000_000:
                raise FileProblem("Too much text. Upload a shorter document.")
            result.append((" ".join(location.splitlines()), text))
    except FileProblem:
        raise
    except Exception as exc:
        raise FileProblem(f"Cannot read this {ext[1:].upper()} file. Check its format and remove password protection.") from exc
    if not result:
        hint = "Scanned PDFs need OCR before upload." if ext == ".pdf" else "Check for readable text or data rows."
        raise FileProblem("No text found. " + hint)
    return result
