from collections import defaultdict

from django import forms
from django.contrib import messages
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.levels import STUDY_LEVEL_CODES, current_level
from vocab.models import Vocabulary

from . import planner, srs
from .models import (Card, DaySession, Exercise, ExerciseChoice, GrammarPoint, GrammarSourceEntry, ReadingPassage,
                     ReviewEvent, StudySettings)
from .templatetags.jtext import plain_text

RESOURCES = [
    ("Official JLPT sample questions (jlpt.jp)", "https://www.jlpt.jp/e/samples/forlearners.html",
     "The official format reference. Free."),
    ("Bunpro JLPT practice tests", "https://bunpro.jp/jlpt_practice_tests",
     "Timed mock tests by level. Needs a Bunpro account; some content is for subscribers."),
    ("MLC Japanese — N3 kanji quiz", "https://www.mlcjapanese.co.jp/n3_jlpt_kanji_quiz_01.html",
     "Short online kanji reading quizzes."),
    ("passjapanesetest.com", "https://passjapanesetest.com/",
     "Practice questions by level; also the source of one of your grammar lists."),
    ("PassJapanese — N3", "https://passjapanese.com/en/jlpt/n3",
     "N3 exam format guide and a free practice test (opened in a browser on 2026-11-06; it blocks scripted checks)."),
    ("JLPT Sensei — N3 grammar list", "https://jlptsensei.com/jlpt-n3-grammar-list/",
     "Credited in your JLPT Grammar.xlsx."),
    ("Jisho dictionary", "https://jisho.org/", "Dictionary lookup."),
]


# --- Today ------------------------------------------------------------------------------

def coverage(level=None):
    level = level or current_level()
    points = GrammarPoint.objects.filter(level=level).annotate(n_sources=Count("source_entries")).prefetch_related("examples")
    listed = [p for p in points if p.n_sources]
    prepared = [p for p in points if p.is_prepared]
    practised = set(ReviewEvent.objects.filter(Q(card__grammar_point__level=level) |
                                               Q(card__exercise__grammar_point__level=level))
                    .values_list("card__grammar_point_id", "card__exercise__grammar_point_id"))
    practised_ids = {x for pair in practised for x in pair if x}
    words = Vocabulary.objects.filter(level=level)
    return {
        "level": level,
        "grammar_listed": len(listed), "grammar_prepared": len(prepared),
        "grammar_prepared_listed": sum(1 for p in prepared if p.n_sources),
        "grammar_practised": len(practised_ids), "grammar_not_prepared": len([p for p in listed if not p.is_prepared]),
        "source_rows": GrammarSourceEntry.objects.filter(points__level=level).distinct().count(),
        "words": words.count(), "words_seen": words.filter(cards__last_reviewed_at__isnull=False).distinct().count(),
        "passages": ReadingPassage.objects.filter(level=level).count(),
        "exercises": Exercise.objects.filter(status="verified", level=level).count(),
        "drafts": Exercise.objects.filter(status="draft", level=level).count(),
    }


def _sakura(done, daily_minutes):
    """Daily goal flower: about one answer per minute of the daily budget; a petal opens per fifth."""
    import math

    goal = max(10, daily_minutes or 0)
    on = min(5, done * 5 // goal)
    petals = []
    for i in range(5):
        a = math.radians(-90 + i * 72)
        petals.append({"x": round(56 + 27 * math.cos(a), 1), "y": round(56 + 27 * math.sin(a), 1),
                       "rot": -90 + i * 72 + 90, "on": i < on})
    return {"goal": goal, "done": done, "petals": petals, "full": done >= goal,
            "left": max(0, goal - done)}


def today(request):
    now = timezone.now()
    settings = StudySettings.load()
    plan = planner.plan_today(now, settings, dry=True)
    open_session = DaySession.objects.filter(finished_at__isnull=True, created_at__date=timezone.localdate()).first()
    if open_session and open_session.position >= len(open_session.queue):
        open_session = None
    events_today = ReviewEvent.objects.filter(at__date=timezone.localdate())
    level = plan["level"]
    others = [{"level": lv, "due": planner.due_cards(now, lv).count()} for lv in STUDY_LEVEL_CODES if lv != level]
    return render(request, "study/today.html", {
        "plan": plan, "settings": settings, "open_session": open_session, "coverage": coverage(level),
        "done_today": events_today.count(),
        "sakura": _sakura(events_today.count(), settings.daily_minutes),
        "mistakes": planner.seen_cards(level).filter(mistake_open=True).count(),
        "other_levels": [o for o in others if o["due"]],
    })


@require_POST
def start_today(request):
    return redirect(planner.start_today().get_absolute_url())


# --- Session runner -------------------------------------------------------------------------

def _finish(session, now=None):
    if not session.finished_at:
        session.finished_at = now or timezone.now()
        session.save(update_fields=["finished_at"])


def _advance(session):
    session.position += 1
    session.pending = {}
    session.save(update_fields=["position", "pending"])


def _requeue(session, card):
    """Show a missed item again after a few other questions (once per session)."""
    if session.is_timed or card.id in session.requeued:
        return
    gap = StudySettings.load().retry_gap
    index = min(len(session.queue), session.position + 1 + gap)
    session.queue.insert(index, {"t": "card", "id": card.id, "retry": True})
    session.requeued = session.requeued + [card.id]
    session.save(update_fields=["queue", "requeued"])


def _current(session):
    while session.position < len(session.queue):
        item = session.queue[session.position]
        if item["t"] == "card":
            card = Card.objects.filter(pk=item["id"]).select_related("grammar_point", "vocabulary", "exercise").first()
            if card is None or (card.exercise and card.exercise.status != "verified"):
                session.position += 1
                session.save(update_fields=["position"])
                continue
            return item, card
        return item, None
    return None, None


def session_view(request, pk):
    session = get_object_or_404(DaySession, pk=pk)
    now = timezone.now()
    if session.is_expired(now):
        if not session.finished_at:
            messages.info(request, "Time is up. Answers given before the deadline were saved.")
        _finish(session, session.deadline_at)
    if session.finished_at:
        return _summary(request, session)
    item, card = _current(session)
    if item is None:
        _finish(session, now)
        return _summary(request, session)
    pending = session.pending if session.pending.get("pos") == session.position else {}

    if request.method == "POST":
        return _handle_post(request, session, item, card, pending, now)

    ctx = {"session": session, "item": item, "card": card, "pending": pending, "position": session.position + 1,
           "total": len(session.queue), "remaining": session.remaining_seconds(now), "learning": not session.is_timed}
    if item["t"] == "learn_grammar":
        ctx["point"] = get_object_or_404(GrammarPoint.objects.prefetch_related("examples"), pk=item["id"])
        return render(request, "study/session_learn_grammar.html", ctx)
    if item["t"] == "learn_vocab":
        ctx["word"] = get_object_or_404(Vocabulary, pk=item["id"])
        return render(request, "study/session_learn_vocab.html", ctx)
    if item["t"] == "reading":
        passage = get_object_or_404(ReadingPassage, pk=item["id"])
        questions = list(passage.exercises.filter(status="verified").prefetch_related("choices"))
        ctx.update({"passage": passage, "questions": questions})
        if pending.get("answers"):
            answers = {int(k): v for k, v in pending["answers"].items()}
            ctx["results"] = [{"q": q, "chosen": answers.get(q.pk), "correct": q.correct_choice()} for q in questions]
            ctx["evidence"] = "\n".join(q.evidence for q in questions)
            ctx["related_points"] = [p for p in planner.prepared_points() if plain_text(p.pattern) in plain_text(passage.text_ja)]
        return render(request, "study/session_reading.html", ctx)
    if card.kind == "exercise":
        ex = card.exercise
        ctx["ex"] = ex
        ctx["choices"] = list(ex.choices.all())
        if pending.get("choice"):
            ctx["chosen"] = ExerciseChoice.objects.filter(pk=pending["choice"]).first()
            ctx["correct_choice"] = ex.correct_choice()
        return render(request, "study/session_exercise.html", ctx)
    return render(request, "study/session_recall.html", ctx)


def _handle_post(request, session, item, card, pending, now):
    action = request.POST.get("action", "")
    pos = session.position
    if str(request.POST.get("pos")) != str(pos):
        messages.info(request, "That page was out of date, so nothing was changed.")
        return redirect(session)

    if item["t"] in ("learn_grammar", "learn_vocab") and action == "continue":
        if item["t"] == "learn_grammar":
            srs.get_card("grammar", get_object_or_404(GrammarPoint, pk=item["id"]))
        else:
            srs.get_card("vocab", get_object_or_404(Vocabulary, pk=item["id"]))
        _advance(session)
        return redirect(session)

    if action == "hint" and not session.is_timed:
        session.pending = {**pending, "pos": pos, "hint": True}
        session.save(update_fields=["pending"])
        return redirect(session)

    if item["t"] == "reading" and action == "submit_reading" and not pending.get("answers"):
        passage = get_object_or_404(ReadingPassage, pk=item["id"])
        hinted = bool(pending.get("hint"))
        answers = {}
        for ex in passage.exercises.filter(status="verified"):
            choice = ex.choices.filter(pk=request.POST.get(f"q{ex.pk}") or 0).first()
            ex_card = srs.get_card("exercise", ex)
            if choice is None:
                srs.record(ex_card, "again", session=session, correct=False, hinted=hinted, now=now)
                answers[ex.pk] = None
                continue
            rating = "good" if choice.is_correct and not hinted else ("hard" if choice.is_correct else "again")
            srs.record(ex_card, rating, session=session, correct=choice.is_correct, hinted=hinted, choice=choice, now=now)
            answers[ex.pk] = choice.pk
        session.pending = {"pos": pos, "answers": {str(k): v for k, v in answers.items()}, "hint": hinted}
        session.save(update_fields=["pending"])
        return redirect(session)

    if card and card.kind == "exercise" and action == "answer" and not pending.get("choice"):
        ex = card.exercise
        choice = ex.choices.filter(pk=request.POST.get("choice") or 0).first()
        if choice is None:
            messages.warning(request, "Choose an answer first.")
            return redirect(session)
        if session.is_expired(now):
            return redirect(session)
        hinted = bool(pending.get("hint"))
        if session.is_timed:
            srs.record(card, "good" if choice.is_correct else "again", session=session, correct=choice.is_correct,
                       timed=True, choice=choice, now=now)
            _advance(session)
            return redirect(session)
        auto = srs.rating_for_answer(choice.is_correct, hinted)
        recorded = False
        if auto:
            srs.record(card, auto, session=session, correct=choice.is_correct, hinted=hinted, choice=choice, now=now)
            recorded = True
            if auto == "again":
                _requeue(session, card)
        session.pending = {"pos": pos, "choice": choice.pk, "correct": choice.is_correct, "hint": hinted,
                           "recorded": recorded}
        session.save(update_fields=["pending"])
        return redirect(session)

    if action == "rate" and card:
        rating = request.POST.get("rating")
        if card.kind == "exercise":
            if not pending.get("choice") or pending.get("recorded") or rating not in ("hard", "good", "easy"):
                return redirect(session)
            srs.record(card, rating, session=session, correct=True,
                       choice=ExerciseChoice.objects.filter(pk=pending["choice"]).first(), now=now)
        else:
            if rating not in ("again", "hard", "good", "easy"):
                return redirect(session)
            srs.record(card, rating, session=session, hinted=bool(pending.get("hint")), now=now)
            if rating == "again":
                _requeue(session, card)
        _advance(session)
        return redirect(session)

    if action == "next" and (pending.get("recorded") or pending.get("answers")):
        _advance(session)
        return redirect(session)

    if action == "end":
        _finish(session, now)
        return redirect(session)
    return redirect(session)


def _summary(request, session):
    events = list(session.events.select_related("card__exercise", "card__grammar_point", "card__vocabulary",
                                                "choice").order_by("at"))
    graded = [e for e in events if e.correct is not None]
    unaided = [e for e in graded if not e.hinted]
    by_topic = defaultdict(lambda: [0, 0])
    for e in graded:
        by_topic[e.topic][0] += e.correct
        by_topic[e.topic][1] += 1
    missed = [e for e in events if e.rating == "again"]
    remaining = max(0, len(session.queue) - session.position)
    drill_review = []
    if session.kind == "drill":
        answered = {e.card_id: e for e in events}
        for item in session.queue:
            card = Card.objects.filter(pk=item["id"]).select_related("exercise").first()
            if card and card.exercise:
                drill_review.append({"ex": card.exercise, "event": answered.get(card.id),
                                     "correct": card.exercise.correct_choice(),
                                     "choices": list(card.exercise.choices.all())})
    return render(request, "study/session_done.html", {
        "session": session, "events": events, "graded": graded, "unaided": unaided,
        "unaided_correct": sum(1 for e in unaided if e.correct), "by_topic": dict(by_topic), "missed": missed,
        "remaining": remaining, "drill_review": drill_review,
    })


# --- Sections ------------------------------------------------------------------------------

def grammar_list(request):
    show = request.GET.get("show", "prepared")
    points = (GrammarPoint.objects.filter(level=current_level()).annotate(n_sources=Count("source_entries", distinct=True),
                                            n_ex=Count("exercises", filter=Q(exercises__status="verified"), distinct=True))
              .prefetch_related("examples", "cards", "source_entries").order_by("order", "pattern"))
    rows = []
    now = timezone.now()
    for p in points:
        card = next((c for c in p.cards.all() if c.kind == "grammar"), None)
        rows.append({"p": p, "prepared": p.is_prepared, "card": card, "label": card.label(now) if card else "New"})
    if show == "prepared":
        rows = [r for r in rows if r["prepared"]]
    elif show == "not_prepared":
        rows = [r for r in rows if not r["prepared"]]
    return render(request, "study/grammar_list.html", {"rows": rows, "show": show, "coverage": coverage()})


def grammar_detail(request, pk):
    point = get_object_or_404(GrammarPoint.objects.prefetch_related("examples", "source_entries"), pk=pk)
    card = point.cards.filter(kind="grammar").first()
    return render(request, "study/grammar_detail.html", {
        "p": point, "card": card, "label": card.label() if card else "New",
        "exercises": point.exercises.filter(status="verified").count(),
    })


@require_POST
def grammar_practice(request, pk):
    point = get_object_or_404(GrammarPoint, pk=pk)
    if not point.is_prepared:
        messages.warning(request, "This point has no prepared explanation yet.")
        return redirect(point)
    return redirect(planner.start_grammar_point(point).get_absolute_url())


@require_POST
def words_practice(request):
    session = planner.start_words()
    if not session.queue:
        messages.info(request, "No words are due and no new words are left.")
        return redirect("vocab:list")
    return redirect(session.get_absolute_url())


def reading_list(request):
    passages = ReadingPassage.objects.filter(level=current_level()).annotate(n=Count("exercises", filter=Q(exercises__status="verified"))).order_by("difficulty", "order", "slug")
    done = defaultdict(lambda: [0, 0])
    for e in ReviewEvent.objects.filter(card__exercise__kind="reading", correct__isnull=False):
        pid = e.card.exercise.passage_id
        done[pid][0] += e.correct
        done[pid][1] += 1
    return render(request, "study/reading_list.html", {"passages": passages, "done": dict(done)})


@require_POST
def reading_practice(request, pk):
    return redirect(planner.start_passage(get_object_or_404(ReadingPassage, pk=pk)).get_absolute_url())


def mistakes(request):
    level = current_level()
    cards = (planner.seen_cards(level).filter(mistake_open=True)
             .select_related("grammar_point", "vocabulary", "exercise__passage").order_by("-last_lapse_at"))
    stats = (ReviewEvent.objects.filter(planner.level_q(level, "card__"), correct__isnull=False).values("topic", "qtype", "hinted", "timed")
             .annotate(n=Count("pk"), right=Count("pk", filter=Q(correct=True))).order_by("topic", "qtype", "hinted"))
    kinds = dict(Exercise.KIND_CHOICES)
    for s in stats:
        s["label"] = kinds.get(s["qtype"], s["qtype"])
        s["pct"] = round(100 * s["right"] / s["n"]) if s["n"] else None
    return render(request, "study/mistakes.html", {"cards": cards, "stats": stats, "level": level})


@require_POST
def mistakes_practice(request):
    session = planner.start_mistakes()
    if not session.queue:
        messages.info(request, "No open mistakes.")
        return redirect("study:mistakes")
    return redirect(session.get_absolute_url())


@require_POST
def drill_start(request):
    session = planner.start_drill()
    if not session.queue:
        messages.info(request, "No questions available for a drill yet.")
        return redirect("study:today")
    return redirect(session.get_absolute_url())


class SettingsForm(forms.ModelForm):
    class Meta:
        model = StudySettings
        fields = ["daily_minutes", "new_grammar_per_day", "new_vocab_per_day", "readings_per_day", "backlog_limit",
                  "retry_gap", "drill_minutes", "drill_size"]
        widgets = {f: forms.NumberInput(attrs={"class": "form-control", "min": 0}) for f in fields}


def settings_view(request):
    obj = StudySettings.load()
    form = SettingsForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Settings saved.")
        return redirect("study:settings")
    return render(request, "study/settings.html", {"form": form})


def resources(request):
    return render(request, "study/resources.html", {"resources": RESOURCES})


def raise_404(request):
    raise Http404


# --- Anki export ---------------------------------------------------------------------------

def export_page(request):
    from . import anki

    level = current_level()
    counts = {
        "grammar": sum(1 for p in GrammarPoint.objects.filter(level=level).prefetch_related("examples")
                       if p.is_prepared),
        "cloze": anki.grammar_cloze_tsv(level).count("\n") - 6,
        "mistakes": planner.seen_cards(level).filter(mistake_open=True).count(),
        "words": Vocabulary.objects.filter(level=level).count(),
    }
    return render(request, "study/export.html", {"counts": counts})


def export_download(request, kind):
    from django.http import HttpResponse

    from . import anki

    builders = {"grammar": anki.grammar_recall_tsv, "cloze": anki.grammar_cloze_tsv, "mistakes": anki.mistakes_tsv}
    if kind not in builders:
        raise Http404
    level = current_level()
    response = HttpResponse(builders[kind](level), content_type="text/tab-separated-values; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{anki.filename(kind, level)}"'
    return response
