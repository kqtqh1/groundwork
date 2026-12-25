"""Per-source BM25 and dense retrieval with reciprocal rank fusion."""
import math
import os
import re
from collections import Counter, OrderedDict
from functools import lru_cache
from threading import Lock

from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

K = 3
CHUNK_SIZE, CHUNK_OVERLAP = 1000, 120
# Optional second-stage reranker. Off unless GROUNDWORK_RERANKER=cross-encoder; the model is English-only.
CROSS_ENCODER = "cross-encoder/ms-marco-MiniLM-L-6-v2"
STOP_EN = set("a an the of for how what when which where is are to do does in on and or can i my".split())
# Filipino function words and particles. Mixed English and Filipino text uses both lists.
STOP_FIL = set("ang ng mga sa na ay at para kung si ni sina nina ba ho ko mo ka niya nila namin natin ito iyan iyon "
               "yung yun lang din rin naman nga o kay kina mayroon".split())  # not "may", "pa", "po": also May, PA, PO
STOP = STOP_EN | STOP_FIL
# Filipino verb prefixes written with a hyphen before a borrowed word: mag-refund, nag-order, i-check.
PREFIXES = {"mag", "nag", "pag", "pinag", "ipag", "maka", "naka", "makapag", "nakapag", "ma", "na", "i", "ika", "pa", "ka"}


class CachedEmbeddings(Embeddings):
    def __init__(self, model):
        self.model = model
        self.cache = OrderedDict()
        self.lock = Lock()

    def embed_documents(self, texts):
        with self.lock:
            missing = list(dict.fromkeys(t for t in texts if t not in self.cache))
            if missing:
                self.cache.update(zip(missing, self.model.embed_documents(missing), strict=True))
            result = [self.cache[t] for t in texts]
            for t in texts:
                self.cache.move_to_end(t)
            while len(self.cache) > 2048:
                self.cache.popitem(last=False)
            return result

    def embed_query(self, text):
        return self.model.embed_query(text)


def split_pages(pages):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP,
        separators=[r"\n(?=#{1,6} )", r"\n\n+", r"\n", r"(?<=[.!?]) ", " ", ""],
        is_separator_regex=True)
    return splitter.split_documents(pages)


def tokens(text):
    out = []
    for word in re.findall(r"\w+(?:[-.]\w+)*", text.casefold()):
        if word in STOP:
            continue
        out.append(word)
        prefix, dash, stem = word.partition("-")
        if dash and prefix in PREFIXES and stem and stem not in STOP:
            out.append(stem)  # mag-refund also matches refund
    return out


def bm25(query, texts):
    docs = [Counter(tokens(t)) for t in texts]
    counts = Counter(word for doc in docs for word in doc)
    mean = sum(d.total() for d in docs) / len(docs) or 1
    weights = {w: math.log((len(docs) + 1) / (counts[w] + .5)) for w in set(query)}
    scores = {}
    for text, doc in zip(texts, docs):
        norm = 1.2 * (.25 + .75 * doc.total() / mean)
        score = sum(weight * doc[w] * 2.2 / (doc[w] + norm) for w, weight in weights.items())
        if score:
            scores[text] = score
    return sorted(scores, key=scores.get, reverse=True)


def rerank(query, dense, texts):
    terms = tokens(query)
    dense = list(dict.fromkeys(dense))
    lexical = bm25(terms, texts)
    scores = Counter()
    for ranked, weight in ((dense, 1), (lexical, .35)):
        for rank, text in enumerate(ranked[:12], 1):
            scores[text] += weight / (3 + rank)
    # Reward adjacent query terms and penalize near-duplicate passages.
    pairs = set(zip(terms, terms[1:]))
    words = {t: tokens(t) for t in scores}
    for text, seq in words.items():
        scores[text] += .04 * len(pairs.intersection(zip(seq, seq[1:]))) / max(1, len(pairs))
    # Common words alone should not displace the strongest semantic hit.
    # Exact codes and numbers, however, can distinguish very similar policies.
    identifiers = {term for term in terms if any(ch.isdigit() for ch in term)}
    if dense:
        scores[dense[0]] += .09
    for text in scores:
        if identifiers and identifiers.issubset(words[text]):
            scores[text] += .30
    return select(scores, words)


def select(scores, words):
    """Top K by score, penalizing near-duplicates of passages already chosen. Scores must be positive."""
    selected = []
    while scores and len(selected) < K:
        best = max(scores, key=scores.get)
        selected.append(best)
        del scores[best]
        for other in scores:
            a, b = set(words[best]), set(words[other])
            if len(a & b) > .8 * len(a | b):
                scores[other] *= .2
    return selected


@lru_cache(maxsize=1)
def cross_encoder():
    from sentence_transformers import CrossEncoder

    return CrossEncoder(CROSS_ENCODER)


def cross_rerank(query, dense, texts):
    """Score the hybrid candidate pool (top 12 dense plus top 12 BM25) with a cross-encoder."""
    lexical = bm25(tokens(query), texts)[:12] if texts else []
    pool = list(dict.fromkeys(list(dict.fromkeys(dense))[:12] + lexical))
    if not pool:
        return []
    logits = cross_encoder().predict([(query, t) for t in pool])
    # sigmoid keeps scores positive, so the duplicate penalty in select() always lowers them
    scores = {t: 1 / (1 + math.exp(-float(s))) for t, s in zip(pool, logits)}
    return select(scores, {t: tokens(t) for t in pool})


def reranker_setting():
    return "cross-encoder" if os.environ.get("GROUNDWORK_RERANKER") == "cross-encoder" else None


def retrieve(store, model, question, sources, hybrid=True, reranker=None, vector=None):
    """reranker: None for Groundwork's fusion reranker, or "cross-encoder" (hybrid only).
    vector: the question's embedding, when the caller already has it."""
    vector = model.embed_query(question) if vector is None else vector
    passages = []
    for source in sources:
        where = {"source": source}
        docs = store.similarity_search_by_vector(vector, k=12 if hybrid else K, filter=where)
        texts = [d.page_content for d in docs]
        if hybrid and texts:
            everything = store.get(where=where, include=["documents"])["documents"]
            texts = (cross_rerank if reranker == "cross-encoder" else rerank)(question, texts, everything)
        for text in texts:
            passages.append(dict(id=f"P{len(passages)+1}", source=source, text=text))
    return passages
