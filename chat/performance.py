"""Read-only performance summaries over recorded, accepted chatbot requests."""

from datetime import timedelta
from math import ceil

from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from .models import ChatRequestEvent

WINDOWS = (
    ("24h", "Last 24 hours", timedelta(hours=24)),
    ("7d", "Last 7 days", timedelta(days=7)),
    ("30d", "Last 30 days", timedelta(days=30)),
    ("all", "All time", None),
)
RECENT_FAILURE_LIMIT = 20


@staff_member_required
@require_GET
def performance_dashboard(request):
    selected_window = request.GET.get("window", "24h")
    if selected_window not in {key for key, _, _ in WINDOWS}:
        selected_window = "24h"
    _, window_label, duration = next(item for item in WINDOWS if item[0] == selected_window)
    now = timezone.now()
    events = ChatRequestEvent.objects.filter(started_at__lte=now)
    if duration is not None:
        events = events.filter(started_at__gte=now - duration)

    # One snapshot keeps cards and the table consistent if requests arrive while
    # rendering. Suitable for this small project; large histories need DB aggregates.
    events = list(events.order_by("-started_at", "-pk"))
    latencies = sorted(event.duration_ms for event in events)
    total = len(events)
    failures = [event for event in events if event.outcome == ChatRequestEvent.Outcome.FAILURE]
    context = {
        "selected_window": selected_window,
        "window_label": window_label,
        "windows": [(key, label) for key, label, _ in WINDOWS],
        "as_of": now,
        "total_requests": total,
        "average_latency_ms": sum(latencies) / total if total else None,
        # Nearest rank: the ceil(0.95 * N)th observation, numbered starting at 1.
        "p95_latency_ms": latencies[ceil(0.95 * total) - 1] if total else None,
        "failure_count": len(failures),
        "failure_rate": 100 * len(failures) / total if total else 0,
        "refusal_count": sum(event.outcome == ChatRequestEvent.Outcome.REFUSED for event in events),
        "recent_failures": failures[:RECENT_FAILURE_LIMIT],
        "recent_failure_limit": RECENT_FAILURE_LIMIT,
    }
    return render(request, "chat/performance.html", context)
