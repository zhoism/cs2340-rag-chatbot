from django.contrib import admin, messages

from .models import Document


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "source", "url")
    search_fields = ("title", "source", "url")
    list_filter = ("source",)
    fieldsets = (
        (None, {
            "fields": ("title", "source", "url", "text", "content_hash"),
            "description": (
                "Saving does not fetch URLs or generate embeddings. Run Reload "
                "on the knowledge-base management page after adding or editing "
                "documents. Existing searchable passages remain unchanged until Reload."
            ),
        }),
    )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        self.message_user(
            request,
            "Document saved. Run knowledge-base Reload to update searchable passages.",
            level=messages.WARNING,
        )
