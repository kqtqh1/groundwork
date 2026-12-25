"""Offline checks for the allowlisted spreadsheet engine and its endpoints."""
from datetime import datetime
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import Workbook
from pydantic import ValidationError
import xlrd

from groundwork import app
from groundwork import research
from groundwork import spreadsheet
from groundwork.spreadsheet import SpecError, analyze, schema

SALES = b"""Region,Item,Units,Price,Note
East,Book,3,10.5,
West,Pen,10,1.25,promo
East,Pen,,1.25,
North,Lamp,1,30,"a, b"
West,Book,2,10.5,
"""


def workbook():
    book = Workbook()
    first = book.active
    first.title = "Orders"
    first.append(["Date", "Customer", "Total"])
    first.append([datetime(2026, 1, 2), "Ann", 12])
    first.append([datetime(2026, 2, 3), "Bob", None])
    second = book.create_sheet("Stock")
    second.append(["Sku", "Count"])
    second.append(["A1", 4])
    data = io.BytesIO()
    book.save(data)
    return data.getvalue()


def run(*steps, data=SALES, ext=".csv", sheet=None):
    return analyze(data, ext, {"sheet": sheet, "steps": list(steps)})


class EngineTests(TestCase):
    def test_no_steps_returns_typed_rows_with_provenance(self):
        result = run()
        self.assertEqual(result["columns"], ["Region", "Item", "Units", "Price", "Note"])
        self.assertEqual(result["rows"][0], ["East", "Book", 3.0, 10.5, None])
        self.assertEqual(result["rows"][2][2], None)  # NaN -> null
        self.assertEqual(result["rows"][3][4], "a, b")
        self.assertEqual((result["row_count"], result["truncated"]), (5, False))
        self.assertEqual(result["provenance"], {"file": "", "sheet": "", "source_rows": 5, "steps": []})

    def test_select(self):
        self.assertEqual(run({"op": "select", "columns": ["Item", "Region"]})["columns"], ["Item", "Region"])

    def test_filter_operators(self):
        def count(operator, column, value):
            return run({"op": "filter", "column": column, "operator": operator, "value": value})["row_count"]
        self.assertEqual(count("==", "Region", "East"), 2)
        self.assertEqual(count("!=", "Region", "East"), 3)
        self.assertEqual(count(">", "Units", 2), 2)
        self.assertEqual(count(">=", "Units", "2"), 3)  # numeric strings coerce
        self.assertEqual(count("<", "Price", 5), 2)
        self.assertEqual(count("<=", "Price", 10.5), 4)
        self.assertEqual(count("==", "Units", 10), 1)
        self.assertEqual(count("contains", "Item", "OO"), 2)  # case-insensitive substring
        self.assertEqual(count("in", "Item", ["Lamp", "Pen"]), 3)
        self.assertEqual(count("in", "Units", [1, 3]), 2)
        self.assertEqual(count("==", "Note", None), 3)

    def test_identifiers_stay_text_so_groups_never_merge(self):
        def totals(data):
            return run({"op": "group_by", "columns": ["id"], "aggregations": [{"column": "amt", "fn": "sum"}]}, data=data)["rows"]
        self.assertEqual(totals(b"id,amt\n00123,1\n123,2\n00123,4\n"), [["00123", 5], ["123", 2]])
        # the blank would turn the column into floats, which round 17-digit IDs to the same value
        self.assertEqual(totals(b"id,amt\n12345678901234567,1\n12345678901234568,2\n,3\n"),
                         [["12345678901234567", 1], ["12345678901234568", 2], [None, 3]])
        self.assertEqual(run({"op": "filter", "column": "id", "operator": "==", "value": "00123"},
                             data=b"id,amt\n00123,1\n123,2\n")["rows"], [["00123", 1]])
        columns = schema(b"zero,decimal,negative\n0,0.5,-0.25\n10,1.05,-3\n", ".csv")["sheets"][0]["columns"]
        self.assertEqual([c["type"] for c in columns], ["integer", "number", "number"])

    def test_thousands_separators_and_mixed_columns_never_drop_rows_silently(self):
        data = b'Name,Amount,Mixed\nA,"1,234",5\nB,999,n/a\n'
        result = run({"op": "filter", "column": "Amount", "operator": ">", "value": 500}, data=data)
        self.assertEqual(result["row_count"], 2)  # "1,234" is a number
        self.assertEqual(run({"op": "group_by", "columns": ["Name"], "aggregations": [{"column": "Amount", "fn": "sum"}]},
                             data=data)["rows"], [["A", 1234], ["B", 999]])
        with self.assertRaises(SpecError):  # "n/a" cannot be compared, so the filter refuses instead of dropping it
            run({"op": "filter", "column": "Mixed", "operator": ">", "value": 1}, data=data)

    def test_filter_errors_are_clear(self):
        with self.assertRaisesRegex(SpecError, "needs a number"):
            run({"op": "filter", "column": "Units", "operator": ">", "value": "many"})
        with self.assertRaisesRegex(SpecError, "no numbers"):
            run({"op": "filter", "column": "Region", "operator": ">", "value": 1})
        with self.assertRaisesRegex(SpecError, "list value"):
            run({"op": "filter", "column": "Region", "operator": "in", "value": "East"})

    def test_group_by_aggregations(self):
        result = run({"op": "group_by", "columns": ["Region"], "aggregations": [
            {"column": "Units", "fn": "sum"}, {"column": "Price", "fn": "mean"}, {"column": "Price", "fn": "median"},
            {"column": "Units", "fn": "min"}, {"column": "Units", "fn": "max"},
            {"column": "Units", "fn": "count"}, {"column": "Item", "fn": "nunique"}]})
        self.assertEqual(result["columns"], ["Region", "sum(Units)", "mean(Price)", "median(Price)", "min(Units)",
                                             "max(Units)", "count(Units)", "nunique(Item)"])
        self.assertEqual(result["rows"][0], ["East", 3.0, 5.875, 5.875, 3.0, 3.0, 1, 2])
        with self.assertRaisesRegex(SpecError, "not numeric"):
            run({"op": "group_by", "columns": ["Region"], "aggregations": [{"column": "Item", "fn": "sum"}]})

    def test_sort_limit_describe(self):
        result = run({"op": "sort", "column": "Price", "descending": True}, {"op": "limit", "n": 2})
        self.assertEqual([r[1] for r in result["rows"]], ["Lamp", "Book"])
        self.assertEqual(run({"op": "sort", "column": "Units"})["rows"][-1][2], None)  # missing last
        described = run({"op": "describe", "columns": ["Units"]})
        self.assertEqual(described["columns"], ["statistic", "Units"])
        self.assertIn(["count", 4.0], described["rows"])

    def test_chaining(self):
        result = run({"op": "filter", "column": "Item", "operator": "!=", "value": "Lamp"},
                     {"op": "group_by", "columns": ["Item"], "aggregations": [{"column": "Units", "fn": "sum"}]},
                     {"op": "sort", "column": "sum(Units)", "descending": True},
                     {"op": "limit", "n": 1})
        self.assertEqual(result["rows"], [["Pen", 10.0]])
        self.assertEqual(result["provenance"]["source_rows"], 5)
        self.assertEqual([s["op"] for s in result["provenance"]["steps"]], ["filter", "group_by", "sort", "limit"])

    def test_unknown_column_lists_available(self):
        with self.assertRaisesRegex(SpecError, "Unknown column 'Cost'. Available columns: 'Region', 'Item'"):
            run({"op": "select", "columns": ["Cost"]})

    def test_disallowed_ops_and_functions(self):
        for step in ({"op": "eval", "expr": "1"}, {"op": "query", "expr": "Units > 1"},
                     {"op": "group_by", "columns": ["Region"], "aggregations": [{"column": "Units", "fn": "apply"}]},
                     {"op": "limit", "n": 1001}, {"op": "select", "columns": ["Item"], "extra": 1}):
            with self.subTest(step=step), self.assertRaises(ValidationError):
                run(step)

    def test_injection_strings_are_literal_values(self):
        with TemporaryDirectory() as directory:
            marker = Path(directory) / "pwned"
            payload = f"__import__('os').system('touch {marker}')"
            for operator in ("==", "contains", "in"):
                value = [payload] if operator == "in" else payload
                result = run({"op": "filter", "column": "Item", "operator": operator, "value": value})
                self.assertEqual(result["row_count"], 0)
            with self.assertRaisesRegex(SpecError, "Unknown column"):
                run({"op": "select", "columns": [payload]})
            # regex metacharacters are not a pattern
            self.assertEqual(run({"op": "filter", "column": "Item", "operator": "contains", "value": "(a+)+$"})["row_count"], 0)
            self.assertFalse(marker.exists())
        hostile = b"Name,Formula\n=cmd|' /C calc'!A0,@SUM(1)\n"
        self.assertEqual(run(data=hostile)["rows"], [["=cmd|' /C calc'!A0", "@SUM(1)"]])

    def test_workbook_sheets_dates_and_nan(self):
        data = workbook()
        first = run(data=data, ext=".xlsx")
        self.assertEqual(first["sheet"], "Orders")
        self.assertEqual(first["rows"][0][0][:10], "2026-01-02")
        self.assertEqual(first["rows"][1][2], None)
        later = run({"op": "filter", "column": "Date", "operator": ">", "value": "2026-01-15"}, data=data, ext=".xlsx")
        self.assertEqual(later["rows"][0][1], "Bob")
        with self.assertRaisesRegex(SpecError, "needs a date"):
            run({"op": "filter", "column": "Date", "operator": ">", "value": "soon"}, data=data, ext=".xlsx")
        self.assertEqual(run(data=data, ext=".xlsx", sheet="Stock")["rows"], [["A1", 4]])
        with self.assertRaisesRegex(SpecError, "Available sheets: Orders, Stock"):
            run(data=data, ext=".xlsx", sheet="Missing")
        info = schema(data, ".xlsx")
        self.assertEqual([s["name"] for s in info["sheets"]], ["Orders", "Stock"])
        self.assertEqual([(c["name"], c["type"]) for c in info["sheets"][0]["columns"]],
                         [("Date", "date"), ("Customer", "text"), ("Total", "number")])
        self.assertEqual(info["sheets"][0]["row_count"], 2)
        self.assertEqual(info["sheets"][1]["columns"][1]["samples"], [4])

    def test_caps_and_truncation(self):
        many = b"n,m\n" + b"".join(b"%d,%d\n" % (i, i) for i in range(1500))
        result = run(data=many)
        self.assertEqual((len(result["rows"]), result["row_count"], result["truncated"]), (1000, 1500, True))
        with patch.object(spreadsheet, "MAX_CELLS", 10):
            self.assertEqual(len(run(data=many)["rows"]), 5)
        with patch.object(spreadsheet, "MAX_ROWS", 100), self.assertRaisesRegex(SpecError, "more than 100 data rows"):
            run(data=many)
        with patch.object(spreadsheet, "MAX_ROWS", 100):
            self.assertIn("error", schema(many, ".csv")["sheets"][0])
        with patch.object(spreadsheet, "MAX_COLUMNS", 1), self.assertRaisesRegex(SpecError, "columns"):
            run(data=many)

    def test_blank_rows_do_not_hide_rows_past_the_cap(self):
        with patch.object(spreadsheet, "MAX_ROWS", 3), self.assertRaisesRegex(SpecError, "more than 3"):
            run(data=b"a\n\n\n1\n\n\n2\n\n\n3\n\n\n4\n\n5\n")

    def test_xls_date_cells_become_dates(self):
        # xlwt is not installed, so check the cell conversion with xlrd cells directly
        date = xlrd.sheet.Cell(xlrd.XL_CELL_DATE, 46024.0)
        self.assertEqual(spreadsheet._xls_cell(date, 0), datetime(2026, 1, 2))
        self.assertEqual(spreadsheet._xls_cell(xlrd.sheet.Cell(xlrd.XL_CELL_NUMBER, 5.0), 0), 5.0)
        self.assertEqual(spreadsheet._xls_cell(xlrd.sheet.Cell(xlrd.XL_CELL_DATE, 1e20), 0), 1e20)

    def test_huge_number_is_a_clear_error(self):
        with self.assertRaisesRegex(SpecError, "needs a number"):
            run({"op": "filter", "column": "Units", "operator": ">", "value": 10**400})

    def test_blank_and_duplicate_headers(self):
        self.assertEqual(run(data=b"\n\nA,,A\n1,2,3\n")["columns"], ["A", "Column 2", "A (2)"])


class ApiTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch.object(research, "DB", Path(directory.name) / "research.db"))
        self.client = TestClient(app.app, base_url="http://127.0.0.1:8000")

    def test_schema_and_analyze(self):
        source = research.upload(workbook(), "orders.xlsx")
        info = self.client.get(source + "/schema").json()
        self.assertEqual([s["name"] for s in info["sheets"]], ["Orders", "Stock"])
        self.assertIn("group_by", info["operations"])
        body = {"sheet": "Stock", "steps": [{"op": "filter", "column": "Count", "operator": ">=", "value": 4}]}
        result = self.client.post(source + "/analyze", json=body).json()
        self.assertEqual(result["rows"], [["A1", 4]])
        self.assertEqual(result["provenance"]["file"], "orders.xlsx")

    def test_errors(self):
        csv = research.upload(SALES, "Sales list.csv")
        self.assertEqual(self.client.post(csv + "/analyze", json={}).json()["row_count"], 5)
        bad_column = self.client.post(csv + "/analyze", json={"steps": [{"op": "select", "columns": ["Nope"]}]})
        self.assertEqual(bad_column.status_code, 400)
        self.assertIn("Available columns", bad_column.json()["detail"])
        self.assertEqual(self.client.post(csv + "/analyze", json={"steps": [{"op": "eval"}]}).status_code, 422)
        text = research.upload(b"hello", "a.txt")
        self.assertEqual(self.client.get(text + "/schema").status_code, 400)
        self.assertEqual(self.client.get("/api/files/" + "0" * 64 + "/x.csv/schema").status_code, 404)
        self.assertEqual(self.client.post("/api/files/" + "0" * 64 + "/x.csv/analyze", json={}).status_code, 404)
