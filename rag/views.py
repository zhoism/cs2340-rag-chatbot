import logging

from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count
from django.shortcuts import render
from django.contrib import messages
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from .knowledge_base import reload_knowledge_base

from .models import Document, Chunk

logger = logging.getLogger(__name__)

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