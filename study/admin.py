from django.contrib import admin

from .models import (Card, DaySession, Exercise, ExerciseChoice, GrammarExample, GrammarPoint, GrammarSourceEntry,
                     ReadingPassage, ReviewEvent, StudySettings)


class ExampleInline(admin.TabularInline):
    model = GrammarExample
    extra = 1


@admin.register(GrammarPoint)
class GrammarPointAdmin(admin.ModelAdmin):
    list_display = ("pattern", "meaning_en", "order", "explanation_source", "prepared")
    search_fields = ("pattern", "key", "meaning_en")
    list_filter = ("explanation_source",)
    inlines = [ExampleInline]
    raw_id_fields = ("contrast_with",)

    @admin.display(boolean=True)
    def prepared(self, obj):
        return obj.is_prepared


@admin.register(GrammarSourceEntry)
class GrammarSourceEntryAdmin(admin.ModelAdmin):
    list_display = ("raw_pattern", "raw_meaning", "source", "location")
    list_filter = ("source",)
    search_fields = ("raw_pattern", "raw_meaning")
    filter_horizontal = ("points",)


class ChoiceInline(admin.TabularInline):
    model = ExerciseChoice
    extra = 4


@admin.register(Exercise)
class ExerciseAdmin(admin.ModelAdmin):
    list_display = ("slug", "kind", "grammar_point", "vocabulary", "passage", "status", "provenance")
    list_filter = ("kind", "status", "provenance")
    search_fields = ("slug", "prompt")
    raw_id_fields = ("grammar_point", "vocabulary", "passage")
    inlines = [ChoiceInline]


@admin.register(ReadingPassage)
class ReadingPassageAdmin(admin.ModelAdmin):
    list_display = ("title", "kind", "difficulty", "provenance")
    search_fields = ("title", "text_ja")


@admin.register(Card)
class CardAdmin(admin.ModelAdmin):
    list_display = ("__str__", "kind", "due_at", "interval_days", "reps", "lapses", "mistake_open")
    list_filter = ("kind", "mistake_open")
    raw_id_fields = ("grammar_point", "vocabulary", "exercise")


@admin.register(ReviewEvent)
class ReviewEventAdmin(admin.ModelAdmin):
    list_display = ("card", "at", "rating", "correct", "hinted", "timed", "topic", "qtype")
    list_filter = ("topic", "qtype", "rating", "hinted", "timed")
    raw_id_fields = ("card", "session", "choice")


admin.site.register(DaySession)
admin.site.register(StudySettings)
