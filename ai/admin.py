from django.contrib import admin

from .models import Explanation


@admin.register(Explanation)
class ExplanationAdmin(admin.ModelAdmin):
    list_display = ("kind", "cache_key", "model", "created_at")
    list_filter = ("kind",)
    search_fields = ("question", "answer")
