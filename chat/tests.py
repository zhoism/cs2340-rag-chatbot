from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from .views import EXAMPLE_QUESTIONS

class AskEndpointTests(TestCase):
    def post(self, body):
        return self.client.post(reverse("ask"), body, content_type="application/json")

    def test_rejects_empty_question(self):
        self.assertEqual(self.post({"question": "  "}).status_code, 400)

    def test_rejects_bad_json(self):
        self.assertEqual(self.post("not json").status_code, 400)

    def test_rejects_get(self):
        self.assertEqual(self.client.get(reverse("ask")).status_code, 405)

    @patch("chat.views.RAGService")
    def test_returns_service_answer(self, service):
        service.return_value.answer.return_value = {"answer": "ok", "refused": False, "sources": []}
        response = self.post({"question": "How much water?"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"], "ok")
        service.return_value.answer.assert_called_once_with("How much water?", effort="standard")

    @patch("chat.views.RAGService")
    def test_passes_effort_through(self, service):
        service.return_value.answer.return_value = {"answer": "ok", "refused": False, "sources": []}
        self.post({"question": "How much water?", "effort": "thorough"})
        service.return_value.answer.assert_called_once_with("How much water?", effort="thorough")

    def test_rejects_unknown_effort(self):
        self.assertEqual(self.post({"question": "How much water?", "effort": "max"}).status_code, 400)


class ExampleQuestionsTests(TestCase):
    def test_chat_page_shows_example_questions(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        for question in EXAMPLE_QUESTIONS:
            self.assertContains(response, question)