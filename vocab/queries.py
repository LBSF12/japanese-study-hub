"""Vocabulary filtering shared by the word list and the Anki export."""

from django.db.models import Q
from django.utils import timezone

from .models import Vocabulary


def filter_vocab(qs=None, *, q="", level="", tag=None, saved=False, status="", now=None):
    qs = Vocabulary.objects.all() if qs is None else qs
    now = now or timezone.now()
    if q:
        qs = qs.filter(Q(word__icontains=q) | Q(reading__icontains=q) | Q(meaning_en__icontains=q))
    if level:
        qs = qs.filter(level=level)
    if tag:
        qs = qs.filter(tags=tag)
    if saved:
        qs = qs.filter(saved__isnull=False)
    # Study status comes from the shared review cards (study app).
    if status == "new":
        qs = qs.exclude(cards__reps__gt=0)
    elif status == "due":
        qs = qs.filter(cards__reps__gt=0, cards__due_at__lte=now)
    elif status == "learning":
        qs = qs.filter(cards__reps__gt=0)
    elif status == "mistakes":
        qs = qs.filter(cards__mistake_open=True)
    return qs.distinct()


def filter_mark(qs, mark):
    """mark: '' any, 'todo' = not marked known, 'unknown', 'known', 'unmarked'."""
    if mark == "todo":
        return qs.exclude(mark__known=True)
    if mark == "unknown":
        return qs.filter(mark__known=False)
    if mark == "known":
        return qs.filter(mark__known=True)
    if mark == "unmarked":
        return qs.filter(mark__isnull=True)
    return qs
