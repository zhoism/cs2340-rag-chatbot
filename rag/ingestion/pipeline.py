"""#6: the shared last step of every ingestion method.

save_document() takes cleaned text and does the rest:
    content_hash dedupe -> chunk (#7) -> embed -> save Document + Chunks.

Both ingestors (file upload, URL) call it, so they behave identically once they
have clean text. Embedding happens here, so a document is searchable the moment
it is ingested.

Re-ingesting the same source is safe:
  * same url (or, with no url, same text hash) and nothing changed -> skipped
  * text changed -> the existing Document is updated and its chunks rebuilt
Embeddings are computed *before* anything is written, so if the embedder fails
the old document and chunks are left untouched.
"""

import hashlib
from dataclasses import dataclass

from django.db import transaction

from rag.embedder import Embedder
from rag.models import Chunk, Document

from .chunker import chunk_document

TITLE_MAX = 300   # Document.title
SOURCE_MAX = 100  # Document.source
URL_MAX = 200     # URLField default max_length


class IngestError(ValueError):
    """Something went wrong ingesting a source; the message is safe to show to a person."""


@dataclass
class IngestResult:
    document: Document
    status: str       # "created", "updated" or "unchanged"
    chunk_count: int


def content_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _find_existing(url, digest):
    """The Document this text belongs to: same url first, otherwise identical text."""
    if url:
        found = Document.objects.filter(url=url).first()
        if found:
            return found
    return Document.objects.filter(content_hash=digest).first()


def save_document(*, title, source, url, text, embedder=None):
    """Save cleaned `text` as a Document with embedded Chunks. Returns an IngestResult."""
    text = text.strip()
    if not text:
        raise IngestError("No text could be extracted from this source.")
    title = (title or "").strip()[:TITLE_MAX] or url
    if not title:
        raise IngestError("A title is required (none found in the source).")
    source = (source or "").strip()[:SOURCE_MAX]
    url = (url or "").strip()
    if len(url) > URL_MAX:
        raise IngestError(f"URL is longer than {URL_MAX} characters.")

    digest = content_hash(text)
    existing = _find_existing(url, digest)
    if existing and not url:
        url = existing.url  # same text uploaded without a url: keep the citation link
    if (existing and existing.content_hash == digest and existing.title == title
            and existing.source == source and existing.url == url and existing.chunks.exists()):
        return IngestResult(existing, "unchanged", existing.chunks.count())

    pieces = list(chunk_document(title, text))
    if not pieces:
        raise IngestError("The text produced no chunks.")
    vectors = list((embedder or Embedder()).embed_documents([passage for _, passage in pieces]))
    if len(vectors) != len(pieces):
        raise IngestError(f"Embedding count mismatch: {len(vectors)} vectors for {len(pieces)} chunks.")

    with transaction.atomic():
        if existing:
            document, status = existing, "updated"
            document.title, document.source, document.url = title, source, url
            document.text, document.content_hash = text, digest
            document.save()
            document.chunks.all().delete()
        else:
            document, status = Document.objects.create(
                title=title, source=source, url=url, text=text, content_hash=digest), "created"
        Chunk.objects.bulk_create([
            Chunk(document=document, order=order, heading=heading, text=passage, embedding=vector)
            for order, ((heading, passage), vector) in enumerate(zip(pieces, vectors))
        ])
    return IngestResult(document, status, len(pieces))
