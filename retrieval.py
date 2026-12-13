"""Per-source BM25 and dense retrieval with reciprocal rank fusion."""
import math
import re
from collections import Counter, OrderedDict
from threading import Lock

from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

K = 3
STOP = set("a an the of for how what when which where is are to do does in on and or can i my".split())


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
        chunk_size=1000, chunk_overlap=120,
        separators=[r"\n(?=#{1,6} )", r"\n\n+", r"\n", r"(?<=[.!?]) ", " ", ""],
        is_separator_regex=True)
    return splitter.split_documents(pages)


def tokens(text):
    return [w for w in re.findall(r"\w+(?:[-.]\w+)*", text.casefold()) if w not in STOP]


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


def retrieve(store, model, question, sources, hybrid=True):
    vector = model.embed_query(question)
    passages = []
    for source in sources:
        where = {"source": source}
        docs = store.similarity_search_by_vector(vector, k=12 if hybrid else K, filter=where)
        texts = [d.page_content for d in docs]
        if hybrid and texts:
            texts = rerank(question, texts, store.get(where=where, include=["documents"])["documents"])
        for text in texts:
            passages.append(dict(id=f"P{len(passages)+1}", source=source, text=text))
    return passages
