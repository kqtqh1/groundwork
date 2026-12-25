"""Language-aware tokens, claim-level support and the semantic cache. Run with python -m unittest tests.test_answer_pipeline."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from groundwork import rag
from groundwork import retrieval
from groundwork import semantic_cache
from groundwork.retrieval import tokens


class TokenTests(unittest.TestCase):
    def test_filipino_function_words_are_dropped(self):
        self.assertEqual(tokens("Magkano ang express na pagpapadala sa Dalisay?"),
                         ["magkano", "express", "pagpapadala", "dalisay"])

    def test_hyphenated_prefix_also_yields_the_stem(self):
        self.assertEqual(tokens("Pwede bang mag-refund?"), ["pwede", "bang", "mag-refund", "refund"])
        self.assertEqual(tokens("AX-19 code"), ["ax-19", "code"])  # codes are not split


class SupportTests(unittest.TestCase):
    def statements(self, *specs):
        return [dict(verified=v, quote=q, unquoted_numbers=u) for v, q, u in specs]

    def test_labels(self):
        ok = self.statements((True, "Refunds within 30 days.", []), (True, "60 days after delivery.", []))
        self.assertEqual(rag.support("Refund window: 30 vs 60 days", ok), "supported")
        self.assertEqual(rag.support("Refund window: 45 days", ok), "partially supported")  # 45 not quoted
        mixed = self.statements((True, "Refunds within 30 days.", []), (False, "made up", []))
        self.assertEqual(rag.support("Refund window", mixed), "partially supported")
        self.assertEqual(rag.support("Refund window", self.statements((False, "x", []))), "unsupported")
        paraphrase = self.statements((True, "Refunds within 30 days.", ["31"]))
        self.assertEqual(rag.support("Refund window", paraphrase), "partially supported")

    def test_thousands_separators_match(self):
        self.assertEqual(rag.support("Headcount 1240", self.statements((True, "1,240 employees", []))), "supported")

    def test_reconcile_keeps_rejected_claims_inspectable(self):
        passages = [dict(id="P1", source="a", text="Refunds within 30 days.")]
        statement = SimpleNamespace(passage_id="P1", quote="Refunds within 90 days.", says="90 days")
        comparison = SimpleNamespace(findings=[SimpleNamespace(point="Refunds: 90 days", status="single", statements=[statement])])
        [finding] = rag.reconcile(comparison, passages, ["a"])
        self.assertEqual(finding["support"], "unsupported")
        self.assertFalse(finding["statements"][0]["verified"])


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.cache = semantic_cache.SemanticCache(threshold=0.9, ttl=60, size=2)

    def test_similar_question_hits_and_returns_a_copy(self):
        self.cache.put("How long is the refund window?", [1, 0], ["a", "b"], {"summary": "30 days"})
        result, match = self.cache.get("how long is the refund window", [0.99, 0.1], ["b", "a"])
        self.assertEqual(result, {"summary": "30 days"})
        self.assertGreaterEqual(match["similarity"], 0.9)
        result["summary"] = "changed"
        self.assertEqual(self.cache.get("How long is the refund window?", [1, 0], ["a", "b"])[0]["summary"], "30 days")

    def test_guards_block_different_numbers_negation_and_names(self):
        self.cache.put("Can I return it within 30 days?", [1, 0], ["a"], {"summary": "yes"})
        self.assertIsNone(self.cache.get("Can I return it within 60 days?", [1, 0], ["a"]))
        self.assertIsNone(self.cache.get("Can I not return it within 30 days?", [1, 0], ["a"]))
        self.cache.put("Where did Orchid open stores?", [0, 1], ["a"], {"summary": "Cebu"})
        self.assertIsNone(self.cache.get("Where did Palm open stores?", [0, 1], ["a"]))
        self.assertEqual(self.cache.stats()["guarded"], 3)

    def test_different_sources_dissimilar_questions_expiry_size_and_invalidation(self):
        self.cache.put("q one", [1, 0], ["a"], {"n": 1})
        self.assertIsNone(self.cache.get("q one", [1, 0], ["a", "b"]))  # other source set
        self.assertIsNone(self.cache.get("something else", [0, 1], ["a"]))  # below threshold
        self.cache.put("q two", [0, 1], ["b"], {"n": 2})
        self.cache.put("q three", [1, 1], ["c"], {"n": 3})
        self.assertEqual(self.cache.stats()["entries"], 2)  # size limit evicted the oldest
        self.cache.invalidate(["b"])
        self.assertIsNone(self.cache.get("q two", [0, 1], ["b"]))
        self.cache.ttl = -1
        self.assertIsNone(self.cache.get("q three", [1, 1], ["c"]))
        self.assertEqual(self.cache.stats()["entries"], 0)

    def test_pipeline_reuses_answer_and_skips_follow_ups(self):
        calls = []

        def compare(query, passages):
            calls.append(query)
            yield ("result", {"summary": "s", "sources": ["a"], "findings": [
                {"point": "p", "status": "single", "statements": [{"source": 1, "verified": True, "quote": "q"}]}]})

        model = SimpleNamespace(embed_query=lambda q: [1.0, 0.0])
        with patch.object(semantic_cache, "cache", self.cache), patch.object(rag, "vector_store", SimpleNamespace(get=lambda **_: {"documents": ["text"]})), \
                patch.object(rag, "embeddings", return_value=model), patch.object(rag, "retrieve", return_value=[]), \
                patch.object(rag, "compare_passages", compare), patch.dict("os.environ", {"GROUNDWORK_SEMANTIC_CACHE": "on"}):
            first = list(rag.compare_sources_steps("Refund window?", ["a"]))[-1][1]
            second = list(rag.compare_sources_steps("Refund window", ["a"]))[-1][1]  # same name casing: a capitalized first word is guarded
            list(rag.compare_sources_steps("Refund window?", ["a"], previous={"question": "x", "summary": "y"}))
            with patch.dict("os.environ", {"GROUNDWORK_SEMANTIC_CACHE": "off"}):
                list(rag.compare_sources_steps("Refund window?", ["a"]))
        self.assertNotIn("cached", first)
        self.assertEqual(second["cached"]["question"], "Refund window?")
        self.assertEqual(len(calls), 3)  # the repeat was served from the cache; follow-up and disabled were not


    def test_stats_and_clear_endpoints(self):
        from fastapi.testclient import TestClient
        from groundwork import app
        self.cache.put("q", [1, 0], ["a"], {"n": 1})
        with patch.object(semantic_cache, "cache", self.cache), TestClient(app.app, base_url="http://127.0.0.1:8000") as client:
            stats = client.get("/api/cache").json()
            self.assertEqual((stats["entries"], stats["hit_rate"]), (1, None))  # no lookups yet: unknown, not zero
            self.assertEqual(client.delete("/api/cache").status_code, 204)
            self.assertEqual(client.get("/api/cache").json()["entries"], 0)

class ReviewRegressionTests(unittest.TestCase):
    def test_symbols_negation_and_first_word_names_block_reuse(self):
        cache = semantic_cache.SemanticCache(threshold=0.9)
        cache.put("Is the fee 5%?", [1, 0], ["a"], {"n": 1})
        self.assertIsNone(cache.get("Is the fee $5?", [1, 0], ["a"]))
        cache.put("Can a fee be > 100?", [1, 0], ["a"], {"n": 2})
        self.assertIsNone(cache.get("Can a fee be < 100?", [1, 0], ["a"]))
        cache.put("Should I pay?", [0, 1], ["a"], {"n": 3})
        self.assertIsNone(cache.get("Shouldn't I pay?", [0, 1], ["a"]))
        cache.put("Aster refund window?", [1, 1], ["a"], {"n": 4})
        self.assertIsNone(cache.get("Birch refund window?", [1, 1], ["a"]))

    def test_decimal_comma_and_thousands(self):
        self.assertEqual(rag.numbers("3,5 litres and 1,240 staff"), {"3.5", "1240"})

    def test_english_terms_survive_filipino_stopwords(self):
        self.assertEqual(tokens("Can a PA sign? May 2024"), ["pa", "sign", "may", "2024"])

    def test_unverified_answers_are_not_cached(self):
        cache = semantic_cache.SemanticCache()

        def compare(query, passages):
            yield ("result", {"summary": "s", "sources": ["a"], "findings": [
                {"point": "p", "status": "single", "statements": [{"source": 1, "verified": False, "quote": "q"}]}]})

        model = SimpleNamespace(embed_query=lambda q: [1.0, 0.0])
        with patch.object(semantic_cache, "cache", cache), patch.object(rag, "vector_store", SimpleNamespace(get=lambda **_: {"documents": []})), \
                patch.object(rag, "embeddings", return_value=model), patch.object(rag, "retrieve", return_value=[]), \
                patch.object(rag, "compare_passages", compare):
            list(rag.compare_sources_steps("q?", ["a"]))
        self.assertEqual(cache.stats()["entries"], 0)


class SettingsTests(unittest.TestCase):
    def test_answers_from_another_reranker_are_not_reused(self):
        cache = semantic_cache.SemanticCache()
        cache.put("Refund window?", [1, 0], ["a"], {"n": 1})
        self.assertIsNone(cache.get("Refund window?", [1, 0], ["a"], "cross-encoder"))
        cache.invalidate(["a"])
        self.assertEqual(cache.stats()["entries"], 0)

    def test_request_settings_override_the_environment(self):
        cache, rerankers = semantic_cache.SemanticCache(), []

        def compare(query, passages):
            yield ("result", {"summary": "s", "sources": ["a"], "findings": [
                {"point": "p", "status": "single", "statements": [{"source": 1, "verified": True, "quote": "q"}]}]})

        def retrieve(*args, reranker=None, **kwargs):
            rerankers.append(reranker)
            return []

        model = SimpleNamespace(embed_query=lambda q: [1.0, 0.0])
        with patch.object(semantic_cache, "cache", cache), patch.object(rag, "vector_store", SimpleNamespace(get=lambda **_: {"documents": []})), \
                patch.object(rag, "embeddings", return_value=model), patch.object(rag, "retrieve", retrieve), \
                patch.object(rag, "compare_passages", compare), \
                patch.dict("os.environ", {"GROUNDWORK_SEMANTIC_CACHE": "off", "GROUNDWORK_RERANKER": "cross-encoder"}):
            list(rag.compare_sources_steps("Refund window?", ["a"], reranker="fusion", cache=True))
            list(rag.compare_sources_steps("Refund window?", ["a"], reranker="cross-encoder", cache=True))
            list(rag.compare_sources_steps("Refund window?", ["a"]))  # environment: cross-encoder, cache off
        self.assertEqual(rerankers, [None, "cross-encoder", "cross-encoder"])
        self.assertEqual(cache.stats()["entries"], 2)  # one answer per reranker

    def test_settings_endpoint_loads_nothing(self):
        from fastapi.testclient import TestClient
        from groundwork import app
        with patch.object(retrieval, "cross_encoder", side_effect=AssertionError("loaded")), \
                patch.dict("os.environ", {"GROUNDWORK_SEMANTIC_CACHE": "off"}), TestClient(app.app, base_url="http://127.0.0.1:8000") as client:
            body = client.get("/api/settings").json()
        self.assertEqual((body["reranker"], body["cache"]), ("fusion", False))
        self.assertIsInstance(body["cross_encoder_cached"], bool)
        self.assertEqual(client.post("/api/ask", json={"question": "q", "reranker": "other"}).status_code, 422)

    def test_missing_key_is_named_in_the_error(self):
        from fastapi.testclient import TestClient
        from groundwork import app

        def compare(*args):
            raise ConnectionError("Illegal header value b'Bearer '")
            yield

        with patch.object(app, "indexed_urls", ["a"]), patch.object(app, "active_session", None), \
                patch.object(rag, "compare_sources_steps", compare), patch.dict("os.environ", {"GROQ_API_KEY": ""}), \
                self.assertLogs("groundwork", "ERROR"), TestClient(app.app, base_url="http://127.0.0.1:8000") as client:
            body = client.post("/api/ask", json={"question": "q"}).text
        self.assertIn("No Groq API key is set", body)

    def test_summary_numbers_are_checked_against_verified_quotes(self):
        findings = [{"statements": [{"quote": "Refunds last 60 days, up to 1,240 pesos", "verified": True},
                                    {"quote": "Refunds last 90 days", "verified": False}]}]

        def check(summary):
            return rag.unquoted_summary_numbers(summary, findings)
        self.assertEqual(check("Refunds last 60 days, up to 1240 pesos."), [])
        self.assertEqual(check("Refunds last 999 days, or 90, not 60. Again: 999."), ["999", "90"])  # 90 is only in a rejected quote
        self.assertEqual(check("Source 1 and sources 2, 3 and 4 agree [P5]: 60 days."), [])
        self.assertEqual(check("Refunds are accepted."), [])

    def test_ask_reports_unquoted_summary_numbers(self):
        from fastapi.testclient import TestClient
        from groundwork import app

        def compare(*args):
            yield ("result", {"summary": "Refunds last 999 days.", "sources": ["a"], "findings": [
                {"point": "p", "status": "single", "statements": [{"quote": "Refunds last 60 days", "verified": True}]}]})

        with patch.object(app, "indexed_urls", ["a"]), patch.object(app, "active_session", None), \
                patch.object(rag, "compare_sources_steps", compare), \
                TestClient(app.app, base_url="http://127.0.0.1:8000") as client:
            body = client.post("/api/ask", json={"question": "q"}).text
        self.assertIn('"summary_unquoted_numbers": ["999"]', body)


if __name__ == "__main__":
    unittest.main()
