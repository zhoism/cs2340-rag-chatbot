
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .knowledge_base import reload_knowledge_base
from .models import Document, Chunk


class KnowledgeBaseTests(TestCase):

    def setUp(self):
        # Create an administrator and an ordinary user.
        self.admin = User.objects.create_superuser(
            username="admin", password="testpass123", email="admin@example.com"
        )
        self.user = User.objects.create_user(
            username="user", password="testpass123"
        )

        # Add a sample document and an existing searchable chunk.
        self.document = Document.objects.create(
            title="Flood Safety",
            source="NWS",
            url="https://www.weather.gov/safety/flood",
            text="Flood waters can be dangerous. Move to higher ground.",
        )
        self.chunk = Chunk.objects.create(
            document=self.document,
            order=0,
            heading="Safety",
            text="Old searchable chunk",
            embedding=[0.1, 0.2],
        )

    def test_clear_removes_chunks_but_keeps_documents(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("rag:clear_knowledge_base")
        )

        self.assertRedirects(response, reverse("rag:knowledge_base"))
        self.assertEqual(Document.objects.count(), 1)
        self.assertEqual(Chunk.objects.count(), 0)

    def test_delete_all_removes_documents_and_chunks(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("rag:delete_knowledge_base"),
            {"confirmation": "DELETE ALL"}
        )

        self.assertRedirects(response, reverse("rag:knowledge_base"))
        self.assertEqual(Document.objects.count(), 0)
        self.assertEqual(Chunk.objects.count(), 0)

    def test_delete_all_requires_correct_confirmation(self):
        self.client.force_login(self.admin)

        self.client.post(
            reverse("rag:delete_knowledge_base"),
            {"confirmation": "wrong"}
        )

        self.assertEqual(Document.objects.count(), 1)
        self.assertEqual(Chunk.objects.count(), 1)

    def test_reload_rebuilds_chunks(self):
        with patch("rag.knowledge_base.Embedder") as MockEmbedder:
            MockEmbedder.return_value.embed_documents.return_value = [[0.3, 0.4]]

            count = reload_knowledge_base()

        self.assertEqual(count, 1)
        self.assertEqual(Document.objects.count(), 1)
        self.assertEqual(Chunk.objects.count(), 1)

        new_chunk = Chunk.objects.get()
        self.assertNotEqual(new_chunk.text, "Old searchable chunk")
        self.assertEqual(new_chunk.embedding, [0.3, 0.4])

    def test_failed_reload_preserves_old_chunks(self):
        with patch("rag.knowledge_base.Embedder") as MockEmbedder:
            MockEmbedder.return_value.embed_documents.side_effect = RuntimeError(
                "Embedding failed"
            )

            with self.assertRaises(RuntimeError):
                reload_knowledge_base()

        self.assertEqual(Chunk.objects.count(), 1)
        self.assertEqual(Chunk.objects.get().text, "Old searchable chunk")

    def test_ordinary_user_cannot_clear_chunks(self):
        self.client.force_login(self.user)

        self.client.post(reverse("rag:clear_knowledge_base"))

        self.assertEqual(Chunk.objects.count(), 1)

    def test_ordinary_user_cannot_delete_documents(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("rag:delete_knowledge_base"),
            {"confirmation": "DELETE ALL"}
        )

        self.assertEqual(Document.objects.count(), 1)

    def test_get_request_cannot_clear_chunks(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse("rag:clear_knowledge_base"))

        self.assertEqual(response.status_code, 405)
        self.assertEqual(Chunk.objects.count(), 1)

    def test_reload_twice_does_not_duplicate_chunks(self):
        with patch("rag.knowledge_base.Embedder") as MockEmbedder:
            MockEmbedder.return_value.embed_documents.return_value = [[0.3, 0.4]]

            reload_knowledge_base()
            reload_knowledge_base()

        self.assertEqual(Chunk.objects.count(), 1)

    def test_reload_with_empty_document_preserves_chunks(self):
        self.document.text = ""
        self.document.save()

        with patch("rag.knowledge_base.Embedder"):
            with self.assertRaises(ValueError):
                reload_knowledge_base()

        self.assertEqual(Chunk.objects.count(), 1)
        self.assertEqual(Chunk.objects.get().text, "Old searchable chunk")

    def test_reload_embedding_count_mismatch_preserves_chunks(self):
        with patch("rag.knowledge_base.Embedder") as MockEmbedder:
            MockEmbedder.return_value.embed_documents.return_value = []

            with self.assertRaises(ValueError):
                reload_knowledge_base()

        self.assertEqual(Chunk.objects.count(), 1)
        self.assertEqual(Chunk.objects.get().text, "Old searchable chunk")

    def test_ordinary_user_cannot_reload(self):
        self.client.force_login(self.user)

        with patch("rag.views.reload_knowledge_base") as mock_reload:
            self.client.post(reverse("rag:reload_knowledge_base"))

        mock_reload.assert_not_called()
        self.assertEqual(Chunk.objects.count(), 1)
