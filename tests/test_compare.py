"""Offline checks for the quote verifier and status reconciler. Run: python -m tests.test_compare"""
from groundwork.rag import Comparison, Finding, Statement, quote_in_passage, reconcile

PASSAGES = [
    {"id": "P1", "source": "https://a.example/x", "text": "Refunds are issued within 30 days of purchase.\nShipping is free."},
    {"id": "P2", "source": "https://b.example/y", "text": "We issue refunds within 60 days.  Returns need a receipt."},
]
SOURCES = ["https://a.example/x", "https://b.example/y"]

# quote matching tolerates case, whitespace, curly quotes and ellipses, but not invented words
assert quote_in_passage("refunds are issued within 30 days", PASSAGES[0]["text"])
assert quote_in_passage("Refunds are issued … of purchase.", PASSAGES[0]["text"])
assert quote_in_passage("within 60 days. Returns need", PASSAGES[1]["text"])
assert not quote_in_passage("refunds within 45 days", PASSAGES[1]["text"])
assert not quote_in_passage("...", PASSAGES[0]["text"])

findings = reconcile(Comparison(summary="", findings=[
    Finding(point="Refund window", status="conflict", statements=[
        Statement(passage_id="P1", quote="within 30 days", says="30 days"),
        Statement(passage_id="P2", quote="within 90 days", says="60 days"),
        Statement(passage_id="P2", quote="within 90 days", says="60 days"),  # duplicate, dropped
    ]),
    # model claims agreement but only one source backs it
    Finding(point="Free shipping", status="agreed", statements=[Statement(passage_id="P1", quote="Shipping is free", says="free")]),
    # model claims single but two sources back it
    Finding(point="Refunds exist", status="single", statements=[
        Statement(passage_id="P1", quote="Refunds are issued", says="yes"),
        Statement(passage_id="P2", quote="We issue refunds", says="yes"),
    ]),
    # unknown passage id is dropped, leaving nothing, so the finding is dropped
    Finding(point="Ghost", status="single", statements=[Statement(passage_id="P9", quote="x", says="x")]),
]), PASSAGES, SOURCES)

assert [f["status"] for f in findings] == ["conflict", "single", "agreed"], findings
assert [s["verified"] for s in findings[0]["statements"]] == [True, False]
assert [s["source"] for s in findings[0]["statements"]] == [1, 2]
print("ok")
