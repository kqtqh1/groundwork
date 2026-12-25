"""Offline multi-format ingestion tests."""
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from docx import Document
from openpyxl import Workbook

from groundwork.documents import extract
from groundwork import rag
from groundwork import research


class DocumentTests(TestCase):
    def test_text(self):
        for name, encoding in [("note.TXT", "utf-16"), ("guide.md", "utf-8-sig")]:
            self.assertEqual(extract("# Café".encode(encoding), name), [("", "# Café")])

    def test_invalid_files(self):
        for name, data in [("a.exe", b"x"), ("a.md", b"\0"), ("a.txt", b"  "),
                           ("a.xlsx", b"invalid"), ("a.xls", b"invalid"),
                           ("a.docx", b"invalid"), ("a.csv", b"header")]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                extract(data, name)

    def test_csv_rows(self):
        rows = extract(b'Item,Price,Price\n\n"Book, red",10,20', "price.csv")
        self.assertEqual(rows, [("Row 3", "Item: Book, red | Price [column 2]: 10 | Price [column 3]: 20")])

    def test_workbook(self):
        book = Workbook()
        book.active.title = "East"
        for sheet in (book.active, book.create_sheet("West"), book.create_sheet("Hidden")):
            sheet.append(["Item", "Revenue"])
            sheet.append(["Books", 0])
        book["Hidden"].sheet_state = "hidden"
        data = io.BytesIO()
        book.save(data)
        self.assertEqual(extract(data.getvalue(), "test.xlsx"), [
            ("East · Row 2", "Item: Books | Revenue: 0"),
            ("West · Row 2", "Item: Books | Revenue: 0")])

    def test_word(self):
        doc = Document()
        doc.add_paragraph("Policy")
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "30 days"
        data = io.BytesIO()
        doc.save(data)
        self.assertEqual(extract(data.getvalue(), "policy.docx"),
                         [("Block 1", "Policy"), ("Table 2 · Row 1", "30 days")])

    def test_file_storage_and_citations(self):
        with TemporaryDirectory() as folder, patch.object(research, "DB", Path(folder) / "test.db"):
            data = b"Item,Revenue\nBooks,100"
            source = research.upload(data, "Report 1.csv")
            self.assertEqual(research.upload(data, "copy.csv"), source)
            self.assertNotEqual(research.upload(data, "report.txt"), source)
            self.assertEqual(research.document(source, original=True), data)
            self.assertEqual(research.sizes([source]), {source: len(data)})
            texts = rag.source_texts("session", source)
            self.assertEqual(texts, ["Row 2\nItem: Books | Revenue: 100"])
            passages = [dict(source=source, id="P1", text=texts[0])]
            with patch.object(rag, "vector_store", True), patch.object(rag, "embeddings"), \
                    patch.object(rag, "retrieve", return_value=passages), patch.object(rag, "comparer") as model:
                model.invoke.return_value = rag.Comparison(summary="100", findings=[
                    rag.Finding(point="Revenue", status="single", statements=[
                        rag.Statement(passage_id="P1", quote="Revenue: 100", says="100")])])
                result = list(rag.compare_sources_steps("Revenue?", [source]))[-1][1]
            statement = result["findings"][0]["statements"][0]
            self.assertEqual(statement["location"], "Row 2")
            self.assertTrue(statement["verified"])
            self.assertNotIn("Row 2", statement["passage"])
