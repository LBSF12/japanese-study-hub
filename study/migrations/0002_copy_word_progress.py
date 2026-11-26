"""Copy earlier flashcard progress (vocab.ReviewState / ReviewLog) into the shared queue.

The old rows are left in place, so nothing is lost and this can be checked against them.
"""

from django.db import migrations
from django.utils import timezone


def copy_progress(apps, schema_editor):
    ReviewState = apps.get_model("vocab", "ReviewState")
    ReviewLog = apps.get_model("vocab", "ReviewLog")
    Card = apps.get_model("study", "Card")
    ReviewEvent = apps.get_model("study", "ReviewEvent")
    for state in ReviewState.objects.all():
        if Card.objects.filter(kind="vocab", vocabulary_id=state.vocabulary_id).exists():
            continue
        logs = list(ReviewLog.objects.filter(vocabulary_id=state.vocabulary_id).order_by("reviewed_at"))
        success_days = sorted({timezone.localdate(l.reviewed_at).isoformat() for l in logs if l.rating != "again"})
        open_mistake = bool(state.last_lapse_at) and (
            not state.mistake_resolved_at or state.last_lapse_at > state.mistake_resolved_at)
        card = Card.objects.create(
            kind="vocab", vocabulary_id=state.vocabulary_id, ease=state.ease, interval_days=state.interval_days,
            reps=state.repetitions, lapses=state.lapses, due_at=state.due_at,
            introduced_at=logs[0].reviewed_at if logs else state.due_at, last_reviewed_at=state.last_reviewed_at,
            last_rating=state.last_rating, last_lapse_at=state.last_lapse_at, mistake_open=open_mistake,
            success_days=success_days)
        for log in logs:
            ReviewEvent.objects.create(card=card, at=log.reviewed_at, rating=log.rating, correct=None, hinted=False,
                                       timed=False, topic="vocab", qtype="recall")


class Migration(migrations.Migration):
    dependencies = [("study", "0001_initial"), ("vocab", "0002_vocabulary_kanji_note")]
    operations = [migrations.RunPython(copy_progress, migrations.RunPython.noop)]
