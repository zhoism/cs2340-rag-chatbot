import json
import os
import tempfile
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase

from .evaluation import check, has_keyword, load_cases
from .models import Chunk, Document
from .retriever import Retriever
from .service import NO_INFO, UNAVAILABLE, RAGService
from .tests import FakeEmbedder, FakeLLM, RAGTestCase

KIT = "https://www.ready.gov/kit"


def hit(url):
    return (Chunk(document=Document(url=url)), 0.8)


def answer(text, urls=(KIT,), refused=False):
    return {"answer": text, "refused": refused, "sources": [{"url": u} for u in urls]}


CASE = {"question": "How much water?", "sources": [KIT], "keywords": ["gallon", "per person|each person"]}


class CheckTests(SimpleTestCase):
    def test_passes_when_right_page_retrieved_cited_and_keywords_present(self):
        self.assertEqual(check(CASE, [hit(KIT)], answer("One gallon per person per day.")), [])

    def test_retrieval_miss_is_reported(self):
        failures = check(CASE, [hit("https://www.weather.gov/safety/flood")])
        self.assertEqual(len(failures), 1)
        self.assertIn("retrieval missed", failures[0])

    def test_missing_keyword_and_wrong_citation_are_reported(self):
        failures = check(CASE, [hit(KIT)], answer("Store water.", urls=["https://other"]))
        self.assertIn("did not cite an expected source", failures)
        self.assertIn("answer missing ['gallon', 'per person|each person']", failures)

    def test_unexpected_refusal_and_llm_outage_are_distinguished(self):
        self.assertEqual(check(CASE, [hit(KIT)], answer(NO_INFO, urls=[], refused=True)), ["refused"])
        self.assertEqual(check(CASE, [hit(KIT)], answer(UNAVAILABLE, urls=[], refused=True)), ["LLM unavailable"])

    def test_refusal_cases(self):
        off_topic = {"question": "Who won the World Cup?", "refuse": True}
        self.assertEqual(check(off_topic, []), [])
        self.assertIn("should refuse", check(off_topic, [hit(KIT)])[0])
        self.assertEqual(check(off_topic, [], answer(NO_INFO, urls=[], refused=True)), [])
        self.assertEqual(check(off_topic, [hit(KIT)], answer("Argentina.")), ["answered instead of refusing"])
        # an outage is not a correct refusal
        self.assertEqual(check(off_topic, [], answer(UNAVAILABLE, urls=[], refused=True)),
                         ["answered instead of refusing"])

    def test_keyword_alternatives_are_case_insensitive(self):
        self.assertTrue(has_keyword("Twelve Inches of water", "12 inches|twelve inches"))
        self.assertFalse(has_keyword("a foot of water", "12 inches|twelve inches"))
        self.assertTrue(has_keyword("Don’t go into the basement", "don't|do not"))


class QuestionFileTests(SimpleTestCase):
    def test_every_case_is_well_formed(self):
        cases = load_cases()
        self.assertGreaterEqual(len(cases), 15)
        self.assertGreaterEqual(sum(1 for c in cases if c.get("refuse")), 3)
        for case in cases:
            with self.subTest(question=case.get("question")):
                self.assertTrue(case["question"].strip())
                if not case.get("refuse"):
                    self.assertTrue(case["sources"] and case["keywords"])


class CommandTests(RAGTestCase):
    def run_command(self, *args, llm=None):
        def fake_service(llm_arg=None, **kwargs):
            return RAGService(retriever=Retriever(FakeEmbedder([1.0, 0.0])), llm=llm_arg or llm, top_k=5,
                              min_score=0.5)
        out = StringIO()
        with mock.patch("rag.management.commands.eval_rag.RAGService",
                        side_effect=lambda llm=None: fake_service(llm)):
            call_command("eval_rag", *args, stdout=out)
        return out.getvalue()

    def write_cases(self, cases):
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(cases, f)
        f.close()
        self.addCleanup(os.remove, f.name)
        return f.name

    def test_full_run_reports_pass_fail_and_total(self):
        path = self.write_cases([
            {"question": "Water?", "sources": [KIT], "keywords": ["gallon"]},
            {"question": "Pets?", "sources": [KIT], "keywords": ["litter box"]},
        ])
        output = self.run_command("--file", path, llm=FakeLLM(reply="One gallon per person [1]."))
        self.assertIn("PASS  1. Water?", output)
        self.assertIn("FAIL  2. Pets?", output)
        self.assertIn("answer missing ['litter box']", output)
        self.assertIn("1/2 passed (50%, full)", output)

    def test_retrieval_only_never_calls_the_llm(self):
        path = self.write_cases([{"question": "Water?", "sources": [KIT], "keywords": ["gallon"]}])
        output = self.run_command("--retrieval-only", "--file", path)
        self.assertIn("1/1 passed (100%, retrieval only)", output)
