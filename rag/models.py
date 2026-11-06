from django.db import models


class Document(models.Model):
    """One ingested source (a web page or an uploaded file)."""

    title = models.CharField(max_length=300)
    source = models.CharField(max_length=100)  # "Ready.gov", "FEMA", "NWS", "upload"
    url = models.URLField(blank=True)  # blank for uploads
    text = models.TextField()  # cleaned full text: the source of truth
    content_hash = models.CharField(max_length=64, blank=True)

    def __str__(self):
        return self.title


class Chunk(models.Model):
    """One passage of a Document; the unit we retrieve and cite. Rebuildable from Document.text."""

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="chunks")
    order = models.PositiveIntegerField()
    heading = models.CharField(max_length=300, blank=True)
    text = models.TextField()  # starts with the "Title > Heading" breadcrumb
    embedding = models.JSONField()  # list[float], 384 dims

    class Meta:
        ordering = ["document_id", "order"]

    def __str__(self):
        return f"{self.document.title} #{self.order}"
