from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .ingestion.pipeline import IngestError
from .models import Document

PAGE = (b"<html><head><title>Build A Kit | Ready.gov</title></head><body><main>"
        b"<h2>Water</h2><p>Store one gallon of water per person per day for several days.</p>"
        b"</main></body></html>")


class FakeEmbedder:
    def embed_documents(self, texts):
        return [[1.0, 0.0] for _ in texts]


@patch("rag.ingestion.pipeline.Embedder", FakeEmbedder)
class IngestViewTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.admin = users.objects.create_user("admin", password="x", is_staff=True)
        self.user = users.objects.create_user("user", password="x")
        self.client.force_login(self.admin)

    def messages(self, response):
        return [str(m) for m in response.context["messages"]]

    def test_staff_can_upload_an_html_file_with_its_original_url(self):
        upload = SimpleUploadedFile("kit.html", PAGE, content_type="text/html")
        response = self.client.post(reverse("rag:ingest_file"), {
            "file": upload, "url": "https://www.ready.gov/kit", "source": ""}, follow=True)
        document = Document.objects.get()
        self.assertEqual((document.title, document.source, document.url),
                         ("Build A Kit", "Ready.gov", "https://www.ready.gov/kit"))
        self.assertTrue(document.chunks.exists())
        self.assertIn("Created: Build A Kit", self.messages(response)[0])

    def test_unsupported_file_type_is_reported_and_nothing_saved(self):
        upload = SimpleUploadedFile("kit.pdf", b"%PDF-1.7", content_type="application/pdf")
        response = self.client.post(reverse("rag:ingest_file"), {"file": upload}, follow=True)
        self.assertFalse(Document.objects.exists())
        self.assertIn("Unsupported file type", self.messages(response)[0])

    def test_missing_file_is_reported(self):
        response = self.client.post(reverse("rag:ingest_file"), {}, follow=True)
        self.assertEqual(self.messages(response), ["Choose a file to upload."])

    def test_staff_can_ingest_a_url(self):
        with patch("rag.ingestion.ingestors._http_get", return_value=PAGE.decode()):
            response = self.client.post(reverse("rag:ingest_url"),
                                        {"url": "https://www.weather.gov/safety/flood"}, follow=True)
        self.assertEqual(Document.objects.get().source, "NWS")
        self.assertIn("Created:", self.messages(response)[0])

    def test_blocked_url_shows_the_reason(self):
        with patch("rag.ingestion.ingestors._http_get", side_effect=IngestError("blocked (HTTP 403)")):
            response = self.client.post(reverse("rag:ingest_url"), {"url": "https://www.ready.gov/kit"}, follow=True)
        self.assertFalse(Document.objects.exists())
        self.assertIn("blocked (HTTP 403)", self.messages(response)[0])

    def test_non_staff_cannot_ingest(self):
        self.client.force_login(self.user)
        upload = SimpleUploadedFile("kit.html", PAGE, content_type="text/html")
        self.client.post(reverse("rag:ingest_file"), {"file": upload})
        self.client.post(reverse("rag:ingest_url"), {"url": "https://www.weather.gov/safety/flood"})
        self.assertFalse(Document.objects.exists())

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get(reverse("rag:ingest_url")).status_code, 405)
        self.assertEqual(self.client.get(reverse("rag:ingest_file")).status_code, 405)
