"""Small, deterministic evidence labels for two fictional store policies."""
from datetime import datetime, timezone
from threading import Lock
from time import perf_counter
from uuid import uuid4

from langchain_chroma import Chroma
from langchain_core.callbacks.usage import get_usage_metadata_callback

import rag
from retrieval import retrieve

SOURCES = ["Aster", "Birch"]
# Each row contains one passage from each store. None means no expected citation.
CASES = [
    ("How long is the refund window?", "conflict",
     "Request a refund within 30 days of delivery.", "We accept refund requests for 60 days after delivery."),
    ("What does standard shipping cost?", "agreed",
     "Standard shipping is free on all orders.", "We offer free standard shipping."),
    ("Which items does code AX-19 cover?", "single",
     "AX-19 applies only to travel bags.", None),
    ("How do I prove I bought the product?", "agreed",
     "A receipt is required for returns.", "Bring your receipt to make a return."),
    ("How many years of coverage do repairs have?", "conflict",
     "Our repair warranty lasts two years.", "Repairs carry a one year guarantee."),
    ("Can I collect my order on Sunday?", "conflict",
     "Sunday pickup is available until noon.", "The pickup desk is closed on Sundays."),
    ("When will my money appear in my account?", "agreed",
     "Banks post refunds within five business days.", "Allow five business days for refund processing by your bank."),
    ("How much does express shipping cost?", "conflict",
     "Express shipping costs $12 per order.", "Express shipping costs $8 per order."),
]
DISTRACTORS = [
    "AX-91 covers laptop bags. AX-90 covers boots.",
    "Shipping times depend on the destination and order date.",
    "A refund request must include the original order number.",
    "Store credit has no expiration date. Check your account for the balance.",
    "The Sunday newsletter features travel tips and discount codes.",
    "Coverage for accidental damage is sold separately.",
    "Express checkout saves your billing address for future orders.",
    "For receipt corrections contact the accounts department.",
]
running = Lock()
latest = {}


def score_answer(result, expected, gold):
    verified = [s for f in result["findings"] for s in f["statements"] if s["verified"]]
    labels = []
    for f in result["findings"]:
        cited = {s["passage_id"] for s in f["statements"] if s["verified"]}
        if gold and gold <= cited:
            labels.append(f["status"])
    return dict(verified=len(verified), quotes=sum(len(f["statements"]) for f in result["findings"]),
                correct=labels == [expected], predicted=", ".join(labels) or "Missing evidence",
                summary=result["summary"])


def evidence_ranks(passages, evidence):
    """Keep the first hit for each target and count ranks within each source."""
    counts = {}
    hits = {}
    for p in passages:
        src = p["source"]
        counts[src] = counts.get(src, 0) + 1
        hits.setdefault((src, p["text"]), (counts[src], p["id"]))
    ranks = [hits[target][0] if target in hits else None for target in evidence]
    ids = {hits[target][1] for target in evidence if target in hits}
    return ranks, ids


def benchmark(generate=False):
    model = rag.embeddings()
    if generate:
        rag.initialize_components()
    store = Chroma(collection_name="eval-" + uuid4().hex, embedding_function=model)
    try:
        for i, src in enumerate(SOURCES):
            texts = [case[i+2] for case in CASES if case[i+2]] + DISTRACTORS
            store.add_texts(texts, metadatas=[{"source": src} for _ in texts])
        rows = []
        for question, expected, *answers in CASES:
            gold = [(src, text) for src, text in zip(SOURCES, answers) if text]
            row = dict(question=question, expected=expected, evidence=gold, total=len(gold))
            for mode in ("dense", "hybrid"):
                start = perf_counter()
                passages = retrieve(store, model, question, SOURCES, hybrid=mode == "hybrid")
                row[mode + "_ms"] = round(1000 * (perf_counter() - start), 1)
                row[mode], hits = evidence_ranks(passages, gold)
            if generate:
                start = perf_counter()
                with get_usage_metadata_callback() as usage:
                    result = list(rag.compare_passages(question, passages))[-1][1]
                row["tokens"] = sum(m["total_tokens"] for m in usage.usage_metadata.values()) or None
                row.update(score_answer(result, expected, hits if len(hits) == len(gold) else set()))
                row["generation_ms"] = round(1000 * (perf_counter() - start))
            rows.append(row)
        return dict(rows=rows, generated=generate, time=datetime.now(timezone.utc).isoformat())
    finally:
        store.delete_collection()


def preview():
    return {"rows": [dict(question=q, expected=status,
                          evidence=[(src, t) for src, t in zip(SOURCES, answers) if t])
                     for q, status, *answers in CASES]}
