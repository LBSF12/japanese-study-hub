"""Scheduling and grading for the shared review queue.

Uses the same reduced SM-2 rules as before (vocab/scheduling.py), with two changes:
* "Again" makes the item due again the next day (the session itself re-shows it
  after a few other questions), and opens it in the Mistakes list.
* A mistake is closed only by a successful recall on a later day.
"""

from datetime import timedelta

from django.utils import timezone

from vocab import scheduling

from .models import Card, ReviewEvent

AGAIN_NEXT_DAY = timedelta(hours=20)


def get_card(kind, obj):
    field = {"grammar": "grammar_point", "vocab": "vocabulary", "exercise": "exercise"}[kind]
    card, _ = Card.objects.get_or_create(kind=kind, **{field: obj})
    return card


def record(card, rating, *, session=None, correct=None, hinted=False, timed=False, choice=None, now=None):
    """Apply a rating to a card, log the event, and return the event."""
    now = now or timezone.now()
    if rating not in scheduling.RATINGS:
        raise ValueError(rating)
    outcome = scheduling.compute(card.ease, card.interval_days, card.reps, card.lapses, rating)
    card.ease, card.interval_days, card.reps, card.lapses = (outcome.ease, outcome.interval_days, outcome.repetitions,
                                                             outcome.lapses)
    card.last_reviewed_at, card.last_rating = now, rating
    today = timezone.localdate(now).isoformat()
    if rating == "again":
        card.due_at = now + AGAIN_NEXT_DAY
        card.last_lapse_at = now
        card.mistake_open = True
    else:
        card.due_at = now + outcome.due_delta
        if today not in card.success_days:
            card.success_days = sorted(card.success_days + [today])
        if card.mistake_open and card.last_lapse_at and timezone.localdate(card.last_lapse_at) < timezone.localdate(now):
            card.mistake_open = False
    card.save()
    qtype = card.exercise.kind if card.kind == "exercise" and card.exercise else "recall"
    return ReviewEvent.objects.create(card=card, session=session, at=now, rating=rating, correct=correct,
                                      hinted=hinted, timed=timed, topic=card.topic, qtype=qtype, choice=choice)


def rating_for_answer(correct, hinted):
    """Automatic rating for questions: wrong → again; aided success → hard; otherwise the learner chooses."""
    if not correct:
        return "again"
    return "hard" if hinted else None
