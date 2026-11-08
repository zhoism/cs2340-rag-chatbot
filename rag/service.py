import logging

from django.conf import settings

from .embedder import Embedder
from .llm import GeminiLLM
from .retriever import Retriever
from .prompts import build_prompt

logger = logging.getLogger(__name__)

NO_INFO = "I don't have verified information on that. Try rephrasing, or check Ready.gov or FEMA.gov directly."
UNAVAILABLE = "The assistant is temporarily unavailable. Please try again in a moment."

'''
def build_prompt(question: str, chunks: list) -> str:
    """Default grounding prompt. #8 (dynamic prompts by intent) replaces this hook."""
    context = "\n\n".join(f"[{i}] {chunk.text}" for i, chunk in enumerate(chunks, start=1))
    return (
        "You are a disaster-preparedness assistant. Answer the question using ONLY the numbered "
        "context below, which comes from verified sources. Be calm, clear and brief.\n"
        f"If the context does not answer the question, reply exactly: {NO_INFO}\n\n"
        f"Context:\n{context}\n\nQuestion: {question}\nAnswer:"
    )
'''

class RAGService:
    """The "ask a question" use case: retrieve, refuse if nothing relevant, else generate a grounded answer."""

    def __init__(self, retriever=None, llm=None, prompt_builder=build_prompt,
                 top_k: int | None = None, min_score: float | None = None):
        self.retriever = retriever or Retriever(Embedder())
        self.llm = llm or GeminiLLM()
        self.prompt_builder = prompt_builder
        self.top_k = top_k or settings.RAG_TOP_K
        self.min_score = settings.RAG_MIN_SCORE if min_score is None else min_score

    def answer(self, question: str) -> dict:
        hits = [(c, s) for c, s in self.retriever.top_k(question, self.top_k) if s >= self.min_score]
        if not hits:
            return {"answer": NO_INFO, "refused": True, "sources": []}

        chunks = [c for c, _ in hits]
        try:
            text = self.llm.generate(self.prompt_builder(question, chunks))
        except Exception:
            logger.exception("LLM call failed")
            return {"answer": UNAVAILABLE, "refused": True, "sources": []}
        if not text or text.startswith(NO_INFO.split(".")[0]):
            return {"answer": NO_INFO, "refused": True, "sources": []}

        return {"answer": text, "refused": False, "sources": self._sources(hits)}

    @staticmethod
    def _sources(hits) -> list[dict]:
        """Built from the chunks actually sent to the model, never from the model's text."""
        return [
            {"title": c.document.title, "url": c.document.url, "heading": c.heading, "score": round(s, 3)}
            for c, s in hits
        ]
