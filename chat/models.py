from django.db import models
from django.utils import timezone


class ChatRequestEvent(models.Model):
    """One accepted website query; contains no question or answer content."""

    class Outcome(models.TextChoices):
        SUCCESS = "success", "Success"
        REFUSED = "refused", "Refused"
        FAILURE = "failure", "Failure"

    class FailureCode(models.TextChoices):
        GENERATION_ERROR = "generation_error", "Prompt or generation error"
        EMPTY_MODEL_RESPONSE = "empty_model_response", "Empty model response"
        UNHANDLED_EXCEPTION = "unhandled_exception", "Unhandled exception"

    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    duration_ms = models.FloatField()
    outcome = models.CharField(max_length=10, choices=Outcome.choices)
    http_status = models.PositiveSmallIntegerField()
    failure_code = models.CharField(max_length=32, choices=FailureCode.choices, blank=True)

    class Meta:
        ordering = ["-started_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(duration_ms__gte=0), name="chat_event_duration_nonnegative"
            ),
        ]
