"""Ingest sources into the knowledge base (#6). Unlike seed_dev, this never wipes existing documents.

usage:
    # method 1: file upload (Ready.gov / fema.gov: save the page in your browser first, "HTML Only")
    python manage.py ingest file ready-kit.html --source "Ready.gov" --url https://www.ready.gov/kit

    # method 2: URL scraping (weather.gov, fcc.gov, ...)
    python manage.py ingest url https://www.weather.gov/safety/flood

Running it again on the same source is safe: unchanged sources are skipped,
changed ones are updated and re-embedded.
"""

from django.core.management.base import BaseCommand, CommandError

from rag.ingestion.ingestors import FileUploadIngestor, UrlIngestor
from rag.ingestion.pipeline import IngestError


class Command(BaseCommand):
    help = "Ingest files or URLs into the knowledge base (cleans, chunks and embeds them)."

    def add_arguments(self, parser):
        methods = parser.add_subparsers(dest="method", required=True)

        file_parser = methods.add_parser("file", help="ingest saved .html/.htm/.txt/.md files")
        file_parser.add_argument("paths", nargs="+", help="path(s) to the file(s)")
        file_parser.add_argument("--source", help='Document.source, e.g. "Ready.gov" (default: guessed from --url, else "upload")')
        file_parser.add_argument("--url", default="", help="the page's original web address, shown in citations")
        file_parser.add_argument("--title", help="override the title found in the file")

        url_parser = methods.add_parser("url", help="download and ingest web page(s)")
        url_parser.add_argument("urls", nargs="+", help="address(es) to download")
        url_parser.add_argument("--source", help="Document.source (default: guessed from the address)")
        url_parser.add_argument("--title", help="override the page's title")

    def handle(self, *args, **options):
        method = options["method"]
        items = options["paths"] if method == "file" else options["urls"]
        if len(items) > 1 and (options["title"] or options.get("url")):
            raise CommandError("--title and --url can only be used when ingesting a single item.")

        failures = 0
        for item in items:
            try:
                if method == "file":
                    ingestor = FileUploadIngestor(item, source=options["source"],
                                                  url=options["url"], title=options["title"])
                else:
                    ingestor = UrlIngestor(item, source=options["source"], title=options["title"])
                result = ingestor.ingest()
            except (IngestError, OSError) as exc:
                failures += 1
                self.stderr.write(f"FAILED {item}: {exc}")
                continue
            self.stdout.write(f"{result.status}: {result.document.title} ({result.chunk_count} chunks)")

        if failures:
            raise CommandError(f"{failures} of {len(items)} failed.")
