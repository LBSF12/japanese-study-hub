"""Build study sessions: Today, focused practice, mistakes and timed drills.

Today = due reviews first (open mistakes at the front), one short reading, then a
few new items whose checks come back after several other questions. New items
shrink as the backlog grows. Minutes are rough estimates, shown as such.
"""

import math

from django.db.models import Q
from django.utils import timezone

from core.levels import current_level
from vocab.models import Vocabulary

from .models import Card, DaySession, Exercise, GrammarPoint, ReadingPassage, StudySettings
from .srs import get_card

MINUTES = {"grammar": 0.75, "vocab": 0.4, "exercise": 1.0, "learn_grammar": 3.0, "learn_vocab": 0.5, "reading": 6.0}
CHECK_GAP = 3


def level_q(level, prefix=""):
    """Cards (or rows linking to a card via `prefix`) that belong to one JLPT level."""
    return (Q(**{f"{prefix}grammar_point__level": level}) | Q(**{f"{prefix}vocabulary__level": level})
            | Q(**{f"{prefix}exercise__level": level}))


def seen_cards(level=None):
    """Cards already studied. level=None: the level chosen in the sidebar; level="": every level."""
    qs = Card.objects.filter(last_reviewed_at__isnull=False).exclude(exercise__status="draft")
    level = current_level() if level is None else level
    return qs.filter(level_q(level)) if level else qs


def due_cards(now=None, level=None):
    now = now or timezone.now()
    return (seen_cards(level).filter(due_at__lte=now).select_related("exercise")
            .order_by("-mistake_open", "due_at", "pk"))


def prepared_points(level=None):
    level = level or current_level()
    return [p for p in GrammarPoint.objects.filter(level=level).prefetch_related("examples")
            .exclude(meaning_en="").exclude(formation="") if p.is_prepared]


def _card_minutes(card):
    return MINUTES[card.kind]


def _items_for_cards(cards):
    """Reading questions are grouped into their passage; other cards stay single items."""
    items, passages = [], []
    for card in cards:
        ex = card.exercise
        if card.kind == "exercise" and ex and ex.kind == "reading" and ex.passage_id:
            if ex.passage_id not in passages:
                passages.append(ex.passage_id)
                items.append({"t": "reading", "id": ex.passage_id})
        else:
            items.append({"t": "card", "id": card.id})
    return items


def _interleave(units, gap=CHECK_GAP):
    """units: [(intro_item, [check_items])]. Checks appear `gap` items after their intro."""
    sequence, waiting = [], []
    for intro, checks in units:
        sequence.append(intro)
        for i, check in enumerate(checks):
            waiting.append((len(sequence) + gap + i, check))
        ready = [w for w in waiting if w[0] <= len(sequence)]
        for w in sorted(ready, key=lambda w: w[0]):
            sequence.append(w[1])
            waiting.remove(w)
    sequence.extend(item for _, item in sorted(waiting, key=lambda w: w[0]))
    return sequence


def next_passage(now=None, level=None):
    """A passage never practised, easiest first; otherwise the passage whose questions are most overdue."""
    level = level or current_level()
    practised = set(seen_cards(level).filter(exercise__kind="reading").values_list("exercise__passage_id", flat=True))
    for p in ReadingPassage.objects.filter(level=level, exercises__status="verified").distinct():
        if p.pk not in practised:
            return p
    return None


def plan_today(now=None, settings=None, dry=False):
    """dry=True: preview only (Today page) — creates no cards."""
    now = now or timezone.now()

    def cid(kind, obj):
        return None if dry else get_card(kind, obj).id

    settings = settings or StudySettings.load()
    level = current_level()
    budget = settings.daily_minutes
    notes = []

    due = list(due_cards(now, level))
    n_due = len(due)
    reading = next_passage(now, level) if settings.readings_per_day else None
    due_reading_passages = {c.exercise.passage_id for c in due if c.kind == "exercise" and c.exercise
                            and c.exercise.kind == "reading"}
    reserve = MINUTES["reading"] if (reading or due_reading_passages) else 0

    taken, used = [], 0.0
    for card in due:
        cost = _card_minutes(card)
        if used + cost > max(0, budget - reserve):
            break
        taken.append(card)
        used += cost
    left_over = n_due - len(taken)

    if n_due > settings.backlog_limit:
        factor, why = 0, f"no new items: {n_due} reviews are due (limit {settings.backlog_limit})"
    elif n_due > settings.backlog_limit / 2:
        factor, why = 0.5, f"half the usual new items: {n_due} reviews are due"
    else:
        factor, why = 1, ""
    want_g = math.floor(settings.new_grammar_per_day * factor)
    want_v = math.floor(settings.new_vocab_per_day * factor)
    remaining = budget - reserve - used

    units = []
    new_g = 0
    points = prepared_points(level)
    for point in points:
        if new_g >= want_g:
            break
        card = point.cards.filter(kind="grammar").first()
        if card and card.last_reviewed_at:
            continue
        exercises = list(point.exercises.filter(status="verified").exclude(cards__last_reviewed_at__isnull=False)[:2])
        cost = MINUTES["learn_grammar"] + MINUTES["grammar"] + MINUTES["exercise"] * len(exercises)
        if cost > remaining:
            break
        checks = [{"t": "card", "id": cid("grammar", point)}]
        checks += [{"t": "card", "id": cid("exercise", ex)} for ex in exercises]
        units.append(({"t": "learn_grammar", "id": point.id}, checks))
        remaining -= cost
        new_g += 1

    new_v = 0
    words = (Vocabulary.objects.filter(level=level).exclude(cards__last_reviewed_at__isnull=False)
             .exclude(mark__known=True)  # marked "Know it" on the word grid: not taught again
             .distinct().select_related("mark").prefetch_related("tags"))

    def priority(word):
        # Words I marked "Don't know" first, then words from my exams or my Tango list, then saved words,
        # then the rest. The word list is loaded most-frequent first, so pk order keeps useful words early.
        if hasattr(word, "mark"):
            return (0, word.pk)
        tags = {t.name for t in word.tags.all()}
        mine = any(t.startswith("exam-") for t in tags) or "tango" in tags
        return (1 if mine else 2 if hasattr(word, "saved") else 3, word.pk)

    for word in sorted(words, key=priority):
        if new_v >= want_v:
            break
        ex = word.exercises.filter(status="verified").exclude(cards__last_reviewed_at__isnull=False).first()
        cost = MINUTES["learn_vocab"] + MINUTES["vocab"] + (MINUTES["exercise"] if ex else 0)
        if cost > remaining:
            break
        checks = [{"t": "card", "id": cid("vocab", word)}]
        if ex:
            checks.append({"t": "card", "id": cid("exercise", ex)})
        units.append(({"t": "learn_vocab", "id": word.id}, checks))
        remaining -= cost
        new_v += 1

    # Alternate grammar and word units so checks are spaced out.
    g_units = [u for u in units if u[0]["t"] == "learn_grammar"]
    v_units = [u for u in units if u[0]["t"] == "learn_vocab"]
    mixed = []
    while g_units or v_units:
        if g_units:
            mixed.append(g_units.pop(0))
        mixed.extend(v_units[:4])
        v_units = v_units[4:]

    queue = _items_for_cards(taken)
    if reading and not any(i["t"] == "reading" for i in queue):
        queue.append({"t": "reading", "id": reading.id})
    queue += _interleave(mixed)

    est = used + reserve + sum(MINUTES[u[0]["t"]] for u in mixed)
    notes.append(f"{n_due} review{'s' if n_due != 1 else ''} due; {len(taken)} included.")
    if left_over:
        notes.append(f"{left_over} more due review{'s' if left_over != 1 else ''} wait for the next session "
                     "(they stay due).")
    notes.append(f"New: {new_g} grammar point{'s' if new_g != 1 else ''}, {new_v} word{'s' if new_v != 1 else ''}"
                 + (f" ({why})." if why else "."))
    if not points or (want_g and new_g < want_g):
        notes.append("Fewer new grammar points than planned: no more prepared points, or not enough time.")
    if reading:
        notes.append(f"Reading: {reading.title}.")
    elif not due_reading_passages:
        notes.append("No unread passage left; reading questions return when they're due.")
    return {"queue": queue, "notes": notes, "estimate": round(est), "n_due": n_due, "new_grammar": new_g,
            "new_vocab": new_v, "reading": reading, "budget": budget, "level": level}


def start_today(now=None):
    plan = plan_today(now)
    return DaySession.objects.create(kind="today", title=f"Today ({plan['level']})", queue=plan["queue"],
                                     plan_note=" ".join(plan["notes"]), budget_minutes=plan["budget"])


def start_grammar_point(point):
    queue = [{"t": "learn_grammar", "id": point.id}, {"t": "card", "id": get_card("grammar", point).id}]
    queue += [{"t": "card", "id": get_card("exercise", ex).id} for ex in point.exercises.filter(status="verified")]
    return DaySession.objects.create(kind="topic", title=f"Grammar: {point.pattern}", queue=queue)


def start_passage(passage):
    return DaySession.objects.create(kind="topic", title=f"Reading: {passage.title}",
                                     queue=[{"t": "reading", "id": passage.id}])


def start_words(now=None, limit=20):
    now = now or timezone.now()
    level = current_level()
    cards = list(due_cards(now, level).filter(Q(kind="vocab") | Q(exercise__vocabulary__isnull=False))[:limit])
    queue = _items_for_cards(cards)
    if not queue:
        for word in Vocabulary.objects.filter(level=level).exclude(mark__known=True).exclude(cards__last_reviewed_at__isnull=False)[:10]:
            queue += [{"t": "learn_vocab", "id": word.id}, {"t": "card", "id": get_card("vocab", word).id}]
    return DaySession.objects.create(kind="topic", title=f"Words & kanji ({level})", queue=queue)


def start_mistakes(limit=30):
    cards = list(seen_cards().filter(mistake_open=True).select_related("exercise").order_by("last_lapse_at")[:limit])
    return DaySession.objects.create(kind="topic", title="Mistakes", queue=_items_for_cards(cards))


def start_drill(now=None, settings=None):
    """Short timed drill: questions only (no reading passages, no hints), deadline stored in the database."""
    now = now or timezone.now()
    settings = settings or StudySettings.load()
    level = current_level()
    pool = Exercise.objects.filter(status="verified", level=level).exclude(kind="reading")
    chosen = []
    for card in due_cards(now, level).filter(kind="exercise").exclude(exercise__kind="reading"):
        chosen.append(card)
    for card in seen_cards(level).filter(kind="exercise", mistake_open=True).exclude(exercise__kind="reading"):
        if card not in chosen:
            chosen.append(card)
    for ex in pool.order_by("?"):
        if len(chosen) >= settings.drill_size:
            break
        card = get_card("exercise", ex)
        if card not in chosen:
            chosen.append(card)
    chosen = chosen[: settings.drill_size]
    return DaySession.objects.create(kind="drill", title=f"Timed drill {level} ({len(chosen)} questions)",
                                     queue=[{"t": "card", "id": c.id} for c in chosen],
                                     deadline_at=DaySession.deadline_for(now, settings.drill_minutes))
