"""Test answer accuracy against known questions (user story #9).

usage:
    python manage.py eval_rag                   # full run: retrieval + Gemini answers
    python manage.py eval_rag --retrieval-only  # no LLM calls: fast, uses no API quota
    python manage.py eval_rag --effort thorough # quick | standard | thorough (see RAG_EFFORT)
"""
import time

from django.conf import settings
from django.core.management.base import BaseCommand

from rag.evaluation import check, load_cases
from rag.service import RAGService


class Command(BaseCommand):
    help = "Run the known-question test set and report pass/fail for each question."

    def add_arguments(self, parser):
        parser.add_argument("--retrieval-only", action="store_true", help="skip the LLM; check retrieval only")
        parser.add_argument("--file", help="question set to use (default: rag/eval_questions.json)")
        parser.add_argument("--effort", default="standard", choices=sorted(settings.RAG_EFFORT),
                            help="how many chunks to retrieve (default: standard)")

    def handle(self, *args, **options):
        cases = load_cases(options["file"]) if options["file"] else load_cases()
        service = RAGService(llm=_NoLLM()) if options["retrieval_only"] else RAGService()
        effort = options["effort"]
        if options["retrieval_only"]:
            # Off-topic questions that clear the junk filter are refused by Gemini, so only a full run can judge them.
            skipped = sum(1 for c in cases if c.get("refuse"))
            cases = [c for c in cases if not c.get("refuse")]
            self.stdout.write(f"(skipping {skipped} off-topic questions: refusing them is Gemini's call)\n")
        passed, total_seconds = 0, 0.0
        for i, case in enumerate(cases, start=1):
            question = case["question"]
            start = time.monotonic()
            ranked = service.retrieve(question, effort)
            hits = [(c, s) for c, s in ranked if s >= service.min_score]
            result = None if options["retrieval_only"] else service.answer(question, effort=effort)
            seconds = time.monotonic() - start
            total_seconds += seconds
            failures = check(case, hits, result)
            passed += not failures
            best = f"{ranked[0][1]:.2f}" if ranked else "-"
            status = self.style.SUCCESS("PASS") if not failures else self.style.ERROR("FAIL")
            self.stdout.write(f"{status} {i:2}. {question}  (best score {best}, {seconds:.1f}s)")
            for reason in failures:
                self.stdout.write(f"         - {reason}")
        mode = "retrieval only" if options["retrieval_only"] else "full"
        self.stdout.write(f"\n{passed}/{len(cases)} passed ({passed / len(cases):.0%}, {mode}, effort {effort}, "
                          f"avg {total_seconds / len(cases):.2f}s per question)")


class _NoLLM:
    def generate(self, prompt):
        raise AssertionError("--retrieval-only must not call the LLM")
