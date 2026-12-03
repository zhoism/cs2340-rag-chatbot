import json

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from rag.service import RAGService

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
        body = json.loads(request.body)
        question = str(body.get("question", "")).strip()
        effort = str(body.get("effort", "standard"))
    except (json.JSONDecodeError, AttributeError):
        return JsonResponse({"error": "Send JSON like {\"question\": \"...\"}."}, status=400)
    if not question:
        return JsonResponse({"error": "Question is empty."}, status=400)
    if len(question) > MAX_QUESTION_LENGTH:
        return JsonResponse({"error": f"Question is longer than {MAX_QUESTION_LENGTH} characters."}, status=400)
    if effort not in settings.RAG_EFFORT:
        return JsonResponse({"error": f"effort must be one of {sorted(settings.RAG_EFFORT)}."}, status=400)
    return JsonResponse(RAGService().answer(question, effort=effort))
