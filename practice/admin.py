from django.contrib import admin, messages

from .models import Answer, Attempt, AudioAsset, Choice, ExamSession, Passage, Question, Section


class SectionInline(admin.TabularInline):
    model = Section
    extra = 0
    fields = ("order", "kind", "title", "default_time_limit_minutes")
    show_change_link = True


@admin.register(ExamSession)
class ExamSessionAdmin(admin.ModelAdmin):
    list_display = ("title", "level", "year", "month", "source_kind")
    list_filter = ("level", "source_kind")
    search_fields = ("title",)
    inlines = [SectionInline]


class PassageInline(admin.StackedInline):
    model = Passage
    extra = 0
    show_change_link = True
    fields = ("order", "title", "source_file", "source_page")


@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):
    list_display = ("title", "exam", "kind", "order", "default_time_limit_minutes", "audio")
    autocomplete_fields = ("audio",)
    list_filter = ("kind", "exam__level")
    inlines = [PassageInline]


@admin.register(Passage)
class PassageAdmin(admin.ModelAdmin):
    list_display = ("__str__", "section", "order", "source_file", "source_page")
    list_filter = ("section__exam",)
    search_fields = ("title", "text_ja")


class ChoiceInline(admin.TabularInline):
    model = Choice
    extra = 4
    fields = ("order", "label", "text", "is_correct")


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    autocomplete_fields = ("audio",)
    list_display = ("number", "group_label", "section", "status", "review_ok", "source_file", "source_page")
    list_filter = ("status", "section__exam", "section__kind")
    search_fields = ("stem", "number")
    list_select_related = ("section__exam",)
    inlines = [ChoiceInline]
    actions = ["mark_reviewed", "mark_draft"]
    fieldsets = (
        (None, {"fields": ("section", "passage", "group_label", "number", "order", "stem", "status")}),
        ("Explanation", {"fields": ("explanation", "explanation_source")}),
        ("Listening", {"fields": ("audio", "audio_start", "audio_end", "timestamps_verified", "transcript",
                                  "transcript_source"),
                       "description": "Times in seconds. Use the timestamp editor on the section page to set them "
                                      "while listening."}),
        ("Source reference", {"fields": ("source_file", "source_page", "answer_key_label", "answer_key_source",
                                         "extraction_note")}),
    )

    @admin.display(boolean=True, description="Ready")
    def review_ok(self, obj):
        return not obj.review_problems()

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        question = form.instance
        problems = question.review_problems()
        if question.status == Question.STATUS_REVIEWED and problems:
            question.status = Question.STATUS_DRAFT
            question.save(update_fields=["status"])
            self.message_user(request, "Kept as draft: " + " ".join(problems), messages.WARNING)

    @admin.action(description="Mark selected as reviewed (shown in practice)")
    def mark_reviewed(self, request, queryset):
        done, skipped = 0, []
        for q in queryset.prefetch_related("choices"):
            problems = q.review_problems()
            if problems:
                skipped.append(f"Q{q.number}: {' '.join(problems)}")
            else:
                q.status = Question.STATUS_REVIEWED
                q.save(update_fields=["status"])
                done += 1
        self.message_user(request, f"{done} marked reviewed.")
        for s in skipped:
            self.message_user(request, "Skipped " + s, messages.WARNING)

    @admin.action(description="Mark selected as draft (hidden from practice)")
    def mark_draft(self, request, queryset):
        n = queryset.update(status=Question.STATUS_DRAFT)
        self.message_user(request, f"{n} marked draft.")


class AnswerInline(admin.TabularInline):
    model = Answer
    extra = 0
    readonly_fields = ("question", "choice", "answered_at", "is_correct", "checked", "explanation_viewed")
    can_delete = False


@admin.register(Attempt)
class AttemptAdmin(admin.ModelAdmin):
    list_display = ("title", "mode", "started_at", "finished_at", "finish_reason", "correct_count", "total_count")
    list_filter = ("mode", "finish_reason")
    readonly_fields = ("uid", "question_ids", "started_at", "deadline_at", "finished_at", "finish_reason",
                       "correct_count", "total_count")
    inlines = [AnswerInline]


@admin.register(AudioAsset)
class AudioAssetAdmin(admin.ModelAdmin):
    list_display = ("title", "level", "year", "month", "root_key", "original_filename", "exam")
    list_filter = ("level", "root_key")
    search_fields = ("title", "original_filename", "relative_path")
    readonly_fields = ("uid", "root_key", "relative_path", "original_filename", "size_bytes", "created_at")
