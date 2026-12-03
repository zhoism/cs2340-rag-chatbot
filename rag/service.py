import logging
import re
from .emergency import resources_for

from django.conf import settings

from .embedder import Embedder
from .llm import GeminiLLM
from .prompts import NO_INFO, build_prompt
from .retriever import Retriever

logger = logging.getLogger(__name__)

UNAVAILABLE = "The assistant is temporarily unavailable. Please try again in a moment."
CITATION = re.compile(r"\[(\d+)\]")


class RAGService:
    """The "ask a question" use case: retrieve, refuse if nothing relevant, else generate a grounded answer."""

    def __init__(self, retriever=None, llm=None, prompt_builder=build_prompt, min_score: float | None = None):
        self.retriever = retriever or Retriever(Embedder())
        self.llm = llm or GeminiLLM()
        self.prompt_builder = prompt_builder
        self.min_score = settings.RAG_MIN_SCORE if min_score is None else min_score

    def retrieve(self, question: str, effort: str = "standard") -> list:
        """Chunks for a question; effort ("quick", "standard", "thorough") sets how many are pulled."""
        if effort not in settings.RAG_EFFORT:
            raise ValueError(f"unknown effort {effort!r}; use one of {sorted(settings.RAG_EFFORT)}")
        by_meaning, by_keyword = settings.RAG_EFFORT[effort]
        return self.retriever.top_k(question, by_meaning, by_keyword)

#new answer function for user story 14
    def answer(self, question: str, effort: str = "standard") -> dict:
        result = self._answer(question, effort)
        resources = resources_for(question)
        if resources:
            result["resources"] = resources
        return result

    def _answer(self, question: str, effort: str) -> dict:
        ranked = self.retrieve(question, effort)
        trace = {"question": question, "retrieved": [(c.pk, round(s, 3)) for c, s in ranked]}
        hits = [(c, s) for c, s in ranked if s >= self.min_score]
        if not hits:
            best = round(ranked[0][1], 3) if ranked else None
            return self._refuse(NO_INFO, trace, f"no chunk scored >= {self.min_score} (best {best})")

        try:
            text = self.llm.generate(self.prompt_builder(question, [c for c, _ in hits]))
        except Exception:
            logger.exception("LLM call failed")
            return self._refuse(UNAVAILABLE, trace, "LLM call failed")
        if not text or text.startswith(NO_INFO.split(".")[0]):
            return self._refuse(NO_INFO, trace, "model said the context does not cover it")

        used = self._cited(text, hits)
        trace["cited"] = [c.pk for c, _ in used]
        logger.debug("rag answered: %s", trace)
        return {"answer": CITATION.sub("", text).replace(" .", ".").replace(" ,", ",").strip(), "refused": False,
                "sources": self._sources(used)}

    @staticmethod
    def _refuse(message: str, trace: dict, reason: str) -> dict:
        logger.debug("rag refused (%s): %s", reason, trace)
        return {"answer": message, "refused": True, "sources": []}

    @staticmethod
    def _cited(text: str, hits) -> list:
        """The hits the answer cites by [n]; every hit if it cites none we sent (e.g. a prompt without citations)."""
        numbers = {int(n) for n in CITATION.findall(text)}
        used = [hit for i, hit in enumerate(hits, start=1) if i in numbers]
        return used or hits

    @staticmethod
    def _sources(hits) -> list[dict]:
        """Built from chunks we sent to the model (never from the model's text), one per page section."""
        sources, seen = [], set()
        for c, s in hits:
            key = (c.document_id, c.heading)
            if key not in seen:
                seen.add(key)
                sources.append({"title": c.document.title, "url": c.document.url, "heading": c.heading,
                                "score": round(s, 3)})
        return sources
