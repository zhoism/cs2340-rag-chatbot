from django.test import TestCase

from .models import Chunk, Document
from .retriever import Retriever
from .service import NO_INFO, UNAVAILABLE, RAGService


class FakeEmbedder:
    def __init__(self, query_vector):
        self.query_vector = query_vector

    def embed_query(self, question):
        return self.query_vector


class FakeLLM:
    def __init__(self, reply="Store one gallon of water per person per day.", error=None):
        self.reply, self.error, self.prompts = reply, error, []

    def generate(self, prompt):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.reply


class RAGTestCase(TestCase):
    def setUp(self):
        doc = Document.objects.create(title="Build A Kit", source="Ready.gov", url="https://www.ready.gov/kit", text="...")
        self.water = Chunk.objects.create(document=doc, order=0, heading="Water",
                                          text="Build A Kit > Water: one gallon per person per day", embedding=[1.0, 0.0])
        self.pets = Chunk.objects.create(document=doc, order=1, heading="Pets",
                                         text="Build A Kit > Pets: pet food and extra water", embedding=[0.6, 0.8])

    def service(self, query_vector, llm=None, min_score=0.5):
        return RAGService(retriever=Retriever(FakeEmbedder(query_vector)), llm=llm or FakeLLM(),
                          min_score=min_score)


class RetrieverTests(RAGTestCase):
    def test_ranks_by_similarity_and_limits_to_k(self):
        hits = Retriever(FakeEmbedder([1.0, 0.0])).top_k("water?", k=1)
        self.assertEqual([c for c, _ in hits], [self.water])
        self.assertAlmostEqual(hits[0][1], 1.0)

    def test_same_passage_on_several_pages_is_returned_once(self):
        other = Document.objects.create(title="Floods", source="Red Cross", url="https://example.org/floods", text="...")
        Chunk.objects.create(document=other, order=0, heading="Water",
                             text="Floods > Water: one gallon per person per day", embedding=[1.0, 0.0])
        hits = Retriever(FakeEmbedder([1.0, 0.0])).top_k("water?", k=2)
        self.assertEqual([c for c, _ in hits], [self.water, self.pets])

    def test_keyword_hits_are_added_after_meaning_hits(self):
        # by meaning, "water" wins; the keyword "pet" adds the pets chunk as an extra source
        hits = Retriever(FakeEmbedder([1.0, 0.0])).top_k("pet food?", k=1, keyword_k=1)
        self.assertEqual([c for c, _ in hits], [self.water, self.pets])
        self.assertAlmostEqual(hits[1][1], 0.6)  # extra hits still carry their meaning score

    def test_keyword_hits_skip_chunks_already_found_by_meaning(self):
        hits = Retriever(FakeEmbedder([1.0, 0.0])).top_k("water per person", k=2, keyword_k=2)
        self.assertEqual([c for c, _ in hits], [self.water, self.pets])

    def test_keyword_search_ignores_common_words_and_plurals(self):
        from .retriever import keywords
        self.assertEqual(keywords("How do the application fees work?"), ["application", "fee", "work"])

    def test_empty_index_returns_nothing(self):
        Chunk.objects.all().delete()
        self.assertEqual(Retriever(FakeEmbedder([1.0, 0.0])).top_k("water?", k=5), [])


class ServiceTests(RAGTestCase):
    def test_effort_sets_how_many_chunks_are_retrieved(self):
        calls = []

        class RecordingRetriever:
            def top_k(self, question, k, keyword_k=0):
                calls.append((k, keyword_k))
                return []

        service = RAGService(retriever=RecordingRetriever(), llm=FakeLLM())
        with self.settings(RAG_EFFORT={"quick": (3, 2), "standard": (5, 3), "thorough": (10, 5)}):
            service.answer("Water?")
            service.answer("Water?", effort="thorough")
        self.assertEqual(calls, [(5, 3), (10, 5)])

    def test_unknown_effort_is_rejected(self):
        with self.assertRaises(ValueError):
            self.service([1.0, 0.0]).answer("Water?", effort="max")

    def test_answers_with_sources_from_chunks_used(self):
        llm = FakeLLM()
        result = self.service([1.0, 0.0], llm, min_score=0.7).answer("How much water?")
        self.assertFalse(result["refused"])
        self.assertEqual(result["answer"], "Store one gallon of water per person per day.")
        # pets scores 0.6 < 0.7, so only the water chunk is sent and cited
        self.assertEqual([s["heading"] for s in result["sources"]], ["Water"])
        self.assertIn("one gallon per person", llm.prompts[0])
        self.assertNotIn("pet food", llm.prompts[0])

    def test_refuses_without_calling_llm_when_nothing_is_relevant(self):
        llm = FakeLLM()
        result = self.service([0.0, -1.0], llm).answer("Who won the Super Bowl?")
        self.assertEqual(result, {"answer": NO_INFO, "refused": True, "sources": []})
        self.assertEqual(llm.prompts, [])

    def test_refuses_when_model_says_context_does_not_cover_it(self):
        result = self.service([1.0, 0.0], FakeLLM(reply=NO_INFO)).answer("What about earthquakes?")
        self.assertTrue(result["refused"])
        self.assertEqual(result["sources"], [])

    def test_model_failure_is_reported_not_raised(self):
        result = self.service([1.0, 0.0], FakeLLM(error=RuntimeError("503"))).answer("How much water?")
        self.assertEqual(result["answer"], UNAVAILABLE)
        self.assertTrue(result["refused"])


class CitationTests(RAGTestCase):
    def test_sources_are_only_the_chunks_the_answer_cites(self):
        result = self.service([1.0, 0.0], FakeLLM(reply="Pack pet food [2].")).answer("Pets?")
        self.assertEqual([s["heading"] for s in result["sources"]], ["Pets"])
        self.assertEqual(result["answer"], "Pack pet food.")

    def test_citations_to_chunks_never_sent_fall_back_to_all_sent(self):
        result = self.service([1.0, 0.0], FakeLLM(reply="Water [9].")).answer("Water?")
        self.assertEqual([s["heading"] for s in result["sources"]], ["Water", "Pets"])

    def test_one_source_per_page_section(self):
        Chunk.objects.create(document=self.water.document, order=2, heading="Water",
                             text="Build A Kit > Water: replace stored water every six months", embedding=[0.99, 0.14])
        result = self.service([1.0, 0.0]).answer("Water?")
        self.assertEqual([s["heading"] for s in result["sources"]], ["Water", "Pets"])


class TraceTests(RAGTestCase):
    def test_refusal_logs_reason_and_best_score(self):
        with self.assertLogs("rag.service", "DEBUG") as logs:
            self.service([0.0, -1.0], min_score=0.5).answer("Super Bowl?")
        self.assertIn("no chunk scored >= 0.5 (best 0.0)", logs.output[0])
