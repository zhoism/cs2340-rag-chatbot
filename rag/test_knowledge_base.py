
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import DatabaseError
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from .knowledge_base import reload_knowledge_base
from .models import Document, Chunk
from .reload_chunker import MAX_WORDS, chunk_document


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

    def test_reload_preserves_sections_and_development_headings(self):
        self.document.text = (
            "NWS Floods > Preparation: Pack water.\nPack food.\n\n"
            "NWS Floods > During: Move uphill."
        )
        self.document.save()
        with patch("rag.knowledge_base.Embedder") as embedder:
            embedder.return_value.embed_documents.side_effect = (
                lambda texts: [[0.3, 0.4] for _ in texts]
            )
            reload_knowledge_base()
            first = list(Chunk.objects.values_list("heading", "text"))
            reload_knowledge_base()

        self.assertEqual(first, [
            ("Preparation", "NWS Floods > Preparation: Pack water. Pack food."),
            ("During", "NWS Floods > During: Move uphill."),
        ])
        self.assertEqual(list(Chunk.objects.values_list("heading", "text")), first)
        embedder.return_value.embed_documents.assert_called_with(
            [text for _, text in first]
        )

    def test_reload_without_headings_preserves_paragraphs(self):
        self.document.text = "Pack water.\n\nMove uphill."
        self.document.save()
        with patch("rag.knowledge_base.Embedder") as embedder:
            embedder.return_value.embed_documents.return_value = [[1, 0], [0, 1]]
            reload_knowledge_base()
        self.assertEqual(list(Chunk.objects.values_list("heading", "text")), [
            ("", "Flood Safety: Pack water."),
            ("", "Flood Safety: Move uphill."),
        ])

    def test_database_replacement_failure_rolls_back_deletion(self):
        original = list(Chunk.objects.values())

        def fail_insert(*args, **kwargs):
            self.assertFalse(Chunk.objects.exists())
            raise DatabaseError("Insertion failed")

        with patch("rag.knowledge_base.Embedder") as embedder:
            embedder.return_value.embed_documents.return_value = [[0.3, 0.4]]
            with patch("rag.knowledge_base.Chunk.objects.bulk_create", side_effect=fail_insert):
                with self.assertRaises(DatabaseError):
                    reload_knowledge_base()
        self.assertEqual(list(Chunk.objects.values()), original)

    def test_mutations_require_staff_post_and_csrf(self):
        routes = ("clear_knowledge_base", "delete_knowledge_base", "reload_knowledge_base")
        for route in routes:
            url = reverse("rag:" + route)
            with self.subTest(route=route):
                self.client.logout()
                self.assertEqual(self.client.post(url).status_code, 302)
                self.client.force_login(self.user)
                self.assertEqual(self.client.post(url).status_code, 302)
                self.client.force_login(self.admin)
                self.assertEqual(self.client.get(url).status_code, 405)
                csrf_client = Client(enforce_csrf_checks=True)
                csrf_client.force_login(self.admin)
                self.assertEqual(csrf_client.post(url).status_code, 403)
        self.assertEqual(Chunk.objects.get().pk, self.chunk.pk)

    def test_admin_save_does_not_embed_or_replace_chunks(self):
        self.client.force_login(self.admin)
        with patch("rag.knowledge_base.Embedder") as embedder:
            response = self.client.post(
                reverse("admin:rag_document_change", args=[self.document.pk]),
                {"title": "Updated", "source": "NWS", "url": self.document.url,
                 "text": "Updated text.", "content_hash": ""},
            )
        self.assertEqual(response.status_code, 302)
        embedder.assert_not_called()
        self.document.refresh_from_db()
        self.assertEqual(self.document.text, "Updated text.")
        self.assertEqual(Chunk.objects.get().text, "Old searchable chunk")


class TemporaryChunkerTests(SimpleTestCase):
    def test_sentence_boundaries_and_repeated_breadcrumbs(self):
        sentence = " ".join(["water"] * 200) + "."
        pieces = list(chunk_document("Flood", f"Flood > Safety: {sentence} {sentence}"))
        self.assertEqual(len(pieces), 2)
        for heading, text in pieces:
            self.assertEqual(heading, "Safety")
            self.assertEqual(text, "Flood > Safety: " + sentence)
            self.assertLessEqual(len(text.split()), MAX_WORDS)

    def test_long_sentence_fallback_keeps_all_words(self):
        pieces = list(chunk_document("Flood", "water " * 800))
        self.assertEqual(sum(text.split().count("water") for _, text in pieces), 800)
        self.assertTrue(all(len(text.split()) <= MAX_WORDS for _, text in pieces))

    def test_title_only_breadcrumb_is_not_duplicated(self):
        self.assertEqual(list(chunk_document("Flood", "Flood: Pack water.")),
                         [("", "Flood: Pack water.")])
