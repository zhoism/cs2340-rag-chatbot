import json
import time

from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST

from rag.service import RAGService

from .models import ChatRequestEvent
from .telemetry import record_request_event

MAX_QUESTION_LENGTH = 500

EXAMPLE_QUESTIONS = [
    "Is it safe to drive through a flooded road?",
    "What should I do during a flood?",
    "How should I prepare for a hurricane?",
]


def index(request):
    return render(request, "chat/index.html", {"example_questions": EXAMPLE_QUESTIONS})


@require_POST
def ask(request):
    try:
        question = str(json.loads(request.body).get("question", "")).strip()
    except (json.JSONDecodeError, AttributeError):
        return JsonResponse({"error": "Send JSON like {\"question\": \"...\"}."}, status=400)
    if not question:
        return JsonResponse({"error": "Question is empty."}, status=400)
    if len(question) > MAX_QUESTION_LENGTH:
        return JsonResponse({"error": f"Question is longer than {MAX_QUESTION_LENGTH} characters."}, status=400)
    # Only accepted questions are counted. Include initialization and serialization,
    # but exclude the telemetry write from server processing latency.
    started_at = timezone.now()
    start = time.perf_counter()
    outcome = ChatRequestEvent.Outcome.FAILURE
    failure_code = ChatRequestEvent.FailureCode.UNHANDLED_EXCEPTION
    http_status = 500
    try:
        service = RAGService()
        result = service.answer(question)
        response = JsonResponse(result)
        if service.failure_code is not None:
            failure_code = service.failure_code
        else:
            outcome = (ChatRequestEvent.Outcome.REFUSED if result["refused"]
                       else ChatRequestEvent.Outcome.SUCCESS)
            failure_code = ""
        http_status = response.status_code
        return response
    finally:
        duration_ms = max(0.0, (time.perf_counter() - start) * 1000)
        record_request_event(
            started_at=started_at, duration_ms=duration_ms, outcome=outcome,
            http_status=http_status, failure_code=failure_code,
        )
