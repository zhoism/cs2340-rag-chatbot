from django.db import transaction

from .embedder import Embedder
from .models import Document, Chunk


MAX_WORDS = 350


def split_text(text):
    """Temporarily split document text into passages of up to 350 words."""
    words = text.split()

    for start in range(0, len(words), MAX_WORDS):
        yield " ".join(words[start:start + MAX_WORDS])


def reload_knowledge_base():
    """Rebuild searchable chunks from the text of existing documents."""
    documents = list(Document.objects.all())

    if not documents:
        return 0

    embedder = Embedder()
    new_chunks = []

    for document in documents:
        passages = list(split_text(document.text))

        if not passages:
            raise ValueError(f"Document has no text: {document.title}")

        vectors = list(embedder.embed_documents(passages))

        if len(vectors) != len(passages):
            raise ValueError(f"Embedding count mismatch: {document.title}")

        for order, (passage, vector) in enumerate(zip(passages, vectors)):
            new_chunks.append(
                Chunk(
                    document=document,
                    order=order,
                    heading="",
                    text=passage,
                    embedding=vector,
                )
            )

    with transaction.atomic():
        Chunk.objects.all().delete()
        Chunk.objects.bulk_create(new_chunks)

    return len(new_chunks)