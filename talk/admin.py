from django.contrib import admin

from .models import Conversation, Turn


class TurnInline(admin.TabularInline):
    model = Turn
    extra = 0


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("started_at", "mode", "level", "topic", "estimated_level")
    inlines = [TurnInline]
