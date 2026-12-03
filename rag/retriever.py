import math
import re
from collections import Counter

import numpy as np

from .models import Chunk

WORD = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset(
    "a an and are as at be by can could do does for from had has have how i if in into is it its me my "
    "of on or our should so than that the their them there they this to was we were what when where which "
    "who why will with would you your".split())


def keywords(text: str) -> list[str]:
    """Lowercase words without common words; a trailing plural "s" is dropped so "fees" matches "fee"."""
    words = (w for w in WORD.findall(text.lower()) if w not in STOPWORDS)
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]


def bm25(query: list[str], docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[float]:
    """Okapi BM25: rewards passages containing the question's words, rare words counting the most."""
    terms = set(query)
    df = Counter(t for doc in docs for t in set(doc) & terms)
    avg_len = sum(len(d) for d in docs) / len(docs) or 1
    idf = {t: math.log(1 + (len(docs) - df[t] + 0.5) / (df[t] + 0.5)) for t in terms}
    scores = []
    for doc in docs:
        tf = Counter(doc)
        norm = k1 * (1 - b + b * len(doc) / avg_len)
        scores.append(sum(idf[t] * tf[t] * (k1 + 1) / (tf[t] + norm) for t in terms if tf[t]))
    return scores


class Retriever:
    """Finds the chunks that best match a question: k by meaning, plus up to keyword_k extra by keywords.

    Meaning (embedding cosine) handles paraphrases; keywords catch exact facts meaning search ranks low,
    e.g. "does FEMA charge a fee" -> "FEMA doesn't charge application fees". Every hit carries its
    meaning score, so the refusal threshold applies to keyword hits too.
    """

    def __init__(self, embedder):
        self.embedder = embedder

    def top_k(self, question: str, k: int, keyword_k: int = 0) -> list[tuple[Chunk, float]]:
        chunks = list(Chunk.objects.select_related("document"))
        if not chunks:
            return []
        matrix = np.array([c.embedding for c in chunks], dtype=np.float32)
        query = np.array(self.embedder.embed_query(question), dtype=np.float32)
        scores = matrix @ query

        hits, seen = [], set()

        def take(order, limit):
            added = 0
            for i in order:
                if added == limit:
                    return
                # Sites repeat sections across pages (e.g. Red Cross "Take Care of Yourself"); keep one copy.
                body = chunks[i].text.partition(":")[2].strip()
                if body in seen:
                    continue
                seen.add(body)
                hits.append((chunks[i], float(scores[i])))
                added += 1

        take(np.argsort(-scores, kind="stable"), k)
        if keyword_k:
            keyword_scores = bm25(keywords(question), [keywords(c.text) for c in chunks])
            ranked = sorted((i for i, s in enumerate(keyword_scores) if s > 0), key=lambda i: -keyword_scores[i])
            take(ranked, keyword_k)
        return hits
