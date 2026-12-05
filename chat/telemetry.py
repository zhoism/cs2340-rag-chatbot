"""Best-effort persistence shared by performance monitoring and usage logs."""

import logging

from django.db import transaction

from .models import ChatRequestEvent

logger = logging.getLogger(__name__)


def record_request_event(**fields):
    """Attempt one write without changing the request's response or exception.

    The savepoint also isolates a database error from an enclosing transaction.
    """
    try:
        with transaction.atomic():
            ChatRequestEvent.objects.create(**fields)
    except Exception:
        logger.exception("Could not record chatbot request telemetry")
