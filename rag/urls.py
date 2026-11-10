from django.urls import path
from . import views

app_name = "rag"

urlpatterns = [
    path("knowledge-base/", views.knowledge_base, name="knowledge_base"),
    path("knowledge-base/clear/", views.clear_knowledge_base, name="clear_knowledge_base"),
    path("knowledge-base/delete/", views.delete_knowledge_base, name="delete_knowledge_base"),
    path("knowledge-base/reload/", views.reload_knowledge_base_view, name="reload_knowledge_base"),
    path("knowledge-base/ingest/file/", views.ingest_file, name="ingest_file"),
    path("knowledge-base/ingest/url/", views.ingest_url, name="ingest_url"),
]
