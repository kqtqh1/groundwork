"""Allowlisted pandas analysis for uploaded CSV, XLSX and XLS files.

File contents and specs are untrusted. A spec is structured JSON validated against a
fixed set of steps; nothing in it is evaluated as code, a query string, a regex or SQL.
"""
from contextlib import closing
import datetime
import io
import re
import json
from typing import Annotated, Literal, Union, get_args
from zipfile import ZipFile

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field
import xlrd

from groundwork import documents

EXTENSIONS = {".csv", ".xlsx", ".xls"}
MAX_ROWS = 100_000          # data rows per sheet; larger sheets are refused, never silently cut
MAX_COLUMNS = 200
MAX_CELLS = 20_000          # cells returned in one result
MAX_RESULT_ROWS = 1000
MAX_EXPANDED = 64 * 1024**2  # same limit documents.blocks applies at upload

Name = Annotated[str, Field(min_length=1, max_length=300)]
Scalar = Annotated[str, Field(max_length=1000)] | int | float | bool | None


class SpecError(ValueError):
    pass


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Select(Step):
    op: Literal["select"]
    columns: Annotated[list[Name], Field(min_length=1, max_length=MAX_COLUMNS)]


class Filter(Step):
    op: Literal["filter"]
    column: Name
    operator: Literal["==", "!=", "<", "<=", ">", ">=", "contains", "in"]
    value: Scalar | Annotated[list[Scalar], Field(max_length=1000)]


class Aggregation(Step):
    column: Name
    fn: Literal["sum", "mean", "median", "min", "max", "count", "nunique"]


class GroupBy(Step):
    op: Literal["group_by"]
    columns: Annotated[list[Name], Field(min_length=1, max_length=20)]
    aggregations: Annotated[list[Aggregation], Field(min_length=1, max_length=20)]


class Sort(Step):
    op: Literal["sort"]
    column: Name
    descending: bool = False


class Limit(Step):
    op: Literal["limit"]
    n: Annotated[int, Field(ge=1, le=MAX_RESULT_ROWS)]


class Describe(Step):
    op: Literal["describe"]
    columns: Annotated[list[Name], Field(max_length=MAX_COLUMNS)] = []


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sheet: Annotated[str, Field(max_length=300)] | None = None
    steps: Annotated[list[Annotated[Union[Select, Filter, GroupBy, Sort, Limit, Describe],
                                    Field(discriminator="op")]], Field(max_length=20)] = []


def _check_size(data, ext):
    if ext not in EXTENSIONS:
        raise SpecError("Choose a CSV, XLSX or XLS file.")
    if ext == ".xlsx":
        with ZipFile(io.BytesIO(data)) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_EXPANDED:
                raise SpecError("This workbook expands to more than 64 MiB.")


def _unique(headers):
    seen, result = set(), []
    for i, h in enumerate(headers, 1):
        name = "" if h is None else str(h).strip()
        name = name or f"Column {i}"
        base, n = name, 2
        while name in seen:
            name, n = f"{base} ({n})", n + 1
        seen.add(name)
        result.append(name)
    return result


def _cell(v):
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def _frame(title, rows):
    """First nonempty row is the header, like documents.table_rows. Blank rows are skipped."""
    headers, body = None, []
    for cells in rows:
        cells = [_cell(v) for v in cells]
        while cells and cells[-1] is None:
            cells.pop()
        if not cells:
            continue
        if len(cells) > MAX_COLUMNS:
            raise SpecError(f"Sheet '{title}' has more than {MAX_COLUMNS} columns.")
        if headers is None:
            headers = cells
        elif len(body) >= MAX_ROWS:
            raise SpecError(f"Sheet '{title}' has more than {MAX_ROWS:,} data rows. Split it into smaller files.")
        else:
            body.append(cells)
    headers = headers or []
    width = max([len(headers), *map(len, body)])
    df = pd.DataFrame([r + [None] * (width - len(r)) for r in body],
                      columns=_unique(headers + [None] * (width - len(headers))), dtype=object)
    for column in df.columns:
        s = df[column]
        # to_numeric would turn bools and dates into integers
        if s.map(lambda v: isinstance(v, (bool, datetime.date, datetime.time))).any():
            continue
        # as numbers, 00123 and 123 would merge into one group, and long IDs would be rounded together
        if s.map(lambda v: isinstance(v, str) and IDENTIFIER.fullmatch(v) is not None).any():
            continue
        # "1,234" is a number: drop thousands separators before parsing
        numbers = pd.to_numeric(s.map(lambda v: v.replace(",", "") if isinstance(v, str) and THOUSANDS.fullmatch(v.strip()) else v),
                                errors="coerce")
        if s.notna().any() and numbers.notna().sum() == s.notna().sum():
            df[column] = numbers
    return df.infer_objects()


IDENTIFIER = re.compile(r"[+-]?0\d.*|\d{16,}")  # leading zero, or more digits than a float keeps exactly
THOUSANDS = re.compile(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?")


def _sheets(data, ext):
    _check_size(data, ext)
    with closing(_xls_sheets(data) if ext == ".xls" else documents.sheets(data, ext)) as found:
        for title, rows in found:
            # _frame raises on the first data row past the cap, so reading stops there
            yield title, lambda rows=rows, title=title: _frame(title, rows)


def _xls_cell(cell, datemode):
    if cell.ctype == xlrd.XL_CELL_DATE:
        try:
            return xlrd.xldate_as_datetime(cell.value, datemode)
        except (xlrd.xldate.XLDateError, ValueError, OverflowError):
            return cell.value
    return cell.value


def _xls_sheets(data):
    """Like documents.sheets for XLS, but keeps date cells as dates instead of Excel serial numbers."""
    with xlrd.open_workbook(file_contents=data, on_demand=True) as book:
        for sheet in book.sheets():
            if not sheet.visibility:
                yield sheet.name, ([_xls_cell(c, book.datemode) for c in sheet.row(i)] for i in range(sheet.nrows))


def _load(data, ext, sheet):
    names = []
    with closing(_sheets(data, ext)) as found:
        for title, frame in found:
            if sheet is None or title == sheet:
                return title, frame()
            names.append(title)
    raise SpecError(f"No sheet named '{sheet}'. Available sheets: {', '.join(names) or 'none'}.")


def _need(df, columns):
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise SpecError(f"Unknown column {', '.join(map(repr, missing))}. Available columns: {', '.join(map(repr, df.columns))}.")


def _is_number(s):
    return pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)


def _number(column, value):
    if isinstance(value, bool) or value is None:
        raise SpecError(f"Filter on '{column}' needs a number, not {value!r}.")
    try:
        return float(value)
    except (ValueError, OverflowError):
        raise SpecError(f"Filter on '{column}' needs a number, not {value!r}.") from None


def _date(column, value):
    try:
        return pd.Timestamp(value)
    except (ValueError, TypeError):
        raise SpecError(f"Filter on '{column}' needs a date such as 2026-01-31, not {value!r}.") from None


def _filter(df, step):
    s, op, value, col = df[step.column], step.operator, step.value, step.column
    if (op == "in") != isinstance(value, list):
        raise SpecError("Use a list value with 'in' and a single value with every other operator.")
    if op == "contains":
        mask = s.astype("string").str.contains(str(value), case=False, regex=False)
    elif value is None:
        if op not in {"==", "!="}:
            raise SpecError("Only == and != compare with null.")
        mask = s.isna() if op == "==" else s.notna()
    elif pd.api.types.is_datetime64_any_dtype(s):
        mask = s.isin([_date(col, v) for v in value]) if op == "in" else _compare(s, op, _date(col, value))
    elif _is_number(s):
        mask = s.isin([_number(col, v) for v in value]) if op == "in" else _compare(s, op, _number(col, value))
    elif op in {"==", "!=", "in"}:
        text = s.astype("string")
        mask = text.isin([str(v) for v in value]) if op == "in" else _compare(text, op, str(value))
    else:
        numbers = pd.to_numeric(s, errors="coerce")
        if numbers.notna().sum() == 0:
            raise SpecError(f"Column '{col}' has no numbers to compare with {op}.")
        skipped = int(s.notna().sum() - numbers.notna().sum())
        if skipped:  # never drop rows silently
            raise SpecError(f"Column '{col}' has {skipped} values that are not numbers, so {op} cannot compare every row. "
                            "Filter them out with == or contains first.")
        mask = _compare(numbers, op, _number(col, value))
    return df[mask.fillna(False).astype(bool)]


def _compare(s, op, value):
    return {"==": s.__eq__, "!=": s.__ne__, "<": s.__lt__, "<=": s.__le__, ">": s.__gt__, ">=": s.__ge__}[op](value)


def _group(df, step):
    _need(df, step.columns + [a.column for a in step.aggregations])
    named = {}
    for a in step.aggregations:
        if a.fn in {"sum", "mean", "median"} and not _is_number(df[a.column]):
            raise SpecError(f"Column '{a.column}' is not numeric, so {a.fn} is unavailable. Use count, nunique, min or max.")
        named[f"{a.fn}({a.column})"] = (a.column, a.fn)
    try:
        return df.groupby(step.columns, dropna=False, sort=True).agg(**named).reset_index()
    except TypeError:
        raise SpecError("These columns mix numbers and text, so they cannot be grouped or compared.") from None


def _apply(df, step):
    if step.op == "select":
        _need(df, step.columns)
        return df[list(dict.fromkeys(step.columns))]
    if step.op == "filter":
        _need(df, [step.column])
        return _filter(df, step)
    if step.op == "group_by":
        return _group(df, step)
    if step.op == "sort":
        _need(df, [step.column])
        try:
            return df.sort_values(step.column, ascending=not step.descending, na_position="last", kind="stable")
        except TypeError:
            raise SpecError(f"Column '{step.column}' mixes numbers and text, so it cannot be sorted.") from None
    if step.op == "limit":
        return df.head(step.n)
    _need(df, step.columns)
    target = df[step.columns] if step.columns else df
    if not len(target.columns):
        raise SpecError("Nothing to describe.")
    return target.describe(include="all").reset_index(names="statistic")


def _json(df, limit):
    """Rows as JSON-safe values: NaN/NaT -> null, numpy scalars -> Python, dates -> ISO 8601."""
    return json.loads(df.head(limit).to_json(orient="split", index=False, date_format="iso", default_handler=str))


def analyze(data: bytes, ext: str, spec: "dict | Spec", *, file: str = "") -> dict:
    spec = Spec.model_validate(spec)  # a Spec instance passes through unchanged
    title, df = _load(data, ext.lower(), spec.sheet)
    source_rows = len(df)
    for step in spec.steps:
        df = _apply(df, step)
    limit = min(MAX_RESULT_ROWS, MAX_CELLS // max(1, len(df.columns)))
    table = _json(df, limit)
    return dict(sheet=title, columns=table["columns"], rows=table["data"], row_count=len(df),
                truncated=len(df) > limit,
                provenance=dict(file=file, sheet=title, source_rows=source_rows,
                                steps=[s.model_dump() for s in spec.steps]))


def _kind(s):
    if pd.api.types.is_bool_dtype(s):
        return "boolean"
    if pd.api.types.is_integer_dtype(s):
        return "integer"
    if pd.api.types.is_numeric_dtype(s):
        return "number"
    if pd.api.types.is_datetime64_any_dtype(s):
        return "date"
    return "text"


def schema(data: bytes, ext: str) -> dict:
    """Sheets, columns, inferred types, row counts and sample values for planning a spec."""
    result = []
    for title, frame in _sheets(data, ext.lower()):
        try:
            df = frame()
        except SpecError as exc:
            result.append(dict(name=title, error=str(exc)))
            continue
        columns = []
        for column in df.columns:
            samples = _json(df[[column]].dropna().drop_duplicates(), 3)["data"]
            columns.append(dict(name=column, type=_kind(df[column]), samples=[r[0] for r in samples]))
        result.append(dict(name=title, row_count=len(df), columns=columns))
    return dict(sheets=result, operations=OPERATIONS, limits=dict(max_rows=MAX_ROWS, max_columns=MAX_COLUMNS,
                                                                  max_result_rows=MAX_RESULT_ROWS, max_cells=MAX_CELLS))


OPERATIONS = {
    "select": {"columns": "list of column names"},
    "filter": {"column": "column name", "operator": list(get_args(Filter.model_fields["operator"].annotation)),
               "value": "string, number, boolean, null, or a list for 'in'"},
    "group_by": {"columns": "list of column names",
                 "aggregations": [{"column": "column name", "fn": list(get_args(Aggregation.model_fields["fn"].annotation))}]},
    "sort": {"column": "column name", "descending": "boolean"},
    "limit": {"n": f"1 to {MAX_RESULT_ROWS}"},
    "describe": {"columns": "list of column names, or empty for all"},
}
