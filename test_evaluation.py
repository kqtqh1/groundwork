"""Run with python -m unittest test_evaluation."""
import unittest
from uuid import uuid4
from unittest.mock import Mock, patch

from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_chroma import Chroma

import evaluation
import rag
from retrieval import CachedEmbeddings, bm25, rerank, retrieve, split_pages


class EvaluationTests(unittest.TestCase):
    def test_order(self):
        self.assertFalse(rag.quote_in_passage("last … first", "first then last"))

    def test_cache(self):
        model = Mock()
        model.embed_documents.return_value = [[1], [2]]
        cache = CachedEmbeddings(model)
        self.assertEqual(cache.embed_documents(["a", "b", "a"]), [[1], [2], [1]])
        self.assertEqual(cache.embed_documents(["b"]), [[2]])
        model.embed_documents.assert_called_once_with(["a", "b"])

    def test_hybrid(self):
        self.assertEqual(bm25(["ax-19"], ["AX-91", "AX-19"]), ["AX-19"])
        store, model = Mock(), Mock()
        store.similarity_search_by_vector.return_value = [Document(page_content="hello")]
        store.get.return_value = {"documents": ["hello", "AX-19"]}
        result = retrieve(store, model, "AX-19", ["a", "b"])
        self.assertEqual([p["source"] for p in result], ["a", "a", "b", "b"])
        model.embed_query.assert_called_once()

    def test_duplicate_passages_get_one_vote(self):
        dense = ["best", "boilerplate", "boilerplate"]
        self.assertEqual(rerank("unrelated", dense, dense), ["best", "boilerplate"])

    def test_first_source_miss(self):
        evidence = [("Aster", "a"), ("Birch", "b")]
        passages = [dict(source="Aster", text="other", id="P1"),
                    dict(source="Birch", text="b", id="P2")]
        ranks, ids = evaluation.evidence_ranks(passages, evidence)
        self.assertEqual(ranks, [None, 1])
        self.assertEqual(ids, {"P2"})

    def test_benchmark_preserves_live_collection(self):
        model = DeterministicFakeEmbedding(size=16)
        live = Chroma(collection_name="test-" + uuid4().hex, embedding_function=model)
        self.addCleanup(live.delete_collection)
        live.add_texts(["alpha", "beta"], metadatas=[{"source": "Aster"}, {"source": "Birch"}])
        with patch.object(rag, "embeddings", return_value=model):
            rows = evaluation.benchmark()["rows"]
        self.assertEqual(len(rows), len(evaluation.CASES))
        for row in rows:
            for mode in ("dense", "hybrid"):
                self.assertEqual(len(row[mode]), len(row["evidence"]))
                self.assertTrue(all(rank in (None, 1, 2, 3) for rank in row[mode]))
        passages = retrieve(live, model, "beta", ["Aster", "Birch"])
        self.assertEqual([(p["source"], p["text"]) for p in passages],
                         [("Aster", "alpha"), ("Birch", "beta")])

    def test_chunks(self):
        docs = split_pages([Document(page_content="x"*3000, metadata={"source": "s"})])
        self.assertTrue(all(len(d.page_content) <= 1000 and d.metadata["source"] == "s" for d in docs))

    def test_abstain(self):
        with patch.object(rag, "comparer") as model:
            model.invoke.return_value = rag.Comparison(summary="Unsupported", findings=[])
            result = list(rag.compare_passages("?", [{"id":"P1", "source":"a", "text":"hi"}]))[-1][1]
            self.assertIn("Insufficient", result["summary"])

    def test_labels_require_verified_evidence(self):
        answer = dict(summary="", findings=[dict(status="conflict", statements=[
            dict(passage_id="P1", verified=True), dict(passage_id="P2", verified=False)])])
        score = evaluation.score_answer(answer, "conflict", {"P1", "P2"})
        self.assertFalse(score["correct"])
        self.assertEqual(score["verified"], 1)
        answer["findings"][0]["statements"][1]["verified"] = True
        self.assertTrue(evaluation.score_answer(answer, "conflict", {"P1", "P2"})["correct"])
