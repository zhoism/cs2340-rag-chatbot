"""Offline tests for #6 (pipeline, ingestors, ingest command). A fake embedder and fake downloads
mean no model, network or API key is needed."""

import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

import requests
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from rag.ingestion.ingestors import FileUploadIngestor, UrlIngestor, _http_get, guess_source
from rag.ingestion.pipeline import IngestError, content_hash, save_document
from rag.models import Chunk, Document

DIMS = 384

KIT_HTML = """<html><head><title>Build A Kit | Ready.gov</title></head><body>
<nav><ul><li>Home</li></ul></nav>
<main><h2>Basic Supplies</h2><p>Store one gallon of water per person per day for several days.</p>
<h2>Maintaining Your Kit</h2><p>Replace expired items every year and update your kit as needs change.</p></main>
<footer>Copyright</footer></body></html>"""


class FakeEmbedder:
    """Returns a fixed 384-dim vector per text and remembers how often it was called."""

    def __init__(self):
        self.calls = 0

    def embed_documents(self, texts):
        self.calls += 1
        return [[1.0] + [0.0] * (DIMS - 1) for _ in texts]


class BrokenEmbedder:
    def embed_documents(self, texts):
        raise RuntimeError("model unavailable")


class ShortEmbedder:
    def embed_documents(self, texts):
        return [[0.0] * DIMS]


def save(embedder, **overrides):
    values = dict(title="Doc", source="NWS", url="https://example.gov/a",
                  text="## Water\n\nOne gallon per person.")
    values.update(overrides)
    return save_document(embedder=embedder, **values)


class SaveDocumentTests(TestCase):
    def setUp(self):
        self.embedder = FakeEmbedder()

    def test_creates_document_and_chunks_following_the_contract(self):
        result = save(self.embedder, text="## Water\n\nOne gallon.\n\n## Food\n\nThree days.")
        doc = result.document
        self.assertEqual(result.status, "created")
        self.assertEqual((doc.title, doc.source, doc.url), ("Doc", "NWS", "https://example.gov/a"))
        self.assertEqual(doc.text, "## Water\n\nOne gallon.\n\n## Food\n\nThree days.")
        self.assertEqual(doc.content_hash, content_hash(doc.text))
        chunks = list(doc.chunks.all())
        self.assertEqual([c.order for c in chunks], [0, 1])
        self.assertEqual([c.heading for c in chunks], ["Water", "Food"])
        self.assertEqual(chunks[0].text, "Doc > Water: One gallon.")
        self.assertEqual(len(chunks[0].embedding), DIMS)
        self.assertEqual(result.chunk_count, 2)

    def test_empty_text_is_rejected_and_nothing_is_saved(self):
        with self.assertRaises(IngestError):
            save(self.embedder, text="  \n ")
        self.assertEqual(Document.objects.count(), 0)

    def test_missing_title_and_url_is_rejected(self):
        with self.assertRaises(IngestError):
            save(self.embedder, title="", url="")

    def test_title_falls_back_to_url(self):
        self.assertEqual(save(self.embedder, title="").document.title, "https://example.gov/a")

    def test_overlong_url_is_rejected(self):
        with self.assertRaises(IngestError):
            save(self.embedder, url="https://example.gov/" + "a" * 250)

    def test_same_url_and_text_is_skipped_without_embedding_again(self):
        first = save(self.embedder)
        calls = self.embedder.calls
        second = save(self.embedder)
        self.assertEqual(second.status, "unchanged")
        self.assertEqual(second.document.pk, first.document.pk)
        self.assertEqual(self.embedder.calls, calls)
        self.assertEqual(Document.objects.count(), 1)
        self.assertEqual(Chunk.objects.count(), first.chunk_count)

    def test_changed_text_updates_the_same_document_and_replaces_chunks(self):
        first = save(self.embedder)
        second = save(self.embedder, text="## Water\n\nTwo gallons per person.")
        self.assertEqual(second.status, "updated")
        self.assertEqual(second.document.pk, first.document.pk)
        self.assertEqual(Document.objects.count(), 1)
        self.assertEqual([c.text for c in Chunk.objects.all()], ["Doc > Water: Two gallons per person."])
        self.assertEqual(Document.objects.get().content_hash, content_hash("## Water\n\nTwo gallons per person."))

    def test_without_a_url_identical_text_is_matched_by_hash(self):
        save(self.embedder, url="")
        again = save(self.embedder, url="")
        self.assertEqual(again.status, "unchanged")
        self.assertEqual(Document.objects.count(), 1)

    def test_adding_a_url_later_updates_the_existing_document(self):
        save(self.embedder, url="")
        again = save(self.embedder, url="https://example.gov/a")
        self.assertEqual(again.status, "updated")
        self.assertEqual(Document.objects.get().url, "https://example.gov/a")

    def test_reupload_without_a_url_keeps_the_existing_url(self):
        save(self.embedder)
        again = save(self.embedder, url="")
        self.assertEqual(again.status, "unchanged")
        self.assertEqual(Document.objects.get().url, "https://example.gov/a")

    def test_new_title_rebuilds_chunks_because_breadcrumbs_change(self):
        save(self.embedder)
        again = save(self.embedder, title="Renamed")
        self.assertEqual(again.status, "updated")
        self.assertTrue(Chunk.objects.get().text.startswith("Renamed > Water:"))

    def test_chunks_cleared_by_the_admin_are_rebuilt(self):
        save(self.embedder)
        Chunk.objects.all().delete()  # what Kat's "clear knowledge base" does
        again = save(self.embedder)
        self.assertEqual(again.status, "updated")
        self.assertEqual(Chunk.objects.count(), 1)

    def test_hand_added_admin_document_without_hash_is_updated_in_place(self):
        Document.objects.create(title="Doc", source="NWS", url="https://example.gov/a", text="old", content_hash="")
        again = save(self.embedder)
        self.assertEqual(again.status, "updated")
        self.assertEqual(Document.objects.count(), 1)

    def test_embedder_failure_leaves_existing_data_untouched(self):
        save(self.embedder)
        with self.assertRaises(RuntimeError):
            save(BrokenEmbedder(), text="## Water\n\nChanged text.")
        self.assertEqual(Document.objects.get().text, "## Water\n\nOne gallon per person.")
        self.assertEqual(Chunk.objects.get().text, "Doc > Water: One gallon per person.")

    def test_embedder_failure_on_a_new_document_saves_nothing(self):
        with self.assertRaises(RuntimeError):
            save(BrokenEmbedder())
        self.assertEqual(Document.objects.count(), 0)

    def test_wrong_number_of_vectors_is_rejected(self):
        with self.assertRaises(IngestError):
            save(ShortEmbedder(), text="## A\n\nOne.\n\n## B\n\nTwo.")
        self.assertEqual(Document.objects.count(), 0)

    def test_default_embedder_is_the_shared_rag_embedder(self):
        with mock.patch("rag.ingestion.pipeline.Embedder", FakeEmbedder) as patched:
            self.assertEqual(save_document(title="D", source="s", url="", text="Body text.").status, "created")
            self.assertIs(patched, FakeEmbedder)


class GuessSourceTests(TestCase):
    def test_known_agencies(self):
        self.assertEqual(guess_source("https://www.weather.gov/safety/flood"), "NWS")
        self.assertEqual(guess_source("https://www.ready.gov/kit"), "Ready.gov")
        self.assertEqual(guess_source("https://www.fema.gov/x"), "FEMA")
        self.assertEqual(guess_source("https://www.fcc.gov/emergency"), "FCC")
        self.assertEqual(guess_source("https://www.noaa.gov/"), "NOAA")

    def test_unknown_site_uses_hostname_and_lookalikes_do_not_match(self):
        self.assertEqual(guess_source("https://www.example.org/page"), "example.org")
        self.assertEqual(guess_source("https://notweather.gov.evil.com/"), "notweather.gov.evil.com")


class FileUploadIngestorTests(TestCase):
    def setUp(self):
        self.embedder = FakeEmbedder()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, content):
        path = Path(self.tmp.name) / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_html_file_is_cleaned_chunked_and_embedded(self):
        path = self.write("ready-kit.html", KIT_HTML)
        result = FileUploadIngestor(path, source="Ready.gov", url="https://www.ready.gov/kit",
                                    embedder=self.embedder).ingest()
        doc = result.document
        self.assertEqual((doc.title, doc.source, doc.url), ("Build A Kit", "Ready.gov", "https://www.ready.gov/kit"))
        self.assertNotIn("Home", doc.text)
        self.assertNotIn("Copyright", doc.text)
        self.assertEqual([c.heading for c in doc.chunks.all()], ["Basic Supplies", "Maintaining Your Kit"])
        self.assertTrue(doc.chunks.first().text.startswith("Build A Kit > Basic Supplies:"))

    def test_source_defaults_to_upload_without_a_url(self):
        result = FileUploadIngestor(self.write("kit.html", KIT_HTML), embedder=self.embedder).ingest()
        self.assertEqual(result.document.source, "upload")
        self.assertEqual(result.document.url, "")

    def test_source_is_guessed_from_the_url(self):
        result = FileUploadIngestor(self.write("kit.html", KIT_HTML), url="https://www.ready.gov/kit",
                                    embedder=self.embedder).ingest()
        self.assertEqual(result.document.source, "Ready.gov")

    def test_text_and_markdown_files(self):
        txt = FileUploadIngestor(self.write("flood-notes.txt", "Move to higher ground right away."),
                                 embedder=self.embedder).ingest()
        self.assertEqual(txt.document.title, "Flood Notes")
        md = FileUploadIngestor(self.write("plan.md", "## Meet\n\nPick a meeting place."),
                                title="Family Plan", embedder=self.embedder).ingest()
        self.assertEqual(md.document.title, "Family Plan")
        self.assertEqual(md.document.chunks.get().heading, "Meet")

    def test_explicit_title_overrides_the_page_title(self):
        result = FileUploadIngestor(self.write("kit.html", KIT_HTML), title="My Kit", embedder=self.embedder).ingest()
        self.assertEqual(result.document.title, "My Kit")

    def test_file_like_object_works_like_a_web_upload(self):
        upload = SimpleUploadedFile("ready-kit.html", KIT_HTML.encode("utf-8"), content_type="text/html")
        result = FileUploadIngestor(upload, embedder=self.embedder).ingest()
        self.assertEqual(result.document.title, "Build A Kit")

    def test_utf8_bom_and_accents_are_handled(self):
        path = Path(self.tmp.name) / "es.txt"
        path.write_bytes("\ufeffTenga agua y comida para tres días.".encode("utf-8"))
        result = FileUploadIngestor(path, embedder=self.embedder).ingest()
        self.assertEqual(result.document.text, "Tenga agua y comida para tres días.")

    def test_unsupported_file_type_is_rejected(self):
        with self.assertRaises(IngestError):
            FileUploadIngestor(self.write("scan.pdf", "x"), embedder=self.embedder).ingest()
        self.assertEqual(Document.objects.count(), 0)

    def test_html_with_no_content_is_rejected(self):
        path = self.write("empty.html", "<html><body><nav>Menu</nav></body></html>")
        with self.assertRaises(IngestError):
            FileUploadIngestor(path, embedder=self.embedder).ingest()
        self.assertEqual(Document.objects.count(), 0)

    def test_missing_file_raises_oserror(self):
        with self.assertRaises(OSError):
            FileUploadIngestor(Path(self.tmp.name) / "nope.html", embedder=self.embedder).ingest()

    def test_ingesting_the_same_file_twice_is_a_no_op(self):
        path = self.write("kit.html", KIT_HTML)
        FileUploadIngestor(path, embedder=self.embedder).ingest()
        again = FileUploadIngestor(path, embedder=self.embedder).ingest()
        self.assertEqual(again.status, "unchanged")
        self.assertEqual(Document.objects.count(), 1)


class UrlIngestorTests(TestCase):
    def setUp(self):
        self.embedder = FakeEmbedder()
        self.fetched = []

    def fetch(self, url):
        self.fetched.append(url)
        return KIT_HTML

    def test_downloads_cleans_and_saves(self):
        result = UrlIngestor("https://www.weather.gov/safety/flood", embedder=self.embedder, fetch=self.fetch).ingest()
        doc = result.document
        self.assertEqual(self.fetched, ["https://www.weather.gov/safety/flood"])
        self.assertEqual((doc.title, doc.source, doc.url), ("Build A Kit", "NWS", "https://www.weather.gov/safety/flood"))
        self.assertEqual(doc.chunks.count(), 2)

    def test_title_and_source_can_be_overridden(self):
        result = UrlIngestor("https://www.weather.gov/safety/flood", title="Flood Safety", source="NOAA",
                             embedder=self.embedder, fetch=self.fetch).ingest()
        self.assertEqual((result.document.title, result.document.source), ("Flood Safety", "NOAA"))

    def test_non_web_addresses_are_rejected_before_downloading(self):
        for bad in ("file:///etc/passwd", "ftp://example.gov/x", "weather.gov/safety"):
            with self.assertRaises(IngestError):
                UrlIngestor(bad, embedder=self.embedder, fetch=self.fetch).ingest()
        self.assertEqual(self.fetched, [])

    def test_re_ingesting_an_unchanged_page_is_skipped(self):
        UrlIngestor("https://www.weather.gov/a", embedder=self.embedder, fetch=self.fetch).ingest()
        again = UrlIngestor("https://www.weather.gov/a", embedder=self.embedder, fetch=self.fetch).ingest()
        self.assertEqual(again.status, "unchanged")

    def test_page_that_changed_is_updated(self):
        UrlIngestor("https://www.weather.gov/a", embedder=self.embedder, fetch=self.fetch).ingest()
        changed = KIT_HTML.replace("one gallon", "two gallons")
        again = UrlIngestor("https://www.weather.gov/a", embedder=self.embedder, fetch=lambda url: changed).ingest()
        self.assertEqual(again.status, "updated")
        self.assertIn("two gallons", Document.objects.get().text)


class HttpGetTests(TestCase):
    def response(self, status=200, content=b"<html>ok</html>", content_type="text/html; charset=utf-8"):
        return mock.Mock(status_code=status, ok=status < 400, content=content,
                         headers={"Content-Type": content_type})

    def test_returns_decoded_html_and_sends_a_user_agent(self):
        with mock.patch("rag.ingestion.ingestors.requests.get", return_value=self.response()) as get:
            self.assertEqual(_http_get("https://www.weather.gov/x"), "<html>ok</html>")
        self.assertIn("User-Agent", get.call_args.kwargs["headers"])
        self.assertIn("timeout", get.call_args.kwargs)

    def test_403_explains_to_use_file_upload(self):
        with mock.patch("rag.ingestion.ingestors.requests.get", return_value=self.response(status=403)):
            with self.assertRaisesMessage(IngestError, "ingest file"):
                _http_get("https://www.ready.gov/kit")

    def test_other_http_errors_are_reported(self):
        with mock.patch("rag.ingestion.ingestors.requests.get", return_value=self.response(status=404)):
            with self.assertRaisesMessage(IngestError, "404"):
                _http_get("https://www.weather.gov/missing")

    def test_network_errors_become_ingest_errors(self):
        with mock.patch("rag.ingestion.ingestors.requests.get", side_effect=requests.ConnectionError("down")):
            with self.assertRaises(IngestError):
                _http_get("https://www.weather.gov/x")

    def test_non_text_content_is_rejected(self):
        with mock.patch("rag.ingestion.ingestors.requests.get",
                        return_value=self.response(content_type="application/pdf")):
            with self.assertRaises(IngestError):
                _http_get("https://www.weather.gov/x.pdf")


@mock.patch("rag.ingestion.pipeline.Embedder", FakeEmbedder)
class IngestCommandTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.kit = Path(self.tmp.name) / "ready-kit.html"
        self.kit.write_text(KIT_HTML, encoding="utf-8")

    def run_command(self, *args):
        out, err = StringIO(), StringIO()
        call_command("ingest", *args, stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def test_file_method(self):
        out, _ = self.run_command("file", str(self.kit), "--source", "Ready.gov", "--url", "https://www.ready.gov/kit")
        self.assertIn("created: Build A Kit (2 chunks)", out)
        doc = Document.objects.get()
        self.assertEqual((doc.source, doc.url), ("Ready.gov", "https://www.ready.gov/kit"))

    def test_url_method(self):
        with mock.patch("rag.ingestion.ingestors._http_get", return_value=KIT_HTML):
            out, _ = self.run_command("url", "https://www.weather.gov/safety/flood")
        self.assertIn("created:", out)
        self.assertEqual(Document.objects.get().source, "NWS")

    def test_running_twice_reports_unchanged_and_never_wipes_other_documents(self):
        Document.objects.create(title="Existing", source="FEMA", text="keep me")
        self.run_command("file", str(self.kit))
        out, _ = self.run_command("file", str(self.kit))
        self.assertIn("unchanged: Build A Kit", out)
        self.assertEqual(Document.objects.count(), 2)

    def test_several_files_with_one_failure_ingests_the_rest_then_errors(self):
        missing = str(Path(self.tmp.name) / "missing.html")
        err = StringIO()
        with self.assertRaisesMessage(CommandError, "1 of 2 failed"):
            call_command("ingest", "file", missing, str(self.kit), stdout=StringIO(), stderr=err)
        self.assertIn("FAILED", err.getvalue())
        self.assertEqual(Document.objects.count(), 1)

    def test_title_with_several_items_is_refused(self):
        with self.assertRaises(CommandError):
            self.run_command("file", str(self.kit), str(self.kit), "--title", "X")

    def test_a_method_is_required(self):
        with self.assertRaises(CommandError):
            self.run_command()
