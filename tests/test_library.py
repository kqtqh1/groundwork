"""Offline checks for migrations, the session and file library, previews and job cancellation."""
import io
import time
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from openpyxl import Workbook

from groundwork import app
from groundwork import jobs
from groundwork import preview
from groundwork import rag
from groundwork import research

A, B = str(uuid4()), str(uuid4())


def answer(question, sources, statuses=("agreed",)):
    return dict(question=question, sources=sources, summary=f"About {question}",
                findings=[dict(status=s, point="p", statements=[]) for s in statuses])


class TempDB(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "research.db"
        self.enterContext(patch.object(research, "DB", self.db))


class MigrationTests(TempDB):
    def test_version_zero_database_keeps_saved_research(self):
        # the schema every install had before versioned migrations
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executescript("""
                CREATE TABLE turns (id INTEGER PRIMARY KEY, session TEXT, question TEXT, answer TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE documents (source TEXT PRIMARY KEY, content BLOB, extracted TEXT);
                CREATE TABLE snapshots (session TEXT, source TEXT, passages TEXT, PRIMARY KEY(session, source));""")
            for i, (session, q) in enumerate([(A, "What do these sources say about refund windows?"), (A, "And shipping?"), (B, "Warranty")]):
                db.execute("INSERT INTO turns(session, question, answer, created) VALUES (?,?,?,?)",
                           (session, q, json.dumps(answer(q, ["https://a.example"])), f"2026-01-0{i + 1} 10:00:00"))
            db.execute("INSERT INTO documents VALUES ('/api/files/k/a.txt', x'6869', '[]')")
        listing = research.library()["sessions"]
        self.assertEqual({s["id"]: s["title"] for s in listing}, {A: "Refund windows", B: "Warranty"})
        first = next(s for s in listing if s["id"] == A)
        self.assertEqual((first["created"], first["updated"], first["questions"]),
                         ("2026-01-01 10:00:00", "2026-01-02 10:00:00", 2))
        self.assertEqual(len(research.sessions()), 3)
        self.assertEqual(research.document("/api/files/k/a.txt", original=True), b"hi")
        with closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], len(research.MIGRATIONS))

    def test_failed_migration_rolls_back(self):
        def broken(db):
            db.execute("CREATE TABLE half_done (x)")
            raise RuntimeError("boom")
        with patch.object(research, "MIGRATIONS", [*research.MIGRATIONS, broken]), self.assertRaises(RuntimeError):
            research.files()
        with closing(sqlite3.connect(self.db)) as db, db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], len(research.MIGRATIONS))
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='half_done'").fetchone())

    def test_titles(self):
        self.assertEqual(research.make_title("  how do the pages say about  the   refund window? "), "The refund window")
        self.assertEqual(research.make_title("?"), "Untitled research")
        self.assertTrue(research.make_title("word " * 40).endswith("…"))
        self.assertLessEqual(len(research.make_title("word " * 40)), 61)


class LibraryTests(TempDB):
    def setUp(self):
        super().setUp()
        research.save(A, answer("Refund window?", ["https://shop.example/policy", "/api/files/k/Price%20list.csv"], ("conflict", "agreed")))
        research.save(A, answer("Shipping cost?", ["https://shop.example/policy"]))
        research.save(B, answer("Warranty length?", ["https://other.example/"]))

    def test_counts_search_and_sort(self):
        sessions = research.library()["sessions"]
        self.assertEqual([s["id"] for s in sessions], [B, A])
        self.assertEqual((sessions[1]["questions"], len(sessions[1]["sources"])), (2, 2))
        self.assertEqual([s["id"] for s in research.library("shipping")["sessions"]], [A])
        self.assertEqual([s["id"] for s in research.library("price list")["sessions"]], [A])  # decoded file name
        self.assertEqual([s["id"] for s in research.library("other.example")["sessions"]], [B])
        self.assertEqual(research.library("100%")["sessions"], [])  # LIKE wildcards are literal
        self.assertEqual([s["id"] for s in research.library(sort="created", direction="asc")["sessions"]], [A, B])

    def test_rename_pin_folder_and_compare(self):
        research.update_session(A, title="  Store   policy ", pinned=True, folder="Retail")
        listing = research.library()
        self.assertEqual(listing["sessions"][0]["id"], A)  # pinned first
        self.assertEqual(listing["sessions"][0]["title"], "Store policy")
        self.assertEqual(listing["folders"], ["Retail"])
        self.assertEqual([s["id"] for s in research.library(folder="Retail")["sessions"]], [A])
        with self.assertRaises(ValueError):
            research.update_session(A, title=" ")
        with self.assertRaises(research.NotFound):
            research.update_session(str(uuid4()), pinned=True)
        detail = research.session_detail(A)
        self.assertEqual(detail["turns"][0]["counts"], {"agreed": 1, "conflict": 1, "single": 0})
        compared = research.compare_sessions(A, B)
        self.assertEqual(compared["shared_sources"], [])

    def test_delete_session_and_files(self):
        csv = research.upload(b"Item,Price\nBook,10", "Price list.csv")
        research.save(A, answer("Price?", [csv]))
        research.remember(A, csv, ["Row 2\nItem: Book | Price: 10"])
        self.assertEqual(research.files()[0]["sessions"], 1)
        with self.assertRaises(research.InUse):
            research.delete_file(csv)
        research.delete_session(A)
        self.assertEqual([s["id"] for s in research.library()["sessions"]], [B])
        self.assertIsNone(research.snapshot(A, csv))
        self.assertEqual(research.files()[0]["sessions"], 0)
        research.delete_file(csv)
        self.assertEqual(research.files(), [])
        with self.assertRaises(research.NotFound):
            research.delete_session(A)


class PreviewTests(TempDB):
    def test_workbook_preview_focuses_cited_row(self):
        book = Workbook()
        book.active.title = "East"
        book.active.append(["Item", "Revenue"])
        book.active.append(["Books", 100])
        book.active.append(["Pens", 5])
        data = io.BytesIO()
        book.save(data)
        source = research.upload(data.getvalue(), "sales.xlsx")
        result = preview.build(source, location="East · Row 3", quote="Revenue: 5")
        self.assertEqual(result["kind"], "table")
        self.assertEqual(result["sheets"][0]["rows"][2], {"n": 3, "cells": ["Pens", "5"]})
        self.assertEqual((result["focus"]["sheet"], result["focus"]["row"]), ("East", 3))
        self.assertTrue(result["focus"]["spans"])

    def test_markdown_is_escaped_and_text_is_located(self):
        source = research.upload(b"# Title\n\n<script>alert(1)</script> Refunds take 30 days.", "notes.md")
        result = preview.build(source, quote="Refunds take 30 days")
        self.assertNotIn("<script>", result["html"])
        self.assertEqual(result["focus"]["index"], 0)
        self.assertTrue(result["focus"]["spans"])

    def test_web_source_needs_its_session(self):
        research.remember(A, "https://a.example", ["First passage.", "Refunds take 30 days."])
        self.assertIsNone(preview.build("https://a.example"))
        result = preview.build("https://a.example", A, quote="30 days")
        self.assertEqual(result["focus"]["index"], 1)


class ApiTests(TempDB):
    def setUp(self):
        super().setUp()
        self.client = TestClient(app.app, base_url="http://127.0.0.1:8000")
        self.enterContext(patch.object(app, "indexed_urls", []))
        self.enterContext(patch.object(app, "active_session", None))

    @staticmethod
    def lines(response):
        return [json.loads(x) for x in response.text.splitlines()]

    def test_library_endpoints(self):
        research.save(A, answer("Refund window?", ["https://a.example/"]))
        self.assertEqual(self.client.get("/api/library", params={"q": "refund"}).json()["sessions"][0]["id"], A)
        self.assertEqual(self.client.patch(f"/api/sessions/{A}", json={"title": "Renamed"}).json()["title"], "Renamed")
        self.assertEqual(self.client.patch(f"/api/sessions/{A}", json={"title": ""}).status_code, 422)
        self.assertEqual(self.client.get("/api/library", params={"sort": "bogus"}).status_code, 422)
        self.assertEqual(self.client.delete(f"/api/sessions/{A}").status_code, 204)
        self.assertEqual(self.client.delete(f"/api/sessions/{A}").status_code, 404)

    def test_file_endpoints(self):
        source = research.upload(b"hello", "a.txt")
        self.assertEqual(self.client.get("/api/files").json()[0]["name"], "a.txt")
        self.assertEqual(self.client.get("/api/preview", params={"source": source}).json()["blocks"][0]["text"], "hello")
        app.indexed_urls.append(source)
        self.assertEqual(self.client.delete(source).status_code, 409)
        app.indexed_urls.clear()
        self.assertEqual(self.client.delete(source).status_code, 204)
        self.assertEqual(self.client.get("/api/preview", params={"source": source}).status_code, 404)

    def test_per_source_progress_and_partial_failure(self):
        def fake(urls, session, reset, refresh):
            yield "Loading data..."
            for u in urls:
                yield {"source": u, "state": "read" if "good" in u else "failed"}
        store = patch.object(rag, "vector_store").start()
        self.addCleanup(patch.stopall)
        store.get.side_effect = lambda where, limit: {"ids": ["x"] if "good" in where["source"] else []}
        with patch.object(rag, "process_urls", fake):
            messages = self.lines(self.client.post("/api/process", json={"urls": ["https://good.example/", "https://bad.example/"]}))
        self.assertIn("job", messages[0])
        self.assertIn({"source": "https://bad.example/", "state": "failed"}, messages)
        self.assertEqual(messages[-1], {"done": True, "sources": ["https://good.example/"], "failed": ["https://bad.example/"]})
        self.assertFalse(app.index_lock.locked())

    def test_cancel_stops_between_sources_and_frees_the_lock(self):
        reached, release = Event(), Event()
        seen = []

        def fake(urls, session, reset, refresh):
            for u in urls:
                yield {"source": u, "state": "reading"}
                seen.append(u)  # the expensive load runs after the progress message
                reached.set()
                release.wait(5)
        store = patch.object(rag, "vector_store").start()
        self.addCleanup(patch.stopall)
        store.get.return_value = {"ids": []}
        out = {}
        with patch.object(rag, "process_urls", fake):
            def run():
                out["r"] = self.client.post("/api/process", json={"urls": ["https://a.example/", "https://b.example/"]})
            worker = Thread(target=run)
            worker.start()
            self.assertTrue(reached.wait(5))
            job = next(j for j in list(jobs._jobs.values()) if j.state == "running")
            self.assertEqual(self.client.post(f"/api/jobs/{job.id}/cancel").json(), {"cancelled": True})
            release.set()
            worker.join(5)
        messages = self.lines(out["r"])
        self.assertEqual(messages[-1], {"cancelled": True, "sources": []})
        self.assertEqual(seen, ["https://a.example/"])
        self.assertEqual(job.state, "cancelled")
        self.assertFalse(app.index_lock.locked())
        self.assertEqual(self.client.post(f"/api/jobs/{job.id}/cancel").status_code, 404)

    def test_busy_lock_is_reported(self):
        app.index_lock.acquire()
        try:
            messages = self.lines(self.client.post("/api/process", json={"urls": ["https://a.example/"]}))
        finally:
            app.index_lock.release()
        self.assertIn("Another analysis is running", messages[-1]["error"])

    def test_new_run_waits_for_a_cancelled_one(self):
        started, release = Event(), Event()

        def slow(urls, session, reset, refresh):
            yield {"source": urls[0], "state": "reading"}
            started.set()
            release.wait(5)  # a model call that can't be interrupted
            yield {"source": urls[0], "state": "read"}
        store = patch.object(rag, "vector_store").start()
        self.addCleanup(patch.stopall)
        store.get.return_value = {"ids": ["x"]}
        out = {}
        with patch.object(rag, "process_urls", slow):
            first = Thread(target=lambda: self.client.post("/api/process", json={"urls": ["https://a.example/"]}))
            first.start()
            self.assertTrue(started.wait(5))
            job = next(j for j in list(jobs._jobs.values()) if j.state == "running")
            jobs.cancel(job.id)
            second = Thread(target=lambda: out.update(r=self.client.post("/api/process", json={"urls": ["https://a.example/"]})))
            second.start()
            release.set()
            first.join(5)
            second.join(10)
        self.assertEqual(self.lines(out["r"])[-1]["done"], True)


class ReviewRegressionTests(TempDB):
    def test_concurrent_first_requests_migrate_once(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE turns (id INTEGER PRIMARY KEY, session TEXT, question TEXT, answer TEXT, created TEXT)")
        errors = []

        def hit():
            try:
                research.files()
            except Exception as exc:  # noqa: BLE001 - collected for the assertion
                errors.append(exc)
        threads = [Thread(target=hit) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        self.assertEqual(errors, [])
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], len(research.MIGRATIONS))

    def test_queued_cancelled_process_keeps_other_index(self):
        job = jobs.start("process")
        job.cancelled.set()
        with patch.object(app, "indexed_urls", ["https://other.example/"]), patch.object(app, "active_session", "other"), \
                patch.object(jobs, "start", return_value=job), patch.object(rag, "process_urls") as work:
            body = TestClient(app.app, base_url="http://127.0.0.1:8000").post("/api/process", json={"urls": ["https://a.example/"]}).text
            self.assertEqual(app.indexed_urls, ["https://other.example/"])
            self.assertEqual(app.active_session, "other")
        self.assertIn('"cancelled": true', body)
        work.assert_not_called()


class BenchmarkApiTests(TempDB):
    def wait(self, client, job):
        for _ in range(200):
            status = client.get(f"/api/evaluation/jobs/{job}").json()
            if status["state"] != "running":
                return status
            time.sleep(0.05)
        self.fail("benchmark did not finish")

    def test_run_history_export_and_failure_keeps_last_success(self):
        from groundwork import evaluation
        from langchain_core.embeddings import DeterministicFakeEmbedding
        client = TestClient(app.app, base_url="http://127.0.0.1:8000")
        self.assertEqual(client.get("/api/evaluation").json()["status"], "preview")
        with patch.object(rag, "embeddings", return_value=DeterministicFakeEmbedding(size=16)):
            job = client.post("/api/evaluation", params={"split": "test"}).json()["job"]
            status = self.wait(client, job)
        held_out = sum(c["split"] == "test" for c in evaluation.load()[1])
        self.assertEqual((status["state"], status["done"], status["total"]), ("done", held_out, held_out))
        latest = client.get("/api/evaluation").json()
        self.assertEqual((latest["id"], latest["status"], len(latest["rows"])), (job, "done", held_out))
        self.assertIsNotNone(latest["summary"]["hybrid"]["recall"])
        csv_text = client.get(f"/api/evaluation/runs/{job}/export", params={"format": "csv"}).text
        self.assertEqual(len(csv_text.strip().splitlines()), held_out + 1)
        self.assertEqual(client.patch(f"/api/evaluation/runs/{job}", json={"name": "Baseline"}).json()["name"], "Baseline")
        today = latest["created"][:10]
        self.assertEqual(len(client.get("/api/evaluation/runs", params={"until": today}).json()), 1)  # inclusive day
        self.assertEqual(client.get("/api/evaluation/active").json(), {"job": None})

        with patch.object(evaluation, "benchmark", side_effect=RuntimeError("model missing")):
            failed = self.wait(client, client.post("/api/evaluation").json()["job"])
        self.assertEqual(failed["state"], "failed")
        self.assertEqual(client.get("/api/evaluation").json()["id"], job)  # last success still shown
        self.assertEqual([r["status"] for r in client.get("/api/evaluation/runs").json()], ["failed", "done"])
        self.assertEqual(client.delete(f"/api/evaluation/runs/{job}").status_code, 204)
        self.assertEqual(client.get(f"/api/evaluation/runs/{job}").status_code, 404)
