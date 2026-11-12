from functools import cache

from django.conf import settings

MODEL_NAME = "BAAI/bge-small-en-v1.5"
# bge expects this prefix on questions only; chunks are embedded as-is.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@cache
def _model():
    from fastembed import TextEmbedding

    return TextEmbedding(MODEL_NAME, cache_dir=str(settings.FASTEMBED_CACHE_DIR))


class Embedder:
    """Local bge-small embeddings. Vectors are unit length, so cosine similarity is a dot product."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in _model().embed(texts)]

    def embed_query(self, question: str) -> list[float]:
        return next(iter(_model().embed([QUERY_PREFIX + question]))).tolist()
