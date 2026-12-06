"""#12: read-only usage logs over recorded, accepted chatbot requests.

Reads the ChatRequestEvent rows that the ask view already records (#10), so it needs
no new model and no change to chat/views.py. Rows contain no question or answer text.
Staff only, like the other management pages.
"""

from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncDay, TruncHour
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from .models import ChatRequestEvent
from .performance import WINDOWS  # same time windows as the performance page

RECENT_REQUEST_LIMIT = 50
MAX_BUCKETS = 31  # most recent hours/days shown in the "queries over time" table

Outcome = ChatRequestEvent.Outcome


def _outcome_counts():
    """The count columns shared by the totals cards and the per-period table."""
    return {
        "success": Count("pk", filter=Q(outcome=Outcome.SUCCESS)),
        "refused": Count("pk", filter=Q(outcome=Outcome.REFUSED)),
        "failed": Count("pk", filter=Q(outcome=Outcome.FAILURE)),
        "average_ms": Avg("duration_ms"),
    }


@staff_member_required
@require_GET
def usage_dashboard(request):
    selected_window = request.GET.get("window", "24h")
    if selected_window not in {key for key, _, _ in WINDOWS}:
        selected_window = "24h"
    _, window_label, duration = next(item for item in WINDOWS if item[0] == selected_window)

    now = timezone.now()
    events = ChatRequestEvent.objects.filter(started_at__lte=now)
    if duration is not None:
        events = events.filter(started_at__gte=now - duration)

    totals = events.aggregate(total=Count("pk"), **_outcome_counts())

    # Hourly rows for the 24-hour window, daily rows for longer windows.
    hourly = selected_window == "24h"
    buckets = list(
        events.annotate(bucket=(TruncHour if hourly else TruncDay)("started_at"))
        .values("bucket")
        .annotate(queries=Count("pk"), **_outcome_counts())
        .order_by("-bucket")[:MAX_BUCKETS]
    )
    recent_requests = list(events.order_by("-started_at", "-pk")[:RECENT_REQUEST_LIMIT])

    context = {
        "selected_window": selected_window,
        "window_label": window_label,
        "windows": [(key, label) for key, label, _ in WINDOWS],
        "as_of": now,
        "totals": totals,
        "bucket_unit": "hour" if hourly else "day",
        "bucket_format": "Y-m-d H:00 T" if hourly else "Y-m-d",
        "buckets": buckets,
        "max_buckets": MAX_BUCKETS,
        "recent_requests": recent_requests,
        "recent_request_limit": RECENT_REQUEST_LIMIT,
    }
    return render(request, "chat/usage.html", context)
