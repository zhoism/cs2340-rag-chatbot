"""DEV ONLY: load a few NWS safety pages so #2/#3 can be tested before real ingestion (#6/#7) exists.

Throwaway: the parsing and chunking here are deliberately crude and will be replaced by Dani's pipeline.

usage:
    python manage.py seed_dev
"""
import urllib.request
from html.parser import HTMLParser

from django.core.management.base import BaseCommand
from django.db import transaction

from rag.embedder import Embedder
from rag.models import Document
from rag.dataset import get_dataset_sources

MAX_WORDS = 350


class NWSPage(HTMLParser):
    """Collects the title and (heading, [blocks]) sections from a weather.gov page's cms-content div."""

    BLOCKS = {"p", "li", "h2", "h3", "h4"}

    def __init__(self):
        super().__init__()
        self.title, self.sections = "", [["", []]]
        self._depth = 0  # div nesting depth inside cms-content; 0 = outside
        self._tag, self._buf, self._in_title = None, [], False

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag == "div":
            if self._depth:
                self._depth += 1
            elif "cms-content" in (dict(attrs).get("class") or ""):
                self._depth = 1
        if self._depth and tag in self.BLOCKS and self._tag is None:
            self._tag, self._buf = tag, []

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == self._tag:
            text = " ".join("".join(self._buf).split())
            if text:
                if tag.startswith("h"):
                    self.sections.append([text, []])
                else:
                    self.sections[-1][1].append(("- " if tag == "li" else "") + text)
            self._tag = None
        if tag == "div" and self._depth:
            self._depth -= 1

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._tag:
            self._buf.append(data)


def chunk_sections(title, sections):
    """Yield (heading, text) chunks of up to MAX_WORDS words, each prefixed with a 'Title > Heading' breadcrumb."""
    for heading, blocks in sections:
        current, words = [], 0
        for block in blocks:
            n = len(block.split())
            if current and words + n > MAX_WORDS:
                yield heading, current
                current, words = [], 0
            current.append(block)
            words += n
        if current:
            yield heading, current


class Command(BaseCommand):
    help = "DEV ONLY: replace all documents with a few NWS safety pages."

    def handle(self, *args, **options):
        sources = get_dataset_sources()

        for source in sources:
            if not source["url"].startswith("https://www.weather.gov/"):
                raise ValueError(
                    f"Unsupported source for development ingestion: {source['url']}"
                )

        embedder = Embedder()

        with transaction.atomic():
            Document.objects.all().delete()

            for source in sources:
                url = source["url"]

                request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                page = NWSPage()
                page.feed(urllib.request.urlopen(request, timeout=30).read().decode("utf-8", "replace"))
                title = page.title.split("|")[0].strip() or url
                pieces = [(h, f"{title} > {h}: " + "\n".join(b) if h else f"{title}: " + "\n".join(b))
                          for h, b in chunk_sections(title, page.sections)]
                if not pieces:
                    raise ValueError(f"No content extracted from {url}")
                doc = Document.objects.create(
                    title=source["title"],
                    source=source["source"],
                    url=url,
                    text="\n\n".join(text for _, text in pieces),
                )
                vectors = embedder.embed_documents([text for _, text in pieces])
                if len(vectors) != len(pieces):
                    raise ValueError(f"Embedding count mismatch: {url}")
                for order, ((heading, text), vector) in enumerate(zip(pieces, vectors)):
                    doc.chunks.create(order=order, heading=heading, text=text, embedding=vector)
                self.stdout.write(f"{title}: {len(pieces)} chunks")
