"""DEV ONLY: replace all documents with the development dataset (rag/dataset.py).

Uses the real ingestion pipeline (#6/#7). Unlike `ingest`, it deletes every existing document first.

usage:
    python manage.py seed_dev
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from rag.dataset import get_dataset_sources
from rag.embedder import Embedder
from rag.ingestion.ingestors import UrlIngestor
from rag.ingestion.pipeline import IngestError
from rag.models import Document


class Command(BaseCommand):
    help = "DEV ONLY: replace all documents with the development dataset."

    def handle(self, *args, **options):
        embedder = Embedder()
        try:
            with transaction.atomic():
                Document.objects.all().delete()
                for source in get_dataset_sources():
                    result = UrlIngestor(source["url"], source=source["source"], title=source["title"],
                                         embedder=embedder).ingest()
                    self.stdout.write(f"{result.document.title}: {result.chunk_count} chunks")
        except IngestError as exc:
            raise CommandError(f"{exc} (no documents were changed)") from exc
