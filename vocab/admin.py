from django.contrib import admin

from .models import ImportBatch, ReviewLog, ReviewState, SavedWord, Tag, Vocabulary


@admin.register(Vocabulary)
class VocabularyAdmin(admin.ModelAdmin):
    list_display = ("word", "reading", "level", "meaning_en", "bunpro_verified", "updated_at")
    list_filter = ("level", "tags", "bunpro_verified")
    search_fields = ("word", "reading", "meaning_en")
    filter_horizontal = ("tags",)
    readonly_fields = ("uid", "created_at", "updated_at", "import_batch")


@admin.register(ReviewState)
class ReviewStateAdmin(admin.ModelAdmin):
    list_display = ("vocabulary", "due_at", "interval_days", "ease", "repetitions", "lapses", "last_rating")
    list_filter = ("last_rating",)
    search_fields = ("vocabulary__word", "vocabulary__reading")
    raw_id_fields = ("vocabulary",)


@admin.register(ReviewLog)
class ReviewLogAdmin(admin.ModelAdmin):
    list_display = ("vocabulary", "rating", "reviewed_at", "interval_before", "interval_after", "was_new")
    list_filter = ("rating", "was_new")
    raw_id_fields = ("vocabulary", "session")


@admin.register(ImportBatch)
class ImportBatchAdmin(admin.ModelAdmin):
    list_display = ("original_filename", "status", "created_at", "created_count", "updated_count", "error_count")
    list_filter = ("status",)
    readonly_fields = ("raw_text", "mapping", "created_at", "applied_at")


admin.site.register(Tag)
admin.site.register(SavedWord)
