"""Test answer accuracy against known questions (user story #9).

usage:
    python manage.py eval_rag                   # full run: retrieval + Gemini answers
    python manage.py eval_rag --retrieval-only  # no LLM calls: fast, uses no API quota
"""
import time

from django.core.management.base import BaseCommand

from rag.evaluation import check, load_cases
from rag.service import RAGService


class Command(BaseCommand):
    help = "Run the known-question test set and report pass/fail for each question."

    def add_arguments(self, parser):
        parser.add_argument("--retrieval-only", action="store_true", help="skip the LLM; check retrieval only")
        parser.add_argument("--file", help="question set to use (default: rag/eval_questions.json)")

    def handle(self, *args, **options):
        cases = load_cases(options["file"]) if options["file"] else load_cases()
        service = RAGService(llm=_NoLLM()) if options["retrieval_only"] else RAGService()
        passed = 0
        for i, case in enumerate(cases, start=1):
            question = case["question"]
            start = time.monotonic()
            ranked = service.retriever.top_k(question, service.top_k)
            hits = [(c, s) for c, s in ranked if s >= service.min_score]
            result = None if options["retrieval_only"] else service.answer(question)
            seconds = time.monotonic() - start
            failures = check(case, hits, result)
            passed += not failures
            best = f"{ranked[0][1]:.2f}" if ranked else "-"
            status = self.style.SUCCESS("PASS") if not failures else self.style.ERROR("FAIL")
            self.stdout.write(f"{status} {i:2}. {question}  (best score {best}, {seconds:.1f}s)")
            for reason in failures:
                self.stdout.write(f"         - {reason}")
        mode = "retrieval only" if options["retrieval_only"] else "full"
        self.stdout.write(f"\n{passed}/{len(cases)} passed ({passed / len(cases):.0%}, {mode})")


class _NoLLM:
    def generate(self, prompt):
        raise AssertionError("--retrieval-only must not call the LLM")
