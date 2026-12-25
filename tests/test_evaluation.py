"""Run with python -m unittest tests.test_evaluation."""
import unittest
from uuid import uuid4
from unittest.mock import Mock, patch

from langchain_core.documents import Document
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_chroma import Chroma

from groundwork import evaluation
from groundwork import rag
from groundwork.retrieval import CachedEmbeddings, bm25, rerank, retrieve, split_pages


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

    def test_benchmark_preserves_live_collection(self):
        model = DeterministicFakeEmbedding(size=16)
        live = Chroma(collection_name="test-" + uuid4().hex, embedding_function=model)
        self.addCleanup(live.delete_collection)
        live.add_texts(["alpha", "beta"], metadatas=[{"source": "Aster"}, {"source": "Birch"}])
        stages = []
        with patch.object(rag, "embeddings", return_value=model):
            report = evaluation.benchmark(split="test", progress=lambda **p: stages.append(p))
        rows = report["rows"]
        self.assertEqual(len(rows), sum(c["split"] == "test" for c in evaluation.load()[1]))
        self.assertEqual(report["status"], "done")
        self.assertEqual(stages[-1]["done"], len(rows))
        for row in rows:
            for mode in ("dense", "hybrid"):
                self.assertTrue(all(len(ids) <= 3 for ids in row[mode + "_ranked"].values()))
                self.assertEqual(row[mode]["recall"] is None, not row["expected_evidence"])
        self.assertIsNone(report["answers"])  # no generation, so no answer metrics, not zeros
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

    def test_cancel_stops_before_next_case(self):
        with patch.object(rag, "embeddings", return_value=DeterministicFakeEmbedding(size=16)):
            report = evaluation.benchmark(cancelled=lambda: True)
        self.assertEqual((report["status"], report["rows"]), ("cancelled", []))

    def test_dataset_schema(self):
        corpus, cases = evaluation.load()
        owner = evaluation.passage_index(corpus)
        self.assertGreaterEqual(len(cases), 50)
        self.assertEqual(len({c["id"] for c in cases}), len(cases))
        self.assertEqual({c["language"] for c in cases}, {"en", "fil"})
        self.assertEqual(len({c["category"] for c in cases}), 8)
        self.assertTrue(any(c["split"] == "test" for c in cases))
        for c in cases:
            self.assertTrue(all(owner[p][0] in c["sources"] for p in c["expected_evidence"]), c["id"])
            self.assertEqual(c["answerable"], c["expected_classification"] != "none")

    def test_v2_quotes_resolve_to_one_chunk_each(self):
        corpus, cases = evaluation.load("v2")  # load() asserts one chunk per quote and unique chunks
        self.assertTrue(all(len(d["passages"]) >= 12 for d in corpus["documents"]))
        owner = evaluation.passage_index(corpus)
        for c in cases:
            self.assertEqual(len(c["evidence_quotes"]) > 0, len(c["expected_evidence"]) > 0, c["id"])
            for quote, pid in zip(c["evidence_quotes"], c["expected_evidence"]):
                self.assertIn(quote["quote"], owner[pid][1])
        dev = {s for c in cases if c["split"] == "dev" for s in c["sources"]}
        test = {s for c in cases if c["split"] == "test" for s in c["sources"]}
        self.assertFalse(dev & test)  # held out by document group
        v1_corpus, v1_cases = evaluation.load("v1")
        self.assertEqual([c["id"] for c in v1_cases], [c["id"] for c in cases])
        self.assertEqual(v1_cases[0]["expected_evidence"], ["A1", "B1"])

    def test_quote_on_two_chunks_is_rejected(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as root:
            Path(root, "d.md").write_text("# T\n\n## A\n\n" + "Same line. " * 60 + "\n\n## B\n\n" + "Same line. " + "Other. " * 90)
            corpus = {"documents": [{"id": "d", "file": "d.md"}]}
            cases = [{"id": "x", "expected_evidence": [{"source": "d", "quote": "Same line."}]}]
            with self.assertRaisesRegex(ValueError, "found in 2 chunks"):
                evaluation.chunk_dataset(Path(root), corpus, cases)

    def test_embedding_model_options(self):
        with self.assertRaises(ValueError):
            evaluation.embedding_model("not/a-model")
        with patch.object(rag, "embeddings", return_value="default"):
            self.assertEqual(evaluation.embedding_model(), "default")
            self.assertEqual(evaluation.embedding_model(rag.EMBEDDING_MODEL), "default")
        with patch("langchain_huggingface.HuggingFaceEmbeddings") as hf:
            evaluation._comparison_model.cache_clear()
            evaluation.embedding_model("BAAI/bge-small-en-v1.5")
            kwargs = hf.call_args.kwargs
            self.assertTrue(kwargs["query_encode_kwargs"]["prompt"].startswith("Represent this sentence"))
            self.assertNotIn("prompt", kwargs["encode_kwargs"])  # the instruction is for queries only
            evaluation._comparison_model.cache_clear()
            evaluation.embedding_model("Alibaba-NLP/gte-base-en-v1.5")
            self.assertTrue(hf.call_args.kwargs["model_kwargs"]["trust_remote_code"])
        evaluation._comparison_model.cache_clear()
        self.assertEqual(evaluation.EMBEDDING_MODELS[rag.EMBEDDING_MODEL]["query"], {"prompt_name": "query"})

    def test_cross_encoder_reorders_pool_and_drops_duplicates(self):
        from groundwork import retrieval
        fake = Mock()
        # higher score for passages containing "refund"; negative logits must still rank correctly
        fake.predict.side_effect = lambda pairs: [3.0 if "refund" in t else -0.5 for _, t in pairs]
        texts = ["shipping is free", "refund within 30 days", "refund within 30 days.", "pickup on sunday"]
        with patch.object(retrieval, "cross_encoder", return_value=fake):
            out = retrieval.cross_rerank("refund window", ["shipping is free", "pickup on sunday"], texts)
        self.assertEqual(out[0], "refund within 30 days")  # from the BM25 half of the pool
        self.assertEqual(len(out), 3)
        self.assertNotIn("refund within 30 days.", out)  # near-duplicate falls out of the top K
        with patch.object(retrieval, "cross_encoder", side_effect=AssertionError("not loaded lazily")):
            self.assertEqual(retrieval.cross_rerank("q", [], []), [])

    def test_rerank_mode_is_paired_and_optional(self):
        from groundwork import retrieval
        fake = Mock()
        fake.predict.side_effect = lambda pairs: [0.0] * len(pairs)
        with patch.object(rag, "embeddings", return_value=DeterministicFakeEmbedding(size=16)), \
                patch.object(retrieval, "cross_encoder", return_value=fake), \
                patch.object(evaluation, "cross_encoder", return_value=fake):
            plain = evaluation.benchmark(split="test")
            both = evaluation.benchmark(split="test", rerank=True)
        self.assertNotIn("rerank", plain["summary"])
        self.assertIsNone(plain["config"]["cross_encoder"])
        self.assertEqual(set(both["summary"]), {"dense", "hybrid", "rerank"})
        self.assertTrue(all("rerank_ranked" in r for r in both["rows"]))

    def test_generation_scores_offline(self):
        def compare(question, passages):
            pid = passages[0]["id"]
            yield ("result", {"summary": "s", "sources": [], "findings": [{"status": "single", "point": "p", "statements": [
                {"passage_id": pid, "verified": True}]}]})
        with patch.object(rag, "embeddings", return_value=DeterministicFakeEmbedding(size=16)), \
                patch.object(rag, "initialize_components"), patch.object(rag, "compare_passages", compare), \
                patch.dict("os.environ", {}, clear=False) as env:
            env.pop("GROQ_INPUT_PRICE_PER_M", None)
            report = evaluation.benchmark(generate=True, split="test")
        rows = report["rows"]
        self.assertTrue(all(r["answer"]["verified"] == 1 for r in rows))
        self.assertTrue(all(r["tokens"] is None for r in rows))  # no usage reported: unknown, not zero
        self.assertIsNone(report["usage"]["cost_usd"])
        self.assertIn("GROQ_INPUT_PRICE_PER_M", report["usage"]["cost_note"])
        self.assertIsNotNone(report["answers"]["abstention_accuracy"])
        unanswerable = [r for r in rows if not r["answerable"]]
        self.assertTrue(unanswerable and all(not r["answer"]["abstention_correct"] for r in unanswerable))
