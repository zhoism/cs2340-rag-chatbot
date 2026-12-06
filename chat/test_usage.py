"""Tests for the staff-only usage log page (#12). Offline; uses the test database only."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import ChatRequestEvent
from .usage import RECENT_REQUEST_LIMIT

Outcome = ChatRequestEvent.Outcome
FailureCode = ChatRequestEvent.FailureCode


def make_event(when, ms=100.0, outcome=Outcome.SUCCESS, status=200, code=""):
    return ChatRequestEvent.objects.create(
        started_at=when, duration_ms=ms, outcome=outcome, http_status=status, failure_code=code)


class UsageAccessTests(TestCase):
    def setUp(self):
        self.url = reverse("usage_dashboard")

    def test_anonymous_visitors_are_sent_to_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_non_staff_users_are_sent_to_login(self):
        user = get_user_model().objects.create_user("visitor", password="pw-for-tests")
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_staff_can_view_the_page(self):
        user = get_user_model().objects.create_user("admin1", password="pw-for-tests", is_staff=True)
        self.client.force_login(user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Chatbot Usage Logs")

    def test_only_get_is_allowed(self):
        user = get_user_model().objects.create_user("admin1", password="pw-for-tests", is_staff=True)
        self.client.force_login(user)
        self.assertEqual(self.client.post(self.url).status_code, 405)


class UsageContentTests(TestCase):
    def setUp(self):
        self.url = reverse("usage_dashboard")
        self.now = timezone.now()
        user = get_user_model().objects.create_user("admin1", password="pw-for-tests", is_staff=True)
        self.client.force_login(user)

    def get(self, window=None):
        return self.client.get(self.url, {"window": window} if window else {})

    def test_empty_state(self):
        response = self.get()
        self.assertEqual(response.context["totals"]["total"], 0)
        self.assertIsNone(response.context["totals"]["average_ms"])
        self.assertContains(response, "No data")
        self.assertContains(response, "No queries in this window.")

    def test_totals_count_each_outcome_and_average_the_response_time(self):
        make_event(self.now - timedelta(minutes=5), ms=100, outcome=Outcome.SUCCESS)
        make_event(self.now - timedelta(minutes=4), ms=200, outcome=Outcome.SUCCESS)
        make_event(self.now - timedelta(minutes=3), ms=300, outcome=Outcome.REFUSED)
        make_event(self.now - timedelta(minutes=2), ms=600, outcome=Outcome.FAILURE, status=500,
                   code=FailureCode.GENERATION_ERROR)
        totals = self.get().context["totals"]
        self.assertEqual((totals["total"], totals["success"], totals["refused"], totals["failed"]), (4, 2, 1, 1))
        self.assertEqual(totals["average_ms"], 300.0)

    def test_window_filters_out_older_requests(self):
        make_event(self.now - timedelta(hours=1))
        make_event(self.now - timedelta(days=3))
        make_event(self.now - timedelta(days=20))
        make_event(self.now - timedelta(days=90))
        self.assertEqual(self.get("24h").context["totals"]["total"], 1)
        self.assertEqual(self.get("7d").context["totals"]["total"], 2)
        self.assertEqual(self.get("30d").context["totals"]["total"], 3)
        self.assertEqual(self.get("all").context["totals"]["total"], 4)

    def test_unknown_window_falls_back_to_24_hours(self):
        make_event(self.now - timedelta(hours=1))
        make_event(self.now - timedelta(days=3))
        response = self.get("bogus")
        self.assertEqual(response.context["selected_window"], "24h")
        self.assertEqual(response.context["totals"]["total"], 1)

    def test_requests_from_the_future_are_ignored(self):
        make_event(self.now + timedelta(hours=1))
        self.assertEqual(self.get().context["totals"]["total"], 0)

    def test_recent_table_lists_newest_first_with_all_columns(self):
        make_event(self.now - timedelta(minutes=10), ms=111.5, outcome=Outcome.SUCCESS)
        make_event(self.now - timedelta(minutes=1), ms=222.5, outcome=Outcome.FAILURE, status=500,
                   code=FailureCode.EMPTY_MODEL_RESPONSE)
        response = self.get()
        recent = response.context["recent_requests"]
        self.assertEqual([e.duration_ms for e in recent], [222.5, 111.5])
        self.assertContains(response, "222.50 ms")
        self.assertContains(response, "Failure")
        self.assertContains(response, "Empty model response")
        self.assertContains(response, "500")
        self.assertContains(response, "Success")

    def test_recent_table_is_capped(self):
        for minutes in range(RECENT_REQUEST_LIMIT + 5):
            make_event(self.now - timedelta(minutes=minutes + 1))
        response = self.get()
        self.assertEqual(len(response.context["recent_requests"]), RECENT_REQUEST_LIMIT)
        self.assertEqual(response.context["totals"]["total"], RECENT_REQUEST_LIMIT + 5)

    def test_24_hour_window_groups_by_hour(self):
        base = (self.now - timedelta(hours=3)).replace(minute=10, second=0, microsecond=0)
        make_event(base, ms=100)
        make_event(base + timedelta(minutes=5), ms=300, outcome=Outcome.REFUSED)
        make_event(base - timedelta(hours=1), ms=50, outcome=Outcome.FAILURE, status=500,
                   code=FailureCode.UNHANDLED_EXCEPTION)
        response = self.get("24h")
        self.assertEqual(response.context["bucket_unit"], "hour")
        newest, older = response.context["buckets"]
        self.assertEqual((newest["queries"], newest["refused"], newest["failed"]), (2, 1, 0))
        self.assertEqual(newest["average_ms"], 200.0)
        self.assertEqual((older["queries"], older["failed"]), (1, 1))
        self.assertContains(response, f"{base:%Y-%m-%d %H}:00")

    def test_longer_windows_group_by_day(self):
        day = (self.now - timedelta(days=2)).replace(hour=10, minute=0, second=0, microsecond=0)
        make_event(day)
        make_event(day + timedelta(hours=5))
        make_event(day - timedelta(days=1))
        response = self.get("7d")
        self.assertEqual(response.context["bucket_unit"], "day")
        self.assertEqual([row["queries"] for row in response.context["buckets"]], [2, 1])
        self.assertContains(response, f"{day:%Y-%m-%d}")

    def test_page_links_to_the_other_management_pages(self):
        response = self.get()
        self.assertContains(response, reverse("performance_dashboard"))
        self.assertContains(response, reverse("rag:knowledge_base"))
