"""Study app tests. Content comes from the committed original seed files or is built here;
nothing reads the private exam folder."""

import io
import shutil
import tempfile
import zipfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape as esc

from study import anki, loader, planner, srs, syllabus
from study.models import Card, DaySession, Exercise, GrammarPoint, ReadingPassage, ReviewEvent, StudySettings
from vocab.models import Vocabulary


class SeedMixin:
    def setUp(self):
        # Never read the personal word list in private_data during tests.
        patcher = mock.patch.object(loader, "PRIVATE_CONTENT_DIR", Path(tempfile.gettempdir()) / "jsh-no-such-dir")
        patcher.start()
        self.addCleanup(patcher.stop)
        call_command("load_n3_content", stdout=io.StringIO())

    def ex(self, slug):
        return Exercise.objects.get(slug=slug)

    def post(self, session, **data):
        session.refresh_from_db()
        return self.client.post(reverse("study:session", args=[session.pk]), {"pos": session.position, **data})

    def topic_session(self, cards):
        return DaySession.objects.create(kind="topic", title="t", queue=[{"t": "card", "id": c.id} for c in cards])


class ContentTests(SeedMixin, TestCase):
    def test_seed_loads_valid_and_is_idempotent(self):
        counts = (GrammarPoint.objects.count(), Exercise.objects.count(), Vocabulary.objects.count(),
                  ReadingPassage.objects.count())
        self.assertEqual(Exercise.objects.filter(status="draft").count(), 0)
        self.assertGreaterEqual(counts[1], 50)
        # Give an exercise some progress, then reload: no duplicates, progress untouched.
        card = srs.get_card("exercise", self.ex("g-totan-gap-1"))
        srs.record(card, "good", correct=True)
        choice_ids = list(self.ex("g-totan-gap-1").choices.values_list("pk", flat=True))
        call_command("load_n3_content", stdout=io.StringIO())
        self.assertEqual(counts, (GrammarPoint.objects.count(), Exercise.objects.count(), Vocabulary.objects.count(),
                                  ReadingPassage.objects.count()))
        card.refresh_from_db()
        self.assertEqual((card.reps, card.events.count()), (1, 1))
        self.assertEqual(choice_ids, list(self.ex("g-totan-gap-1").choices.values_list("pk", flat=True)))

    def test_every_question_has_one_answer_and_reasons(self):
        for ex in Exercise.objects.prefetch_related("choices"):
            choices = list(ex.choices.all())
            self.assertEqual(sum(c.is_correct for c in choices), 1, ex.slug)
            self.assertTrue(all(c.why.strip() for c in choices), ex.slug)
            self.assertTrue(ex.clue.strip(), ex.slug)

    def test_reading_evidence_is_exact_text(self):
        for ex in Exercise.objects.filter(kind="reading"):
            for span in ex.evidence.split("\n"):
                self.assertIn(span, ex.passage.text_ja, ex.slug)

    def test_validation_rejects_bad_questions(self):
        bad = {"slug": "x", "kind": "gap", "prompt": "no gap here", "clue": "c",
               "choices": [{"label": "1", "text": "a", "correct": True, "why": "w"},
                           {"label": "2", "text": "b", "correct": True, "why": ""}]}
        problems = loader.validate_exercise(bad)
        self.assertTrue(any("exactly one correct" in p for p in problems))
        self.assertTrue(any("（　）" in p for p in problems))
        self.assertTrue(any("'why'" in p for p in problems))
        reading = {"slug": "y", "kind": "vocab_reading", "prompt": "[[{配|くば}る]]", "clue": "c",
                   "choices": [{"label": "1", "text": "くばる", "correct": True, "why": "w"},
                               {"label": "2", "text": "はいる", "why": "w"}]}
        self.assertTrue(any("furigana" in p for p in loader.validate_exercise(reading)))

    def test_words_keep_unicode_and_source(self):
        v = Vocabulary.objects.get(word="勤める")
        self.assertEqual(v.reading, "つとめる")
        self.assertIn("2024-12", v.source_note)
        self.assertTrue(v.tags.filter(name="exam-2024-12").exists())

    def test_word_list_merges_without_duplicates_or_overwriting(self):
        mine = Vocabulary.objects.create(level="N3", word="迷子", reading="まいご", meaning_en="my own meaning",
                                         source_note="Added by hand")
        data = {"words": [
            {"word": "勤める", "reading": "つとめる", "meaning_en": "x", "sessions": ["2024-12"], "parts": "V"},
            {"word": "迷子", "reading": "まいご", "meaning_en": "lost child", "sessions": [], "tango": True,
             "example_ja": "x", "example_en": "y"},
            {"word": "観察", "reading": "かんさつ", "meaning_en": "observation",
             "sessions": ["2015-07", "2018-12", "2020-12"], "parts": "VRL", "tango": True,
             "example_ja": "{星|ほし}を[[{観察|かんさつ}]]する。", "example_en": "Observe the stars."}]}
        mine.example_ja = "my example"
        mine.save()
        before = Vocabulary.objects.count()
        for _ in range(2):  # re-running changes nothing
            loader.load_wordlist(data, {"words_created": 0, "words_updated": 0})
        self.assertEqual(Vocabulary.objects.count(), before + 1)
        mine.refresh_from_db()
        self.assertEqual((mine.meaning_en, mine.source_note), ("my own meaning", "Added by hand"))
        self.assertTrue(mine.tags.filter(name="tango").exists())
        seed = Vocabulary.objects.get(word="勤める")
        self.assertIn("2024-12 vocabulary", seed.source_note)  # earlier seed note kept
        self.assertTrue(seed.tags.filter(name="exam-n3").exists())
        new = Vocabulary.objects.get(word="観察")
        self.assertEqual(set(new.tags.values_list("name", flat=True)), {"exam-n3", "exam-3plus", "tango"})
        self.assertIn("3 JLPT N3 past papers", new.source_note)
        self.assertIn("vocabulary, reading, listening", new.source_note)
        self.assertEqual((new.example_ja, new.example_en), ("{星|ほし}を[[{観察|かんさつ}]]する。", "Observe the stars."))
        self.assertIn("Meaning and example are original", new.source_note)
        self.assertEqual(mine.example_ja, "my example")  # own example never replaced


class AnswerFlowTests(SeedMixin, TestCase):
    def test_question_page_hides_answers_and_hint(self):
        ex = self.ex("g-chigainai-gap-1")
        session = self.topic_session([srs.get_card("exercise", ex)])
        html = self.client.get(session.get_absolute_url()).content.decode()
        self.assertIn("空", html)
        for c in ex.choices.all():
            self.assertNotIn(esc(c.why), html)
        self.assertNotIn(esc(ex.clue), html)
        self.assertNotIn(esc(ex.hint), html)
        self.assertNotIn("is-correct", html)
        self.assertIn("Show hint", html)
        self.post(session, action="hint")
        html = self.client.get(session.get_absolute_url()).content.decode()
        self.assertIn(esc(ex.hint), html)
        self.assertNotIn(esc(ex.clue), html)

    def test_wrong_answer_enters_queue_and_mistakes(self):
        ex = self.ex("g-chigainai-gap-1")
        others = [srs.get_card("exercise", self.ex(s)) for s in
                  ("g-totan-gap-1", "g-shidai-gap-1", "g-uchini-gap-1", "g-tabini-gap-1", "g-tsuideni-gap-1")]
        card = srs.get_card("exercise", ex)
        session = self.topic_session([card] + others)
        wrong = ex.choices.filter(is_correct=False).first()
        self.post(session, action="answer", choice=wrong.pk)
        card.refresh_from_db()
        self.assertTrue(card.mistake_open)
        self.assertEqual(card.lapses, 1)
        self.assertGreater(card.due_at, timezone.now() + timedelta(hours=12))  # back on a later day
        session.refresh_from_db()
        gap = StudySettings.load().retry_gap
        self.assertEqual(session.queue[1 + gap], {"t": "card", "id": card.id, "retry": True})  # after N others
        html = self.client.get(session.get_absolute_url()).content.decode()
        self.assertIn(esc(wrong.why), html)  # feedback shown after answering
        self.assertIn("is-correct", html)
        self.assertContains(self.client.get(reverse("study:mistakes")), "空が急に暗くなってきた")
        # Correct later the same day keeps it open; correct on a later day closes it.
        srs.record(card, "good", correct=True)
        card.refresh_from_db()
        self.assertTrue(card.mistake_open)
        srs.record(card, "good", correct=True, now=timezone.now() + timedelta(days=2))
        card.refresh_from_db()
        self.assertFalse(card.mistake_open)

    def test_correct_answer_asks_for_rating_and_hint_counts_as_aided(self):
        ex = self.ex("g-totan-gap-1")
        card = srs.get_card("exercise", ex)
        session = self.topic_session([card])
        self.post(session, action="answer", choice=ex.correct_choice().pk)
        self.assertEqual(card.events.count(), 0)  # waiting for self-rating
        self.post(session, action="rate", rating="easy")
        self.assertEqual(card.events.get().rating, "easy")
        ex2 = self.ex("g-shidai-gap-1")
        card2 = srs.get_card("exercise", ex2)
        s2 = self.topic_session([card2])
        self.post(s2, action="hint")
        self.post(s2, action="answer", choice=ex2.correct_choice().pk)
        event = card2.events.get()
        self.assertEqual((event.rating, event.hinted, event.correct), ("hard", True, True))

    def test_stale_or_double_submission_is_ignored(self):
        ex = self.ex("g-totan-gap-1")
        card = srs.get_card("exercise", ex)
        session = self.topic_session([card])
        wrong = ex.choices.filter(is_correct=False).first()
        self.post(session, action="answer", choice=wrong.pk)
        self.post(session, action="answer", choice=wrong.pk)
        self.assertEqual(card.events.count(), 1)
        self.client.post(session.get_absolute_url(), {"pos": 99, "action": "next"})
        session.refresh_from_db()
        self.assertEqual(session.position, 0)

    def test_reading_hides_evidence_until_submitted(self):
        passage = ReadingPassage.objects.get(slug="r-walking-to-work")
        session = planner.start_passage(passage)
        html = self.client.get(session.get_absolute_url()).content.decode()
        self.assertNotIn('class="evidence"', html)
        q = passage.exercises.first()
        self.assertNotIn(esc(q.clue), html)
        self.assertNotIn(esc(passage.translation_en[:40]), html)
        data = {f"q{e.pk}": e.correct_choice().pk for e in passage.exercises.all()}
        self.post(session, action="submit_reading", **data)
        html = self.client.get(session.get_absolute_url()).content.decode()
        self.assertIn('class="evidence"', html)
        self.assertIn(esc(q.clue), html)
        self.assertEqual(ReviewEvent.objects.filter(correct=True).count(), passage.exercises.count())

    def test_recall_card_rating_persists(self):
        point = GrammarPoint.objects.get(key="うちに")
        session = planner.start_grammar_point(point)
        self.post(session, action="continue")  # learn page
        card = point.cards.get(kind="grammar")
        self.post(session, action="rate", rating="again")
        card.refresh_from_db()
        self.assertEqual((card.lapses, card.mistake_open), (1, True))
        # "Restart": a fresh client and fresh queries still see the stored state.
        self.client = self.client_class()
        fresh = Card.objects.get(pk=card.pk)
        self.assertEqual(fresh.events.count(), 1)
        self.assertIn(fresh, list(planner.seen_cards()))


class PlannerTests(SeedMixin, TestCase):
    def test_today_preview_creates_nothing_and_start_builds_queue(self):
        plan = planner.plan_today(dry=True)
        self.assertEqual(Card.objects.count(), 0)
        self.assertEqual(plan["new_grammar"], 3)
        self.assertEqual(plan["new_vocab"], 10)
        self.assertIsNotNone(plan["reading"])
        session = planner.start_today()
        kinds = [i["t"] for i in session.queue]
        self.assertEqual(kinds.count("learn_grammar"), 3)
        self.assertEqual(kinds.count("learn_vocab"), 10)
        self.assertEqual(kinds.count("reading"), 1)
        # A new point's recall check comes after other items, not right after the intro.
        first = kinds.index("learn_grammar")
        self.assertNotEqual(session.queue[first + 1]["t"], "card")

    def test_due_reviews_first_and_backlog_reduces_new_items(self):
        settings = StudySettings.load()
        settings.backlog_limit = 4
        settings.save()
        past = timezone.now() - timedelta(days=1)
        for ex in Exercise.objects.filter(level="N3").exclude(kind="reading")[:6]:
            card = srs.get_card("exercise", ex)
            srs.record(card, "good", correct=True, now=past - timedelta(days=3))
            Card.objects.filter(pk=card.pk).update(due_at=past)
        plan = planner.plan_today(dry=True)
        self.assertEqual(plan["n_due"], 6)
        self.assertEqual((plan["new_grammar"], plan["new_vocab"]), (0, 0))
        self.assertIn("no new items", " ".join(plan["notes"]))
        self.assertEqual(plan["queue"][0]["t"], "card")

    def test_stable_needs_several_days(self):
        card = srs.get_card("vocab", Vocabulary.objects.first())
        now = timezone.now()
        srs.record(card, "easy", now=now)
        self.assertNotEqual(card.label(now + timedelta(hours=1)), "Stable")
        for d in (5, 15, 45):
            srs.record(card, "easy", now=now + timedelta(days=d))
        self.assertEqual(card.label(now + timedelta(days=46)), "Stable")


class DrillTests(SeedMixin, TestCase):
    def test_drill_deadline_persists_and_blocks_late_answers(self):
        session = planner.start_drill()
        self.assertTrue(session.is_timed)
        self.assertEqual(len(session.queue), StudySettings.load().drill_size)
        html = self.client.get(session.get_absolute_url()).content.decode()
        self.assertNotIn("Show hint", html)
        deadline = session.deadline_at
        self.client.get(session.get_absolute_url())
        session.refresh_from_db()
        self.assertEqual(session.deadline_at, deadline)  # refresh doesn't reset it
        card = Card.objects.get(pk=session.queue[0]["id"])
        self.post(session, action="answer", choice=card.exercise.choices.first().pk)
        self.assertEqual(card.events.get().timed, True)
        DaySession.objects.filter(pk=session.pk).update(deadline_at=timezone.now() - timedelta(seconds=1))
        r = self.client.get(session.get_absolute_url())
        self.assertContains(r, "Drill review")
        session.refresh_from_db()
        self.assertIsNotNone(session.finished_at)
        card2 = Card.objects.get(pk=session.queue[1]["id"])
        self.post(session, action="answer", choice=card2.exercise.choices.first().pk)
        self.assertEqual(card2.events.count(), 0)


class AnkiTests(SeedMixin, TestCase):
    def test_cloze_export_is_valid(self):
        text = anki.grammar_cloze_tsv()
        lines = text.split("\n")
        self.assertIn("#notetype:Cloze", lines)
        self.assertIn("#guid column:1", lines)
        rows = [l for l in lines if l.startswith("jsh-")]
        self.assertGreater(len(rows), 20)
        for row in rows:
            fields = row.split("\t")
            self.assertEqual(len(fields), 4)
            front = fields[1]
            self.assertEqual(front.count("{{c1::"), 1, front)
            target = front.split("{{c1::")[1].split("}}")[0]
            self.assertEqual(front.replace("{{c1::" + target + "}}", "").count(target), 0, front)
            self.assertNotIn("{配|", front)  # no raw furigana markup

    def test_grammar_and_mistake_exports_escape_text(self):
        point = GrammarPoint.objects.get(key="うちに")
        point.nuance = "tab\there <b>bold</b>\nnew line"
        point.save()
        text = anki.grammar_recall_tsv()
        self.assertIn("tab here &lt;b&gt;bold&lt;/b&gt;<br>new line", text)
        self.assertIn("うちに", text)
        card = srs.get_card("exercise", Exercise.objects.get(slug="g-uchini-gap-1"))
        srs.record(card, "again", correct=False)
        mistakes = anki.mistakes_tsv()
        self.assertIn(f"jsh-card-{card.pk}", mistakes)
        self.assertIn("忘れない", mistakes)
        r = self.client.get(reverse("study:export_download", args=["cloze"]))
        self.assertEqual(r["Content-Type"], "text/tab-separated-values; charset=utf-8")
        r.content.decode("utf-8")


class PagesTests(SeedMixin, TestCase):
    def test_pages_render(self):
        for name in ("study:today", "study:grammar", "study:reading", "study:mistakes", "study:settings",
                     "study:resources", "study:export", "vocab:list", "vocab:import_upload", "vocab:export"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        point = GrammarPoint.objects.get(key="たとたん")
        self.assertContains(self.client.get(point.get_absolute_url()), "Learning aid")
        self.assertContains(self.client.get(Vocabulary.objects.get(word="配る").get_absolute_url()), "<ruby>")

    def test_start_today_post_only_and_csrf(self):
        self.assertEqual(self.client.get(reverse("study:start_today")).status_code, 405)
        from django.test import Client
        self.assertEqual(Client(enforce_csrf_checks=True).post(reverse("study:start_today")).status_code, 403)

    def test_settings_change_limits(self):
        self.client.post(reverse("study:settings"), {"daily_minutes": 30, "new_grammar_per_day": 1,
                                                     "new_vocab_per_day": 2, "readings_per_day": 0,
                                                     "backlog_limit": 60, "retry_gap": 3, "drill_minutes": 5,
                                                     "drill_size": 5})
        plan = planner.plan_today(dry=True)
        self.assertEqual((plan["new_grammar"], plan["new_vocab"], plan["reading"]), (1, 2, None))


def _make_xlsx(path, rows):
    shared = [r[0] for r in rows] + [r[1] for r in rows]
    sst = "".join(f"<si><t>{s}</t></si>" for s in shared)
    cells = "".join(
        f'<row r="{i + 1}"><c r="A{i + 1}"><v>{i + 1}</v></c><c r="B{i + 1}" t="s"><v>{i}</v></c>'
        f'<c r="D{i + 1}" t="s"><v>{len(rows) + i}</v></c></row>' for i in range(len(rows)))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}>{sst}</sst>")
        z.writestr("xl/workbook.xml", f'<workbook {ns}><sheets><sheet name="full list"/><sheet name="N3"/></sheets></workbook>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData/></worksheet>")
        z.writestr("xl/worksheets/sheet2.xml", f"<worksheet {ns}><sheetData>{cells}</sheetData></worksheet>")


class SyllabusTests(TestCase):
    def test_import_merges_carefully_and_is_idempotent(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            _make_xlsx(tmp / syllabus.XLSX_NAME, [("に違いない", "I'm sure"), ("によって / による", "by; due to"),
                                                  ("てはじめて", "not until"), ("ほど", "extent")])
            with override_settings(DATA_DIR=tmp):
                r1 = syllabus.import_lists(tmp)
                r2 = syllabus.import_lists(tmp)
            self.assertEqual(r1["xlsx_rows"], 4)
            self.assertIn(str(tmp / syllabus.PDF_NAME), r1["missing_files"])
            self.assertEqual(r1["points_after"], r2["points_after"])
            keys = set(GrammarPoint.objects.values_list("key", flat=True))
            # によって is linked to its three separate senses; てはじめて merges with the PDF key.
            self.assertTrue({"によって（〜次第）", "によって（方法）", "によって（原因）", "て初めて", "に違いない"} <= keys)
            self.assertTrue((tmp / "cache" / "grammar_syllabus.json").is_file())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_normalise(self):
        self.assertEqual(syllabus.normalise("～さえ～ば"), "さえ〜ば")
        self.assertEqual(syllabus.normalise("によると /によれば"), "によると/によれば")
        self.assertEqual(syllabus.normalise("最中（に）"), "最中に")


class LevelTests(SeedMixin, TestCase):
    """N3 and N2 live side by side; the level switch decides what every page shows."""

    def switch(self, level, nxt="/"):
        return self.client.post(reverse("core:set_level"), {"level": level, "next": nxt})

    def test_n2_content_loads_valid(self):
        self.assertGreaterEqual(GrammarPoint.objects.filter(level="N2").count(), 16)
        self.assertGreaterEqual(ReadingPassage.objects.filter(level="N2").count(), 4)
        n2 = Exercise.objects.filter(level="N2")
        self.assertGreater(n2.count(), 30)
        self.assertEqual(n2.filter(status="draft").count(), 0)
        # Exercises take the level of their grammar point or passage.
        for ex in n2.select_related("grammar_point", "passage"):
            parent = ex.grammar_point or ex.passage
            self.assertEqual(parent.level, "N2", ex.slug)
        prepared = [p for p in GrammarPoint.objects.filter(level="N2").prefetch_related("examples") if p.is_prepared]
        self.assertGreaterEqual(len(prepared), 16)

    def test_same_grammar_key_allowed_once_per_level(self):
        from django.db import IntegrityError, transaction
        key = GrammarPoint.objects.filter(level="N3").values_list("key", flat=True).first()
        GrammarPoint.objects.create(level="N2", key=key, pattern=key)
        with self.assertRaises(IntegrityError), transaction.atomic():
            GrammarPoint.objects.create(level="N2", key=key, pattern=key)

    def test_switch_is_post_only_validated_and_safe(self):
        from core.levels import current_level
        self.assertEqual(self.client.get(reverse("core:set_level")).status_code, 405)
        self.assertEqual(current_level(), "N3")
        r = self.switch("N2", "/grammar/")
        self.assertRedirects(r, "/grammar/", fetch_redirect_response=False)
        self.assertEqual(current_level(), "N2")
        self.switch("N1")  # not a study level: ignored
        self.assertEqual(current_level(), "N2")
        r = self.switch("N3", "https://example.com/")
        self.assertEqual(r["Location"], "/")
        point = GrammarPoint.objects.filter(level="N3").first()
        r = self.switch("N2", point.get_absolute_url())  # a detail page of the other level → its list
        self.assertEqual(r["Location"], "/grammar/")

    def test_pages_show_only_the_current_level(self):
        n3_point = GrammarPoint.objects.get(level="N3", key="たとたん")
        n2_point = GrammarPoint.objects.get(level="N2", key="あげく")
        n2_passage = ReadingPassage.objects.filter(level="N2").first()
        page = self.client.get(reverse("study:grammar")).content.decode()
        self.assertIn(n3_point.get_absolute_url(), page)
        self.assertNotIn(n2_point.get_absolute_url(), page)
        self.switch("N2")
        page = self.client.get(reverse("study:grammar")).content.decode()
        self.assertIn(n2_point.get_absolute_url(), page)
        self.assertNotIn(n3_point.get_absolute_url(), page)
        self.assertContains(self.client.get(reverse("study:reading")), n2_passage.title)
        self.assertContains(self.client.get(n2_point.get_absolute_url()), "Learning aid")
        for name in ("study:today", "study:mistakes", "study:export", "vocab:list"):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 200, name)
            self.assertContains(r, 'value="N2" aria-pressed="true"')

    def test_plan_and_reviews_follow_the_level(self):
        self.switch("N2")
        plan = planner.plan_today(dry=True)
        self.assertEqual(plan["level"], "N2")
        session = planner.start_today()
        for item in session.queue:
            if item["t"] == "learn_grammar":
                self.assertEqual(GrammarPoint.objects.get(pk=item["id"]).level, "N2")
            if item["t"] == "reading":
                self.assertEqual(ReadingPassage.objects.get(pk=item["id"]).level, "N2")
        # An N3 review that is due stays out of the N2 plan but is counted on Today.
        past = timezone.now() - timedelta(days=1)
        card = srs.get_card("exercise", Exercise.objects.filter(level="N3").exclude(kind="reading").first())
        srs.record(card, "good", correct=True, now=past - timedelta(days=3))
        Card.objects.filter(pk=card.pk).update(due_at=past)
        self.assertEqual(planner.plan_today(dry=True)["n_due"], 0)
        self.assertEqual(planner.due_cards(timezone.now(), "N3").count(), 1)
        self.assertContains(self.client.get(reverse("study:today")), "N3")

    def test_anki_exports_are_per_level(self):
        self.switch("N2")
        recall = anki.grammar_recall_tsv("N2")
        self.assertIn("あげく", recall)
        self.assertNotIn("たとたん", recall)
        self.assertIn("N2", recall.split("\n")[-2].split("\t")[-1])
        cloze = anki.grammar_cloze_tsv("N2")
        self.assertGreater(len([l for l in cloze.split("\n") if l.startswith("jsh-")]), 16)
        r = self.client.get(reverse("study:export_download", args=["grammar"]))
        self.assertIn("jsh-n2-grammar-", r["Content-Disposition"])
        self.assertIn("あげく", r.content.decode("utf-8"))

    def test_word_list_keeps_other_level_words_and_tags_them(self):
        n3 = Vocabulary.objects.create(level="N3", word="観察", reading="かんさつ", meaning_en="observation")
        data = {"words": [{"word": "観察", "reading": "かんさつ", "book": True},
                          {"word": "掲示", "reading": "けいじ", "meaning_en": "notice; posting", "book": True}]}
        report = {"words_created": 0, "words_updated": 0}
        for _ in range(2):
            loader.load_wordlist(data, report, "N2")
        n3.refresh_from_db()
        self.assertEqual((n3.level, n3.meaning_en), ("N3", "observation"))
        self.assertTrue(n3.tags.filter(name="book-n2").exists())
        new = Vocabulary.objects.get(word="掲示")
        self.assertEqual(new.level, "N2")
        self.assertTrue(new.tags.filter(name="book-n2").exists())
        self.assertEqual(Vocabulary.objects.filter(word="掲示").count(), 1)
