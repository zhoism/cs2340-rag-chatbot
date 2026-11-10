import logging

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .ingestion.ingestors import FileUploadIngestor, UrlIngestor
from .ingestion.pipeline import IngestError
from .knowledge_base import reload_knowledge_base
from .models import Chunk, Document

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024


@staff_member_required
def knowledge_base(request):
    documents = Document.objects.annotate(
        chunk_count=Count("chunks")
    )

    context = {
        "documents": documents,
        "document_count": documents.count(),
        "chunk_count": Chunk.objects.count(),
    }

    return render(request, "rag/knowledge_base.html", context)

@staff_member_required
@require_POST
def clear_knowledge_base(request):
    deleted_count = Chunk.objects.count()
    Chunk.objects.all().delete()

    messages.success(
        request,
        f"Knowledge base cleared. Removed {deleted_count} chunks."
    )

    return redirect("rag:knowledge_base")

@staff_member_required
@require_POST
def delete_knowledge_base(request):
    confirmation = request.POST.get("confirmation", "")

    if confirmation != "DELETE ALL":
        messages.error(request, "Deletion cancelled. Incorrect confirmation.")
        return redirect("rag:knowledge_base")

    document_count = Document.objects.count()
    chunk_count = Chunk.objects.count()

    Document.objects.all().delete()

    messages.success(
        request,
        f"Deleted {document_count} documents and {chunk_count} chunks."
    )

    return redirect("rag:knowledge_base")

@staff_member_required
@require_POST
def reload_knowledge_base_view(request):
    try:
        chunk_count = reload_knowledge_base()
    except Exception:
        logger.exception("Knowledge base reload failed")
        messages.error(
            request,
            "Knowledge base reload failed. Existing chunks were preserved."
        )
    else:
        messages.success(
            request,
            f"Knowledge base reloaded successfully. Created {chunk_count} chunks."
        )

    return redirect("rag:knowledge_base")


def _report_ingest(request, ingest):
    """Run one ingestion and turn the result (or failure) into a message on the page."""
    try:
        result = ingest()
    except IngestError as exc:
        messages.error(request, f"Ingestion failed: {exc}")
    except Exception:
        logger.exception("Ingestion failed")
        messages.error(request, "Ingestion failed unexpectedly. Existing documents were not changed.")
    else:
        messages.success(request, f"{result.status.capitalize()}: {result.document.title} ({result.chunk_count} chunks).")
    return redirect("rag:knowledge_base")


@staff_member_required
@require_POST
def ingest_file(request):
    upload = request.FILES.get("file")
    if upload is None:
        messages.error(request, "Choose a file to upload.")
        return redirect("rag:knowledge_base")
    if upload.size > MAX_UPLOAD_BYTES:
        messages.error(request, "File is larger than 5 MB.")
        return redirect("rag:knowledge_base")
    ingestor = FileUploadIngestor(upload, filename=upload.name, source=request.POST.get("source") or None,
                                  url=request.POST.get("url", "").strip())
    return _report_ingest(request, ingestor.ingest)


@staff_member_required
@require_POST
def ingest_url(request):
    url = request.POST.get("url", "").strip()
    if not url:
        messages.error(request, "Enter a web address.")
        return redirect("rag:knowledge_base")
    return _report_ingest(request, UrlIngestor(url).ingest)
