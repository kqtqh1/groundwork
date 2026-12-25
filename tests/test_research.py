"""Offline checks for local research sessions and evidence."""
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding
from pypdf import PdfWriter

from groundwork import rag
from groundwork import research


class ResearchTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch.object(research, "DB", Path(directory.name) / "research.db"))

    def test_turn_is_a_snapshot(self):
        answer = dict(question="What changed?", sources=["one"], summary="First")
        first = research.save("session", answer)
        answer.update(summary="Second", sources=["two"])
        second = research.save("session", answer)
        self.assertEqual([t["id"] for t in research.sessions()], [second, first])
        self.assertEqual(research.turn("session", first)["sources"], ["one"])
        self.assertIsNone(research.turn("other", first))

    def test_source_changes_reuse_passages(self):
        model = DeterministicFakeEmbedding(size=16)
        store = Chroma(collection_name="test-" + uuid4().hex, embedding_function=model)
        self.addCleanup(store.delete_collection)
        self.enterContext(patch.object(rag, "vector_store", store))
        self.enterContext(patch.object(rag, "initialize_components"))
        loader = self.enterContext(patch.object(rag, "load_page"))
        loader.side_effect = [[Document(page_content=t)] for t in ("alpha", "beta")]
        with patch.object(store, "add_texts", wraps=store.add_texts) as add:
            for sources in (["a"], ["a", "b"], ["b"], ["a", "b"]):
                list(rag.process_urls(sources, "session"))
            self.assertEqual(add.call_count, 2)
        # Reconstruct a lost in-memory index from saved text without fetching pages.
        list(rag.process_urls(["a"], "session", reset=True))
        self.assertEqual(loader.call_count, 2)
        self.assertEqual(store.get()["documents"], ["alpha"])

    def test_blank_pdf(self):
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        data = io.BytesIO()
        writer.write(data)
        with self.assertRaisesRegex(ValueError, "No text"):
            research.upload(data.getvalue(), "empty.pdf")

    def test_highlight_original_fragments(self):
        text = "📚 A “quick”   test with another\nline."
        spans = rag.quote_spans('a "quick" test … another line', text)
        self.assertEqual([text[a:b] for a, b in spans], ["A “quick”   test", "another\nline"])
        self.assertEqual(rag.quote_spans("another line … quick", text), [])

    def test_context_is_separate_from_current_evidence(self):
        model = Mock()
        model.invoke.return_value = rag.Comparison(summary="Unsupported", findings=[])
        with patch.object(rag, "comparer", model), patch.object(rag, "vector_store", Mock()), \
                patch.object(rag, "embeddings"), patch.object(rag, "retrieve") as search:
            search.return_value = [dict(id="P1", source="one", text="Today")]
            result = list(rag.compare_sources_steps("When?", ["one"], dict(
                question="Refunds?", summary="Old answer")))[-1][1]
        self.assertIn("Refunds?", search.call_args.args[2])
        self.assertIn("Old answer", model.invoke.call_args.args[0])
        self.assertIn("Insufficient", result["summary"])

    def test_refresh_and_isolated_failures(self):
        model = DeterministicFakeEmbedding(size=16)
        store = Chroma(collection_name="test-" + uuid4().hex, embedding_function=model)
        self.addCleanup(store.delete_collection)
        self.enterContext(patch.object(rag, "vector_store", store))
        self.enterContext(patch.object(rag, "initialize_components"))
        loader = self.enterContext(patch.object(rag, "load_page"))
        pages = {"a": ["old"], "b": RuntimeError("offline"), "a2": ["new"]}

        def load(url):
            value = pages[url]
            if isinstance(value, Exception):
                raise value
            return [Document(page_content=t) for t in value]
        loader.side_effect = load
        events = [e for e in rag.process_urls(["a", "b"], "session") if isinstance(e, dict)]
        self.assertIn({"source": "b", "state": "failed"}, events)
        self.assertEqual(events[-1], {"source": "a", "state": "indexed"})
        pages["a"] = ["new"]
        list(rag.process_urls(["a"], "session"))
        self.assertEqual(store.get()["documents"], ["old"])  # reused without fetching
        list(rag.process_urls(["a"], "session", refresh=["a"]))
        self.assertEqual(store.get()["documents"], ["new"])

    def test_failed_refresh_keeps_old_passages(self):
        model = DeterministicFakeEmbedding(size=16)
        store = Chroma(collection_name="test-" + uuid4().hex, embedding_function=model)
        self.addCleanup(store.delete_collection)
        self.enterContext(patch.object(rag, "vector_store", store))
        self.enterContext(patch.object(rag, "initialize_components"))
        loader = self.enterContext(patch.object(rag, "load_page"))
        loader.side_effect = [[Document(page_content="kept")], []]
        list(rag.process_urls(["a"], "session"))
        list(rag.process_urls(["a"], "session", refresh=["a"]))  # the page is now unreachable
        self.assertEqual(store.get()["documents"], ["kept"])
        self.assertEqual(research.snapshot("session", "a"), ["kept"])

    def test_large_table_indexes_and_refreshes(self):
        # more rows than Chroma accepts in one call, and within the 10,000-row upload limit
        model = DeterministicFakeEmbedding(size=16)
        store = Chroma(collection_name="test-" + uuid4().hex, embedding_function=model)
        self.addCleanup(store.delete_collection)
        self.enterContext(patch.object(rag, "vector_store", store))
        self.enterContext(patch.object(rag, "initialize_components"))
        rows = "\n".join(f"item {n},{n}" for n in range(6_000))
        source = research.upload(f"Name,Units\n{rows}".encode(), "large.csv")
        for refresh in ([], [source]):
            events = list(rag.process_urls([source], "session", refresh=refresh))
            self.assertIn({"source": source, "state": "indexed"}, events)
            documents = store.get(where={"source": source}, include=["documents"])["documents"]
            self.assertEqual(len(documents), 6_000)
            self.assertEqual(len(set(documents)), 6_000)
