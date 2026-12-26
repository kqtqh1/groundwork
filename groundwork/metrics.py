"""Deterministic retrieval and answer metrics. Pure functions, no models.

Retrieval runs per source, so each source has its own ranked list. A case's
`ranked` argument maps source -> passage IDs in rank order (at most K each).
Metrics return None when they are undefined for a case (for example, recall
when no evidence is expected) so averages never count them as zero.
"""
import os
from math import log2
from statistics import mean, median


def retrieval_scores(ranked, expected, k):
    """Recall, precision, hit, reciprocal rank and NDCG for one case.

    `ranked` maps source -> retrieved passage IDs in rank order; `expected` maps
    source -> expected passage IDs; `k` is the per-source list size.
    - recall: expected passages retrieved / expected passages
    - precision: expected passages retrieved / passages retrieved
    - hit: 1 if any expected passage was retrieved
    - rr: 1 / best rank of any expected passage, each rank counted within its own source's list
    - ndcg: mean over sources that hold evidence of DCG@k / ideal DCG@k, binary relevance
    """
    wanted = {pid for ids in expected.values() for pid in ids}
    retrieved = [pid for ids in ranked.values() for pid in ids]
    if not wanted:
        return dict(recall=None, precision=None, hit=None, rr=None, ndcg=None)
    found = wanted.intersection(retrieved)
    ranks = [ids.index(pid) + 1 for ids in ranked.values() for pid in ids if pid in wanted]
    gains = []
    for source, gold in expected.items():
        if not gold:
            continue
        ids = ranked.get(source, [])[:k]
        dcg = sum(1 / log2(i + 2) for i, pid in enumerate(ids) if pid in gold)
        ideal = sum(1 / log2(i + 2) for i in range(min(len(gold), k)))
        gains.append(dcg / ideal)
    return dict(recall=len(found) / len(wanted),
                precision=len(found) / len(retrieved) if retrieved else None,
                hit=float(bool(found)), rr=1 / min(ranks) if ranks else 0.0,
                ndcg=mean(gains))


def answer_scores(result, case, evidence_ids):
    """Score a generated comparison against a case. `evidence_ids` maps expected
    passage IDs to the prompt IDs (P1, P2…) they had in this run.

    - verified_rate: verified quotes / all quotes (None when there are no quotes)
    - abstained: no verified evidence, so the summary is the insufficient-evidence message
    - abstention_correct: abstained exactly when the case is unanswerable
    - classification_correct: a finding citing every expected passage with verified quotes has the expected label
    - contradiction_correct: for conflict cases, whether a conflict was found on the expected evidence
    """
    statements = [s for f in result["findings"] for s in f["statements"]]
    verified = [s for s in statements if s["verified"]]
    abstained = not verified
    # every expected passage must have reached the prompt; a missing one fails the label
    gold = {evidence_ids[p] for p in case["expected_evidence"]} if all(p in evidence_ids for p in case["expected_evidence"]) else None
    labels = [f["status"] for f in result["findings"]
              if gold and gold <= {s["passage_id"] for s in f["statements"] if s["verified"]}]
    expected = case["expected_classification"]
    return dict(
        quotes=len(statements), verified=len(verified),
        verified_rate=len(verified) / len(statements) if statements else None,
        abstained=abstained, abstention_correct=abstained == (not case["answerable"]),
        predicted=", ".join(labels) or ("abstained" if abstained else "missing evidence"),
        classification_correct=None if expected == "none" else labels == [expected],
        contradiction_correct=("conflict" in labels) if expected == "conflict" else None)


def average(values):
    values = [v for v in values if v != None]
    return mean(values) if values else None


def percentile(values, q):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    index = min(len(values) - 1, max(0, round(q * (len(values) - 1))))
    return values[index]


def summarize(rows, mode):
    """Aggregate per-case rows for one retrieval mode. Undefined values are skipped, and counted."""
    scores = [r[mode] for r in rows if mode in r]
    latencies = [r[mode + "_ms"] for r in rows if mode + "_ms" in r]
    out = {name: average(s[name] for s in scores) for name in ("recall", "precision", "hit", "rr", "ndcg")}
    out.update(cases=len(scores), scored=sum(s["recall"] is not None for s in scores),
               latency_ms=dict(mean=average(latencies), median=median(latencies) if latencies else None,
                               p95=percentile(latencies, 0.95)))
    return out


def summarize_answers(rows):
    answers = [r["answer"] for r in rows if r.get("answer")]
    if not answers:
        return None
    return dict(
        cases=len(answers),
        verified_rate=average(a["verified_rate"] for a in answers),
        abstention_accuracy=average(float(a["abstention_correct"]) for a in answers),
        classification_accuracy=average(None if a["classification_correct"] is None else float(a["classification_correct"]) for a in answers),
        contradiction_accuracy=average(None if a["contradiction_correct"] is None else float(a["contradiction_correct"]) for a in answers),
        generation_ms=average(r.get("generation_ms") for r in rows if r.get("answer")),
        tokens=sum(r.get("tokens") or 0 for r in rows) or None)


def group_by(rows, key, mode):
    groups = {}
    for row in rows:
        groups.setdefault(row[key], []).append(row)
    return {name: summarize(items, mode) for name, items in sorted(groups.items())}
