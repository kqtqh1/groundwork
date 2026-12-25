"""Schema and allowlisted analysis endpoints for uploaded spreadsheets."""
import csv
from pathlib import Path
from urllib.parse import quote
from zipfile import BadZipFile

from fastapi import APIRouter, HTTPException
import xlrd

from groundwork import research
from groundwork import spreadsheet

router = APIRouter()


def _original(key, name):
    """Same lookup as the download route in app.py: the stored original by its source address."""
    data = research.document(f"/api/files/{key}/{quote(name, safe='')}", original=True)
    if not data:
        raise HTTPException(404, "File unavailable.")
    ext = Path(name).suffix.lower()
    if ext not in spreadsheet.EXTENSIONS:
        raise HTTPException(400, "Analysis works on CSV, XLSX and XLS files.")
    return data, ext


def _run(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except (ValueError, TypeError, KeyError, csv.Error, BadZipFile, xlrd.XLRDError) as exc:  # SpecError, FileProblem and pandas/reader errors
        message = str(exc) if isinstance(exc, ValueError) else "Cannot read or analyze this spreadsheet."
        raise HTTPException(400, message[:500]) from exc


@router.get("/api/files/{key}/{name}/schema")
def spreadsheet_schema(key: str, name: str):
    return _run(spreadsheet.schema, *_original(key, name))


@router.post("/api/files/{key}/{name}/analyze")
def analyze_spreadsheet(key: str, name: str, spec: spreadsheet.Spec):
    return _run(spreadsheet.analyze, *_original(key, name), spec, file=name)
