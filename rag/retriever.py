import numpy as np

from .models import Chunk


class Retriever:
    """Ranks every stored chunk against a question by cosine similarity."""

    def __init__(self, embedder):
        self.embedder = embedder

    def top_k(self, question: str, k: int) -> list[tuple[Chunk, float]]:
        chunks = list(Chunk.objects.select_related("document"))
        if not chunks:
            return []
        matrix = np.array([c.embedding for c in chunks], dtype=np.float32)
        query = np.array(self.embedder.embed_query(question), dtype=np.float32)
        scores = matrix @ query
        hits, seen = [], set()
        for i in np.argsort(-scores, kind="stable"):
            # Sites repeat sections across pages (e.g. Red Cross "Take Care of Yourself"); keep the best copy only.
            body = chunks[i].text.partition(":")[2].strip()
            if body in seen:
                continue
            seen.add(body)
            hits.append((chunks[i], float(scores[i])))
            if len(hits) == k:
                break
        return hits
