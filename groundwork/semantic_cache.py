"""Reuse a comparison when the same sources are asked a near-identical question.

A cached answer is returned only when all of these hold:
- the question is asked of exactly the same sources, and none of them was re-indexed since;
- the questions' embeddings have cosine similarity at or above the threshold (default 0.95);
- the guards agree: same numbers, same negations and same capitalized names, so "refund in 30 days?"
  never reuses "refund in 60 days?", and "Is X allowed?" never reuses "Is X not allowed?".
Follow-up questions are never cached, since their meaning depends on the previous turn.
"""
import copy
import math
import os
import re
import time
from collections import OrderedDict
from threading import Lock

NEGATIONS = {"no", "not", "never", "none", "nothing", "without", "cannot", "can't", "don't", "doesn't", "isn't",
             "aren't", "won't", "hindi", "wala", "walang", "huwag", "di"}


QUESTION_WORDS = {"what", "which", "who", "whom", "whose", "when", "where", "why", "how", "is", "are", "was", "were",
                  "do", "does", "did", "can", "could", "should", "would", "will", "may", "might", "must", "has", "have",
                  "had", "i", "if", "in", "on", "for", "the", "a", "an", "list", "compare", "tell", "show", "give", "ano",
                  "paano", "kailan", "saan", "sino", "bakit", "ilan", "magkano", "gaano", "pwede", "puwede"}
# symbols that change what a question asks: currency, percent and comparisons
SYMBOLS = set("%$€£¥₱<>≤≥=+±")


def _normalize(text):
    # whitespace tokens keep symbols, so "fee 5%?" and "fee $5?" stay different
    return " ".join(t.strip("?!.,;:\"'()") for t in text.casefold().replace("’", "'").split() if t.strip("?!.,;:\"'()"))


def guard_terms(text):
    """What must match exactly for two questions to share an answer."""
    words = re.findall(r"[\w'’-]+", text.replace("’", "'"))
    numbers = {w.replace(",", "") for w in re.findall(r"\d+(?:[.,]\d+)*", text)}
    negations = {w.casefold() for w in words if w.casefold() in NEGATIONS or w.casefold().endswith("n't")}
    # capitalized words are names, places, products and months; a capitalized first word counts
    # unless it is an ordinary question word
    names = {w.casefold() for i, w in enumerate(words) if w[:1].isupper() and (i or w.casefold() not in QUESTION_WORDS)}
    symbols = SYMBOLS.intersection(text)
    return numbers, negations, names, symbols


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


class SemanticCache:
    def __init__(self, threshold=0.95, ttl=3600, size=256):
        self.threshold, self.ttl, self.size = threshold, ttl, size
        self.entries = OrderedDict()  # (sources, variant, normalized question) -> entry
        self.lock = Lock()
        self.counts = dict(hits=0, misses=0, guarded=0, expired=0, invalidated=0)

    def get(self, question, vector, sources, variant=None):
        """variant: settings that change the answer (such as the reranker); only equal variants match."""
        key_sources = tuple(sorted(sources))
        now = time.monotonic()
        with self.lock:
            for key in [k for k, e in self.entries.items() if now - e["time"] > self.ttl]:
                del self.entries[key]
                self.counts["expired"] += 1
            best, best_score = None, -1.0
            for (src, var, norm), entry in self.entries.items():
                if src != key_sources or var != variant:
                    continue
                score = 1.0 if norm == _normalize(question) else cosine(vector, entry["vector"])
                if score > best_score:
                    best, best_score = entry, score
            if best is None or best_score < self.threshold:
                self.counts["misses"] += 1
                return None
            if guard_terms(question) != guard_terms(best["question"]):
                self.counts["guarded"] += 1
                self.counts["misses"] += 1
                return None
            self.counts["hits"] += 1
            self.entries.move_to_end((key_sources, variant, _normalize(best["question"])))
            return copy.deepcopy(best["result"]), dict(question=best["question"], similarity=round(best_score, 4))

    def put(self, question, vector, sources, result, variant=None):
        with self.lock:
            key = (tuple(sorted(sources)), variant, _normalize(question))
            self.entries[key] = dict(question=question, vector=list(vector), result=copy.deepcopy(result),
                                     time=time.monotonic())
            self.entries.move_to_end(key)
            while len(self.entries) > self.size:
                self.entries.popitem(last=False)

    def invalidate(self, sources=None):
        """Drop entries that use any of these sources, or everything when sources is None."""
        with self.lock:
            doomed = [k for k in self.entries if sources is None or set(k[0]) & set(sources)]
            for key in doomed:
                del self.entries[key]
            self.counts["invalidated"] += len(doomed)

    def stats(self):
        with self.lock:
            asked = self.counts["hits"] + self.counts["misses"]
            return dict(self.counts, entries=len(self.entries), size_limit=self.size, ttl_s=self.ttl,
                        threshold=self.threshold, hit_rate=self.counts["hits"] / asked if asked else None,
                        enabled=enabled())


def enabled():
    return os.environ.get("GROUNDWORK_SEMANTIC_CACHE", "on").lower() not in ("0", "off", "false", "no")


cache = SemanticCache(threshold=float(os.environ.get("GROUNDWORK_CACHE_THRESHOLD", "0.95")),
                      ttl=int(os.environ.get("GROUNDWORK_CACHE_TTL", "3600")))
