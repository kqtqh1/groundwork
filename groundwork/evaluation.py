"""Retrieval and answer benchmark over the versioned dataset in evaluation_data/.

Retrieval scoring is deterministic and runs locally. Answer scoring sends one Groq
request per case (plus retries) and only runs when `generate=True`.

v1 stores pre-split passages. v2 and later store whole markdown documents and quote-based
evidence: documents are chunked with the app's own splitter at load time, and each quote is
resolved to the one chunk that contains it.
"""
import json
import os
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import perf_counter
from uuid import uuid4

from langchain_chroma import Chroma
from langchain_core.callbacks.usage import get_usage_metadata_callback
from langchain_core.documents import Document

from groundwork import metrics
from groundwork import rag
from groundwork.retrieval import CHUNK_OVERLAP, CHUNK_SIZE, CROSS_ENCODER, K, CachedEmbeddings, cross_encoder, retrieve, split_pages

DATA = Path(__file__).resolve().parents[1] / "evaluation_data"
DATASET_VERSION = "v2"
# Embedding models the benchmark knows how to call. Each is loaded only when asked for, and
# comparisons run with HF_HUB_OFFLINE=1, so nothing is downloaded unless the user opts in.
EMBEDDING_MODELS = {
    "Qwen/Qwen3-Embedding-0.6B": dict(query={"prompt_name": "query"}),
    "BAAI/bge-small-en-v1.5": dict(query={"prompt": "Represent this sentence for searching relevant passages: "}),
    "Alibaba-NLP/gte-base-en-v1.5": dict(model={"trust_remote_code": True}),
    "BAAI/bge-m3": {},
}
# "rerank" is hybrid candidates reordered by the cross-encoder; it only runs when asked for.
MODES = ("dense", "hybrid", "rerank")
GENERATION_MODEL = "openai/gpt-oss-20b"
running = Lock()
latest: dict = {}


@lru_cache(maxsize=4)
def load(version=DATASET_VERSION):
    corpus = json.loads((DATA / version / "corpus.json").read_text(encoding="utf-8"))
    cases = json.loads((DATA / version / "cases.json").read_text(encoding="utf-8"))["cases"]
    if version == "v1":
        return corpus, cases
    return chunk_dataset(DATA / version, corpus, cases)


def chunk_dataset(root, corpus, cases):
    """Split each markdown document into passages `<doc>#<n>` and turn quote evidence into passage IDs."""
    chunks = {}
    for d in corpus["documents"]:
        texts = [c.page_content for c in split_pages([Document((root / d["file"]).read_text(encoding="utf-8"))])]
        # passages are matched back by (source, text), so a repeated chunk would be ambiguous
        if len(set(texts)) != len(texts):
            raise ValueError(f"{d['id']} has duplicate chunks")
        d["passages"] = [{"id": f"{d['id']}#{n}", "text": t} for n, t in enumerate(texts, 1)]
        chunks[d["id"]] = d["passages"]
    for case in cases:
        case["evidence_quotes"] = case["expected_evidence"]
        ids = []
        for e in case["evidence_quotes"]:
            hits = [p["id"] for p in chunks[e["source"]] if e["quote"] in p["text"]]
            # a quote cut across a chunk boundary, or repeated, would make recall and NDCG ambiguous
            if len(hits) != 1:
                raise ValueError(f"{case['id']}: quote found in {len(hits)} chunks: {e['quote']!r}")
            ids.append(hits[0])
        case["expected_evidence"] = list(dict.fromkeys(ids))
    return corpus, cases


def embedding_model(name=None):
    """The app's cached default model, or a separately cached comparison model."""
    if name in (None, rag.EMBEDDING_MODEL):
        return rag.embeddings()
    if name not in EMBEDDING_MODELS:
        raise ValueError(f"Unknown embedding model: {name}")
    return _comparison_model(name)


@lru_cache(maxsize=1)
def _comparison_model(name):
    from langchain_huggingface import HuggingFaceEmbeddings
    from sentence_transformers.util import get_device_name

    spec = EMBEDDING_MODELS[name]
    model_kwargs = dict(spec.get("model", {}))
    if get_device_name() == "cpu":
        model_kwargs["model_kwargs"] = {"dtype": "float32"}
    return CachedEmbeddings(HuggingFaceEmbeddings(
        model_name=name, model_kwargs=model_kwargs,
        encode_kwargs={"normalize_embeddings": True, "batch_size": 4},
        query_encode_kwargs={"normalize_embeddings": True, **spec.get("query", {})}))


def passage_index(corpus):
    """pid -> (document id, text)."""
    return {p["id"]: (d["id"], p["text"]) for d in corpus["documents"] for p in d["passages"]}


def prices():
    """USD per million tokens from the environment, or None when not configured.

    Groundwork does not ship prices: they change, so a stale constant would report a wrong cost."""
    try:
        return float(os.environ["GROQ_INPUT_PRICE_PER_M"]), float(os.environ["GROQ_OUTPUT_PRICE_PER_M"])
    except (KeyError, ValueError):
        return None


def config(generate, embedding=None, version=DATASET_VERSION, rerank=False):
    return dict(dataset_version=version, embedding_model=embedding or rag.EMBEDDING_MODEL,
                generation_model=GENERATION_MODEL if generate else None,
                reranker="Groundwork weighted reciprocal rank fusion", top_k=K,
                cross_encoder=CROSS_ENCODER if rerank else None,
                chunking="pre-split passages (one passage per chunk)" if version == "v1" else
                f"markdown documents split by the app splitter (chunk_size={CHUNK_SIZE}, overlap={CHUNK_OVERLAP})",
                modes=[m for m in MODES if rerank or m != "rerank"])


def benchmark(generate=False, split=None, cancelled=lambda: False, progress=lambda **_: None,
              embedding=None, version=DATASET_VERSION, rerank=False):
    """Run every case (or one split). Returns a report; `status` is done or cancelled.

    rerank=True adds a third mode, the cross-encoder over the same hybrid candidates, so the
    comparison is paired: same index, same questions."""
    modes = [m for m in MODES if rerank or m != "rerank"]
    corpus, cases = load(version)
    if split:
        cases = [c for c in cases if c["split"] == split]
    index = passage_index(corpus)
    started = perf_counter()
    progress(stage="Loading the embedding model", done=0, total=len(cases))
    model = embedding_model(embedding)
    rerank_load = 0.0
    if rerank:
        start = perf_counter()
        cross_encoder()  # loaded before retrieval timing, and timed separately so load_s stays the embedding model's
        rerank_load = perf_counter() - start
    loaded = perf_counter()
    if generate:
        rag.initialize_components()
    store = Chroma(collection_name="eval-" + uuid4().hex, embedding_function=model)
    rows, status, usage_in, usage_out = [], "done", 0, 0
    try:
        progress(stage="Indexing the benchmark corpus", done=0, total=len(cases))
        store.add_texts([text for _, text in index.values()],
                        metadatas=[{"source": doc, "pid": pid} for pid, (doc, _) in index.items()])
        indexed = perf_counter()
        lookup = {(doc, text): pid for pid, (doc, text) in index.items()}
        for n, case in enumerate(cases):
            if cancelled():
                status = "cancelled"
                break
            progress(stage="Retrieving" + (" and generating answers" if generate else ""), done=n, total=len(cases))
            expected = {src: [p for p in case["expected_evidence"] if index[p][0] == src] for src in case["sources"]}
            row = {k: case[k] for k in ("id", "category", "scenario", "difficulty", "language", "split", "question",
                                        "sources", "expected_evidence", "expected_classification", "answerable", "expected_answer")}
            for mode in modes:
                start = perf_counter()
                passages = retrieve(store, model, case["question"], case["sources"], hybrid=mode != "dense",
                                    reranker="cross-encoder" if mode == "rerank" else None)
                row[mode + "_ms"] = round(1000 * (perf_counter() - start), 1)
                ranked = {src: [lookup[(src, p["text"])] for p in passages if p["source"] == src] for src in case["sources"]}
                row[mode + "_ranked"] = ranked
                row[mode] = metrics.retrieval_scores(ranked, expected, K)
            if generate:
                if rerank:  # answers always use the default fusion pipeline, so runs stay comparable
                    passages = retrieve(store, model, case["question"], case["sources"])
                prompt_ids = {lookup[(p["source"], p["text"])]: p["id"] for p in passages}
                start = perf_counter()
                with get_usage_metadata_callback() as usage:
                    result = list(rag.compare_passages(case["question"], passages))[-1][1]
                row["generation_ms"] = round(1000 * (perf_counter() - start))
                totals = usage.usage_metadata.values()
                row["tokens"] = sum(m.get("total_tokens", 0) for m in totals) or None
                usage_in += sum(m.get("input_tokens", 0) for m in totals)
                usage_out += sum(m.get("output_tokens", 0) for m in totals)
                row["answer"] = metrics.answer_scores(result, case, prompt_ids)
                row["summary"] = result["summary"]
            rows.append(row)
        progress(stage="Scoring", done=len(rows), total=len(cases))
    finally:
        store.delete_collection()
    rate = prices()
    cost = round((usage_in * rate[0] + usage_out * rate[1]) / 1e6, 6) if generate and rate else None
    return dict(
        status=status, generated=generate, split=split or "all", time=datetime.now(timezone.utc).isoformat(),
        duration_s=round(perf_counter() - started, 2), config=config(generate, embedding, version, rerank), rows=rows,
        resources=dict(load_s=round(loaded - started - rerank_load, 2), rerank_load_s=round(rerank_load, 2) if rerank else None, index_s=round(indexed - loaded, 2), passages=len(index)),
        passages={pid: text for pid, (_, text) in index.items()},
        summary={mode: metrics.summarize(rows, mode) for mode in modes},
        by_category={mode: metrics.group_by(rows, "category", mode) for mode in modes},
        by_scenario={mode: metrics.group_by(rows, "scenario", mode) for mode in modes},
        by_language={mode: metrics.group_by(rows, "language", mode) for mode in modes},
        by_split={mode: metrics.group_by(rows, "split", mode) for mode in modes},
        answers=metrics.summarize_answers(rows),
        usage=dict(input_tokens=usage_in or None, output_tokens=usage_out or None,
                   cost_usd=cost, cost_note=None if not generate or rate else
                   "Set GROQ_INPUT_PRICE_PER_M and GROQ_OUTPUT_PRICE_PER_M to estimate cost."))


def preview():
    """The dataset without results, shown before the first run."""
    corpus, cases = load()
    return dict(status="preview", rows=cases, passages={pid: text for pid, (_, text) in passage_index(corpus).items()},
                config=config(False))
