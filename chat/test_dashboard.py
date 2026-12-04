from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import ChatRequestEvent
from .performance import RECENT_FAILURE_LIMIT


class PerformanceDashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user("staff", is_staff=True)
        cls.ordinary = User.objects.create_user("ordinary")

    def setUp(self):
        self.now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        self.url = reverse("performance_dashboard")
        self.client.force_login(self.staff)
        timer = patch("chat.performance.timezone.now", return_value=self.now)
        timer.start()
        self.addCleanup(timer.stop)

    def event(self, duration=100, outcome="success", age=timedelta(hours=1)):
        return ChatRequestEvent.objects.create(
            started_at=self.now - age, duration_ms=duration, outcome=outcome,
            http_status=200, failure_code="generation_error" if outcome == "failure" else "",
        )

    def test_metrics_include_all_outcomes_and_distinguish_refusals(self):
        self.event(100)
        self.event(200, "refused")
        failure = self.event(300, "failure")
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_requests"], 3)
        self.assertEqual(response.context["average_latency_ms"], 200)
        self.assertEqual(response.context["p95_latency_ms"], 300)
        self.assertEqual(response.context["failure_count"], 1)
        self.assertAlmostEqual(response.context["failure_rate"], 100 / 3)
        self.assertEqual(response.context["refusal_count"], 1)
        self.assertEqual(response.context["recent_failures"], [failure])
        self.assertContains(response, "200.00 ms")
        self.assertContains(response, "33.33%")
        self.assertContains(response, "Prompt or generation error")

    def test_nearest_rank_p95_for_small_and_larger_datasets(self):
        for size, expected in ((1, 1), (2, 2), (20, 19), (21, 20)):
            with self.subTest(size=size):
                ChatRequestEvent.objects.all().delete()
                for value in range(size, 0, -1):
                    self.event(value)
                response = self.client.get(self.url)
                self.assertEqual(response.context["p95_latency_ms"], expected)

    def test_zero_latency_is_data(self):
        self.event(0)
        response = self.client.get(self.url)
        self.assertContains(response, "0.00 ms", count=2)
        self.assertNotContains(response, "No data")

    def test_empty_window_has_zero_counts_and_no_latency(self):
        response = self.client.get(self.url)
        for key in ("total_requests", "failure_count", "refusal_count", "failure_rate"):
            self.assertEqual(response.context[key], 0)
        self.assertIsNone(response.context["average_latency_ms"])
        self.assertIsNone(response.context["p95_latency_ms"])
        self.assertContains(response, "No data", count=2)
        self.assertContains(response, "No technical failures in this window.")

    def test_windows_filter_every_metric_and_table(self):
        self.event(100, "failure", timedelta(hours=1))
        self.event(200, "refused", timedelta(days=3))
        self.event(300, "failure", timedelta(days=20))
        self.event(400, "success", timedelta(days=40))
        cases = (("24h", 1, 100, 100, 1, 0), ("7d", 2, 150, 200, 1, 1),
                 ("30d", 3, 200, 300, 2, 1), ("all", 4, 250, 400, 2, 1))
        for window, count, average, p95, failures, refusals in cases:
            with self.subTest(window=window):
                context = self.client.get(self.url, {"window": window}).context
                self.assertEqual(context["total_requests"], count)
                self.assertEqual(context["average_latency_ms"], average)
                self.assertEqual(context["p95_latency_ms"], p95)
                self.assertEqual(context["failure_count"], failures)
                self.assertEqual(context["refusal_count"], refusals)
                self.assertAlmostEqual(context["failure_rate"], failures / count * 100)
                self.assertEqual(len(context["recent_failures"]), failures)

    def test_default_invalid_filter_and_inclusive_boundaries(self):
        for days, window in ((1, "24h"), (7, "7d"), (30, "30d")):
            with self.subTest(window=window):
                ChatRequestEvent.objects.all().delete()
                self.event(age=timedelta(days=days))
                self.event(age=timedelta(days=days, microseconds=1))
                self.event(age=timedelta(seconds=-1))  # future timestamps excluded
                context = self.client.get(self.url, {"window": window}).context
                self.assertEqual(context["total_requests"], 1)
        self.assertEqual(self.client.get(self.url).context["selected_window"], "24h")
        response = self.client.get(self.url, {"window": "invalid"})
        self.assertEqual(response.context["selected_window"], "24h")

    def test_recent_failures_order_and_limit_do_not_limit_statistics(self):
        failures = [self.event(i, "failure", timedelta(minutes=i))
                    for i in range(1, RECENT_FAILURE_LIMIT + 6)]
        context = self.client.get(self.url).context
        self.assertEqual(context["recent_failures"], failures[:RECENT_FAILURE_LIMIT])
        self.assertEqual(context["total_requests"], 25)
        self.assertEqual(context["failure_count"], 25)
        self.assertEqual(context["average_latency_ms"], 13)
        self.assertEqual(context["p95_latency_ms"], 24)
        self.assertEqual(context["failure_rate"], 100)

    def test_timestamp_ties_use_newest_id_first(self):
        first = self.event(outcome="failure")
        second = self.event(outcome="failure")
        self.assertEqual(self.client.get(self.url).context["recent_failures"], [second, first])

    def test_access_requires_active_staff_and_dashboard_does_not_record(self):
        self.assertEqual(self.url, "/manage/performance/")
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.client.force_login(self.ordinary)
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.logout()
        response = self.client.get(self.url)
        self.assertRedirects(response, reverse("admin:login") + "?next=" + self.url)
        inactive = User.objects.create_user("inactive", is_staff=True, is_active=False)
        self.client.force_login(inactive)
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.assertFalse(ChatRequestEvent.objects.exists())

    def test_post_is_not_allowed(self):
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.assertFalse(ChatRequestEvent.objects.exists())

    def test_knowledge_base_links_to_dashboard(self):
        self.assertContains(self.client.get(reverse("rag:knowledge_base")), self.url)
