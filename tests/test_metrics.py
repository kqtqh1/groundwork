"""Hand-computed checks for the deterministic metrics."""
import unittest
from math import log2

from groundwork import metrics


class RetrievalMetricTests(unittest.TestCase):
    def test_two_sources(self):
        ranked = {"a": ["A2", "A1", "A9"], "b": ["B7", "B8", "B9"]}
        s = metrics.retrieval_scores(ranked, {"a": ["A1"], "b": ["B1"]}, k=3)
        self.assertEqual(s["recall"], 0.5)          # A1 found, B1 missed
        self.assertAlmostEqual(s["precision"], 1 / 6)
        self.assertEqual(s["hit"], 1.0)
        self.assertEqual(s["rr"], 0.5)              # A1 ranked second in its source
        # source a: DCG = 1/log2(3), ideal = 1; source b: 0
        self.assertAlmostEqual(s["ndcg"], (1 / log2(3) + 0) / 2)

    def test_perfect_and_miss(self):
        perfect = metrics.retrieval_scores({"a": ["A1", "A2"]}, {"a": ["A1", "A2"]}, k=3)
        self.assertEqual((perfect["recall"], perfect["rr"], perfect["ndcg"]), (1.0, 1.0, 1.0))
        miss = metrics.retrieval_scores({"a": ["X"]}, {"a": ["A1"]}, k=3)
        self.assertEqual((miss["recall"], miss["hit"], miss["rr"], miss["ndcg"]), (0.0, 0.0, 0.0, 0.0))

    def test_unanswerable_is_undefined_not_zero(self):
        s = metrics.retrieval_scores({"a": ["A1"]}, {"a": []}, k=3)
        self.assertTrue(all(v is None for v in s.values()))
        rows = [{"hybrid": s, "hybrid_ms": 5.0},
                {"hybrid": metrics.retrieval_scores({"a": ["A1"]}, {"a": ["A1"]}, k=3), "hybrid_ms": 15.0}]
        summary = metrics.summarize(rows, "hybrid")
        self.assertEqual(summary["recall"], 1.0)    # the unanswerable case is skipped, not averaged as 0
        self.assertEqual((summary["cases"], summary["scored"]), (2, 1))
        self.assertEqual(summary["latency_ms"]["median"], 10.0)

    def test_average_of_nothing_is_none(self):
        self.assertIsNone(metrics.average([None, None]))
        self.assertIsNone(metrics.percentile([], 0.95))
        self.assertIsNone(metrics.retrieval_scores({"a": []}, {"a": ["A1"]}, k=3)["precision"])


class AnswerMetricTests(unittest.TestCase):
    CASE = dict(expected_evidence=["A1", "B1"], expected_classification="conflict", answerable=True)

    def result(self, *verified, status="conflict"):
        return dict(summary="", findings=[dict(status=status, statements=[
            dict(passage_id=f"P{i + 1}", verified=v) for i, v in enumerate(verified)])])

    def test_label_needs_every_expected_quote_verified(self):
        ids = {"A1": "P1", "B1": "P2"}
        weak = metrics.answer_scores(self.result(True, False), self.CASE, ids)
        self.assertFalse(weak["classification_correct"])
        self.assertFalse(weak["contradiction_correct"])
        self.assertEqual(weak["verified_rate"], 0.5)
        strong = metrics.answer_scores(self.result(True, True), self.CASE, ids)
        self.assertTrue(strong["classification_correct"] and strong["contradiction_correct"])

    def test_missing_evidence_fails_the_label(self):
        # B1 never reached the prompt, so a conflict citing only A1 must not count
        partial = metrics.answer_scores(self.result(True), self.CASE, {"A1": "P1"})
        self.assertFalse(partial["classification_correct"])
        self.assertFalse(partial["contradiction_correct"])

    def test_abstention(self):
        none = dict(expected_evidence=[], expected_classification="none", answerable=False)
        quiet = metrics.answer_scores(dict(summary="", findings=[]), none, {})
        self.assertTrue(quiet["abstained"] and quiet["abstention_correct"])
        self.assertIsNone(quiet["classification_correct"])
        self.assertIsNone(quiet["verified_rate"])
        wrong = metrics.answer_scores(dict(summary="", findings=[]), self.CASE, {"A1": "P1", "B1": "P2"})
        self.assertFalse(wrong["abstention_correct"])


if __name__ == "__main__":
    unittest.main()
