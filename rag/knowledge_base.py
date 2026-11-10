from django.db import transaction

from .embedder import Embedder
from .models import Chunk, Document
from .ingestion.chunker import chunk_document


def reload_knowledge_base():
    """Rebuild searchable chunks from the text of existing documents."""
    documents = list(Document.objects.all())

    if not documents:
        return 0

    embedder = Embedder()
    new_chunks = []

    for document in documents:
        pieces = list(chunk_document(document.title, document.text))
        passages = [text for _, text in pieces]

        if not passages:
            raise ValueError(f"Document has no text: {document.title}")

        vectors = list(embedder.embed_documents(passages))

        if len(vectors) != len(passages):
            raise ValueError(f"Embedding count mismatch: {document.title}")

        for order, ((heading, passage), vector) in enumerate(zip(pieces, vectors)):
            new_chunks.append(
                Chunk(
                    document=document,
                    order=order,
                    heading=heading,
                    text=passage,
                    embedding=vector,
                )
            )

    with transaction.atomic():
        Chunk.objects.all().delete()
        Chunk.objects.bulk_create(new_chunks)

    return len(new_chunks)
