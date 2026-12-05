from datetime import datetime, timezone as datetime_timezone
from unittest.mock import Mock, patch

import httpx

from django.db import DatabaseError, IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from rag.emergency import resources_for
from rag.llm import GeminiLLM
from rag.service import NO_INFO, UNAVAILABLE, RAGService

from .models import ChatRequestEvent
from .telemetry import record_request_event


class RequestMonitoringTests(TestCase):
    def setUp(self):
        self.service_patch = patch("chat.views.RAGService")
        self.factory = self.service_patch.start()
        self.addCleanup(self.service_patch.stop)
        self.factory.return_value.failure_code = None
        self.result = {"answer": "Pack water.", "refused": False, "sources": []}
        self.factory.return_value.answer.return_value = self.result

    def post(self, body=None):
        return self.client.post(
            reverse("ask"), {"question": "How much water?"} if body is None else body,
            content_type="application/json",
        )

    def test_success_timing_includes_initialization_and_serialization(self):
        started_at = datetime(2026, 12, 4, 12, tzinfo=datetime_timezone.utc)
        stages = []
        from django.http import JsonResponse

        def construct():
            stages.append("construct")
            return self.factory.return_value

        def serialize(result):
            stages.append("serialize")
            return JsonResponse(result)

        def clock():
            if not stages:
                stages.append("start")
                return 10.0
            self.assertEqual(stages, ["start", "construct", "serialize"])
            stages.append("stop")
            return 10.125

        def record(**fields):
            self.assertEqual(stages[-1], "stop")
            record_request_event(**fields)

        self.factory.side_effect = construct
        with patch("chat.views.timezone.now", return_value=started_at), \
                patch("chat.views.time.perf_counter", side_effect=clock) as timer, \
                patch("chat.views.JsonResponse", side_effect=serialize), \
                patch("chat.views.record_request_event", side_effect=record) as writer:
            response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), self.result)
        self.assertEqual(timer.call_count, 2)
        writer.assert_called_once()
        event = ChatRequestEvent.objects.get()
        self.assertEqual(event.started_at, started_at)
        self.assertEqual(event.duration_ms, 125.0)
        self.assertEqual(event.outcome, "success")
        self.assertEqual(event.http_status, 200)
        self.assertEqual(event.failure_code, "")

    def test_legitimate_refusal(self):
        result = {"answer": NO_INFO, "refused": True, "sources": []}
        self.factory.return_value.answer.return_value = result
        self.assertEqual(self.post().json(), result)
        event = ChatRequestEvent.objects.get()
        self.assertEqual(event.outcome, "refused")
        self.assertEqual(event.failure_code, "")
        self.assertEqual(event.http_status, 200)

    def test_handled_failure_is_not_mistaken_for_refusal(self):
        result = {"answer": UNAVAILABLE, "refused": True, "sources": []}
        self.factory.return_value.answer.return_value = result
        self.factory.return_value.failure_code = "generation_error"
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), result)
        event = ChatRequestEvent.objects.get()
        self.assertEqual(event.outcome, "failure")
        self.assertEqual(event.failure_code, "generation_error")
        self.assertEqual(event.http_status, 200)

    def test_real_service_generation_failure_records_event_through_endpoint(self):
        chunk = Mock(text="Safety > Water: Pack water.")
        retriever = Mock()
        retriever.top_k.return_value = [(chunk, 1.0)]
        llm = Mock()
        llm.generate.side_effect = RuntimeError("Simulated generation failure")

        def real_service():
            return RAGService(retriever=retriever, llm=llm, top_k=5, min_score=0.5)

        self.factory.side_effect = real_service
        with self.assertLogs("rag.service", "ERROR"):
            response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"answer": UNAVAILABLE, "refused": True, "sources": []})
        self.factory.assert_called_once_with()
        retriever.top_k.assert_called_once_with("How much water?", 5)
        llm.generate.assert_called_once()
        event = ChatRequestEvent.objects.get()
        self.assertEqual(event.outcome, "failure")
        self.assertEqual(event.failure_code, "generation_error")
        self.assertEqual(event.http_status, 200)

    def test_unexpected_exceptions_propagate_and_record_once(self):
        for stage in ("construction", "answer", "serialization"):
            with self.subTest(stage=stage):
                ChatRequestEvent.objects.all().delete()
                self.factory.side_effect = None
                self.factory.return_value.answer.side_effect = None
                error = RuntimeError(stage)
                if stage == "construction":
                    self.factory.side_effect = error
                elif stage == "answer":
                    self.factory.return_value.answer.side_effect = error
                with patch("chat.views.JsonResponse", side_effect=error if stage == "serialization" else None) as serializer:
                    if stage != "serialization":
                        from django.http import JsonResponse
                        serializer.side_effect = JsonResponse
                    with self.assertRaises(RuntimeError) as caught:
                        self.post()
                self.assertIs(caught.exception, error)
                event = ChatRequestEvent.objects.get()
                self.assertEqual(event.outcome, "failure")
                self.assertEqual(event.failure_code, "unhandled_exception")
                self.assertEqual(event.http_status, 500)
                self.assertGreaterEqual(event.duration_ms, 0)

    def test_invalid_requests_are_not_recorded(self):
        for body in ("not json", {"question": " "}, {"question": "x" * 501}):
            self.assertEqual(self.post(body).status_code, 400)
        self.assertEqual(self.client.get(reverse("ask")).status_code, 405)
        self.factory.assert_not_called()
        self.assertFalse(ChatRequestEvent.objects.exists())

    def test_event_write_failure_does_not_break_response_or_database_transaction(self):
        with patch("chat.telemetry.ChatRequestEvent.objects.create", side_effect=DatabaseError("write failed")) as create:
            with self.assertLogs("chat.telemetry", "ERROR"):
                response = self.post()
        create.assert_called_once()
        self.assertEqual(response.json(), self.result)
        self.assertFalse(ChatRequestEvent.objects.exists())

    def test_event_write_failure_does_not_mask_original_exception(self):
        original = RuntimeError("original")
        self.factory.return_value.answer.side_effect = original
        with patch("chat.telemetry.ChatRequestEvent.objects.create", side_effect=DatabaseError("write failed")):
            with self.assertLogs("chat.telemetry", "ERROR"), self.assertRaises(RuntimeError) as caught:
                self.post()
        self.assertIs(caught.exception, original)

    def test_optional_emergency_resources_are_unchanged(self):
        self.result["resources"] = resources_for("Water is rising in my basement right now")
        self.assertEqual(self.post().json(), self.result)
        self.assertEqual(ChatRequestEvent.objects.count(), 1)

    def test_model_ordering_and_nonnegative_duration_constraint(self):
        timestamp = datetime(2026, 12, 4, tzinfo=datetime_timezone.utc)
        fields = dict(started_at=timestamp, duration_ms=0, outcome="success", http_status=200)
        first = ChatRequestEvent.objects.create(**fields)
        second = ChatRequestEvent.objects.create(**fields)
        self.assertEqual(list(ChatRequestEvent.objects.values_list("pk", flat=True)), [second.pk, first.pk])
        with self.assertRaises(IntegrityError), transaction.atomic():
            ChatRequestEvent.objects.create(**{**fields, "duration_ms": -1})


class ServiceFailureClassificationTests(TestCase):
    def service(self, *, reply="Pack water.", error=None, hits=True, prompt_builder=None):
        chunk = Mock(text="Safety: Pack water.", heading="Safety", document_id=1)
        chunk.document.title, chunk.document.url = "Safety", "https://example.org/safety"
        retriever = Mock()
        retriever.top_k.return_value = [(chunk, 1.0)] if hits else []
        llm = Mock()
        llm.generate.return_value = reply
        llm.generate.side_effect = error
        kwargs = {"prompt_builder": prompt_builder} if prompt_builder else {}
        return RAGService(retriever=retriever, llm=llm, top_k=5, min_score=0.5, **kwargs)

    def test_caught_prompt_and_llm_errors_are_internal_only(self):
        for prompt_failure in (False, True):
            with self.subTest(prompt_failure=prompt_failure):
                error = RuntimeError("failure")
                service = self.service(
                    error=None if prompt_failure else error,
                    prompt_builder=Mock(side_effect=error) if prompt_failure else None,
                )
                self.assertIsNone(service.failure_code)
                with self.assertLogs("rag.service", "ERROR"):
                    result = service.answer("Water?")
                self.assertEqual(result, {"answer": UNAVAILABLE, "refused": True, "sources": []})
                self.assertEqual(service.failure_code, "generation_error")

    def test_empty_output_is_failure_but_public_refusal_is_unchanged(self):
        for reply in ("", None):
            service = self.service(reply=reply)
            self.assertEqual(service.answer("Water?"), {"answer": NO_INFO, "refused": True, "sources": []})
            self.assertEqual(service.failure_code, "empty_model_response")

    def test_legitimate_refusals_have_no_failure_code(self):
        for service in (self.service(hits=False), self.service(reply=NO_INFO)):
            self.assertTrue(service.answer("Water?")["refused"])
            self.assertIsNone(service.failure_code)

    def test_fallback_success_is_not_a_request_failure(self):
        # Exercise the existing fallback loop with a fake client, never an API call.
        llm = GeminiLLM.__new__(GeminiLLM)
        llm.models = ["primary", "fallback"]
        llm.client = Mock()
        llm.client.models.generate_content.side_effect = [
            httpx.TimeoutException("primary timed out"), Mock(text="Pack water."),
        ]
        service = self.service()
        service.llm = llm
        self.assertFalse(service.answer("Water?")["refused"])
        self.assertIsNone(service.failure_code)
        self.assertEqual(llm.client.models.generate_content.call_count, 2)

    def test_failure_state_resets_and_emergency_resources_survive(self):
        service = self.service(error=RuntimeError("failure"))
        question = "Water is rising in my basement right now"
        with self.assertLogs("rag.service", "ERROR"):
            result = service.answer(question)
        self.assertEqual(result["resources"], resources_for(question))
        self.assertEqual(service.failure_code, "generation_error")
        service.llm.generate.side_effect = None
        service.llm.generate.return_value = "Move upstairs."
        result = service.answer(question)
        self.assertFalse(result["refused"])
        self.assertEqual(result["resources"], resources_for(question))
        self.assertIsNone(service.failure_code)
