from django.contrib import admin

from .models import LearnerPreference, StudySession


@admin.register(StudySession)
class StudySessionAdmin(admin.ModelAdmin):
    list_display = ("pk", "kind", "level", "started_at", "ended_at", "items_count", "correct_count")
    list_filter = ("kind", "level")


admin.site.register(LearnerPreference)
