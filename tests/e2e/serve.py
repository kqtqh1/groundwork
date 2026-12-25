"""Test server for browser tests: a fresh database and a scripted pipeline, so no model or API key is needed.

The scripted pipeline returns fixed test fixtures. It never runs in the real application.
Run: uv run python tests/e2e/serve.py [port]
"""
import io
import os
import sys
import time
from pathlib import Path
from tempfile import mkdtemp

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["GROUNDWORK_DB"] = str(Path(mkdtemp(prefix="groundwork-e2e-")) / "research.sqlite3")

import uvicorn  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from groundwork import app  # noqa: E402
from groundwork import rag  # noqa: E402
from groundwork import research  # noqa: E402


class Store:
    """Stands in for the Chroma collection: remembers which sources are indexed."""
    def __init__(self):
        self.sources = set()

    def get(self, where, limit=None):
        return {"ids": ["x"] if where["source"] in self.sources else []}


store = Store()


def scripted_process(urls, session=None, reset=False, refresh=()):
    yield "Initializing components..."
    yield "Loading data..."
    for url in urls:
        if url in store.sources and url not in refresh:
            yield {"source": url, "state": "indexed"}
            continue
        yield {"source": url, "state": "reading"}
        time.sleep(float(os.environ.get("E2E_DELAY", "0.6")))
        ok = "unreachable" not in url
        if ok:
            research.remember(session, url, [f"Fixture passage for {url}. Refunds take 30 days."])
        yield {"source": url, "state": "read" if ok else "failed"}
    yield "Splitting text..."
    yield "Adding docs to vector DB..."
    for url in urls:
        if "unreachable" not in url:
            store.sources.add(url)
    yield "Done adding docs to the database"


def scripted_compare(question, urls, previous=None, reranker=None, cache=None):
    yield ("step", "retrieve")
    yield ("step", "compare")
    time.sleep(float(os.environ.get("E2E_DELAY", "0.6")))
    yield ("step", "verify")
    passage = f"Fixture passage for {urls[0]}. Refunds take 30 days."
    summary = "Refunds take 999 days." if "wrong summary" in question else "Refunds take 30 days."
    yield ("result", {"summary": summary, "sources": urls[:1], "findings": [{
        "point": "Refund window", "status": "single", "statements": [{
            "source": 1, "passage_id": "P1", "quote": "Refunds take 30 days", "says": "30 days", "location": "",
            "verified": True, "passage": passage, "spans": rag.quote_spans("Refunds take 30 days", passage)}]}]})


def seed():
    book = Workbook()
    book.active.title = "Sales"
    for row in (["Region", "Revenue"], ["North", 120], ["South", 80]):
        book.active.append(row)
    data = io.BytesIO()
    book.save(data)
    sheet = research.upload(data.getvalue(), "sales.xlsx")
    research.upload(b"# Notes\n\nNothing cites this file.", "notes.md")
    for session, question, sources in [
        ("11111111-1111-4111-8111-111111111111", "What is the refund window?", ["https://shop.example/policy", sheet]),
        ("22222222-2222-4222-8222-222222222222", "How much does shipping cost?", ["https://shop.example/policy"]),
    ]:
        research.save(session, {"question": question, "summary": "Fixture summary.", "summary_html": "<p>Fixture summary.</p>",
                                "findings": [], "sources": sources, "sizes": {}, "seconds": 1.0})


if __name__ == "__main__":
    seed()
    rag.vector_store = store
    rag.process_urls = scripted_process
    rag.compare_sources_steps = scripted_compare
    uvicorn.run(app.app, host="127.0.0.1", port=int(sys.argv[1]) if len(sys.argv) > 1 else 8765, log_level="warning")
