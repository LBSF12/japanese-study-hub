"""Mock exam tests with a small made-up exam (no real past-paper content)."""
import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from mock import extract, loader
from mock.models import MockAttempt, MockExam, MockQuestion

SAMPLE = {
    "format": 1, "level": "N3", "year": 2099, "month": 7, "title": "test",
    "sources": {"paper": "N3/2099.07/paper.pdf", "audio": "N3/2099.07/a.mp3"},
    "sections": [
        {"kind": "vocab", "mondai": [{"number": 1, "instruction": "＿の ことばの よみかた", "questions": [
            {"number": 1, "prompt": "[[東]]の ほう", "choices": ["きた", "にし", "みなみ", "ひがし"], "answer": 4},
            {"number": 2, "prompt": "[[雨]]が ふる", "choices": ["あめ", "ゆき", "かぜ", "くも"], "answer": 1}]}]},
        {"kind": "grammar_reading", "mondai": [{"number": 4, "type": "reading_short", "instruction": "読んで答えなさい",
            "passages": [{"id": "1", "text": "きのうは雨でした。\n\nでも楽しかった。"}],
            "questions": [{"number": 20, "prompt": "どうでしたか。", "choices": ["楽しい", "つまらない", "こわい", "ねむい"],
                           "answer": 1, "passage": "1"}]}]},
        {"kind": "listening", "mondai": [{"number": 1, "instruction": "聞いてください", "questions": [
            {"number": 1, "prompt": "", "choices": [], "image_choices": True, "answer": 3, "page": 20,
             "script": "男：どれですか。"}]}]},
    ],
}


class MockTmpMixin:
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "exams" / "N3" / "2099.07").mkdir(parents=True)
        (self.tmp / "exams" / "N3" / "2099.07" / "paper.pdf").write_bytes(b"%PDF-1.4 test")
        (self.tmp / "exams" / "N3" / "2099.07" / "a.mp3").write_bytes(bytes(range(256)) * 4)
        (self.tmp / "data" / "exams" / "N3").mkdir(parents=True)
        ov = override_settings(EXAMS_DIR=self.tmp / "exams", MOCK_DIR=self.tmp / "data" / "exams",
                               DATA_DIR=self.tmp / "data", JSH_AI_FAKE=True)
        ov.enable()
        self.addCleanup(ov.disable)
        self.file = self.tmp / "data" / "exams" / "N3" / "n3-2099-07.json"
        self.file.write_text(json.dumps(SAMPLE, ensure_ascii=False), encoding="utf-8")


class LoaderTests(MockTmpMixin, TestCase):
    def test_load_and_reload_keeps_attempts(self):
        exam, warnings = loader.load_file(self.file)
        self.assertEqual(exam.slug, "n3-2099-07")
        self.assertEqual(exam.total_questions, 4)
        # Old-format "grammar_reading" is split by 問題 type.
        self.assertEqual([s.kind for s in exam.sections.all()], ["vocab", "reading", "listening"])
        sec = exam.sections.get(kind="vocab")
        att = MockAttempt.objects.create(section=sec, answers={"1.1": 4})
        loader.load_file(self.file)
        self.assertTrue(MockAttempt.objects.filter(pk=att.pk).exists())
        self.assertEqual(MockQuestion.objects.count(), 4)

    def test_check_rejects_bad_answers(self):
        bad = json.loads(json.dumps(SAMPLE))
        bad["sections"][0]["mondai"][0]["questions"][0]["answer"] = 9
        errors, _ = loader.check(bad)
        self.assertTrue(errors)
        bad["sections"][0]["mondai"][0]["questions"][0]["answer"] = None
        errors, warnings = loader.check(bad)
        self.assertFalse(errors)
        self.assertTrue(any("no answer" in w for w in warnings))


class ExamFlowTests(MockTmpMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.exam, _ = loader.load_file(self.file)

    def test_list_detail_take_submit_result(self):
        self.assertContains(self.client.get(reverse("mock:list") + "?level=N3"), "2099")
        self.assertContains(self.client.get(reverse("mock:detail", args=["n3-2099-07"])), "Practice")
        resp = self.client.post(reverse("mock:start", args=["n3-2099-07", "vocab"]), {"mode": "test"})
        att = MockAttempt.objects.get()
        self.assertRedirects(resp, reverse("mock:take", args=[att.pk]))
        page = self.client.get(reverse("mock:take", args=[att.pk]))
        self.assertContains(page, "exam-data")
        self.assertContains(page, "target-word")
        self.assertNotIn('"answer"', page.content.decode())  # test mode never sends the key to the page
        save = self.client.post(reverse("mock:save", args=[att.pk]), json.dumps({"answers": {"1.1": 4, "1.2": 3},
                                "secondsUsed": 90}), content_type="application/json")
        self.assertEqual(save.status_code, 200)
        done = self.client.post(reverse("mock:submit", args=[att.pk]), "{}", content_type="application/json")
        att.refresh_from_db()
        self.assertEqual((att.score, att.total, att.seconds_used), (1, 2, 90))
        self.assertIsNotNone(att.finished_at)
        self.assertEqual((att.points, att.max_points), (1, 2))
        result = self.client.get(done.json()["url"])
        self.assertContains(result, "1</strong> / 2")
        self.assertContains(result, "Ask AI why")

    def test_practice_mode_sends_answers_and_reset_clears(self):
        self.client.post(reverse("mock:start", args=["n3-2099-07", "reading"]), {"mode": "practice"})
        att = MockAttempt.objects.get()
        self.assertEqual(att.mode, "practice")
        page = self.client.get(reverse("mock:take", args=[att.pk])).content.decode()
        self.assertIn('"answer": 1', page)
        self.client.post(reverse("mock:submit", args=[att.pk]), json.dumps({"answers": {"4.20": 1}}),
                         content_type="application/json")
        att.refresh_from_db()
        self.assertEqual((att.points, att.max_points), (3, 3))  # short reading weighs 3
        detail = self.client.get(reverse("mock:detail", args=["n3-2099-07"]))
        self.assertContains(detail, "3 ÷ 3 × 60 = 60")
        self.client.post(reverse("mock:reset", args=["n3-2099-07"]))
        self.assertFalse(MockAttempt.objects.exists())

    def test_scoring_report(self):
        from mock import scoring
        sec = self.exam.sections.get(kind="vocab")
        MockAttempt.objects.create(section=sec, answers={"1.1": 4, "1.2": 1}, finished_at="2099-01-01T00:00Z",
                                   points=2, max_points=2)
        rep = scoring.exam_report(self.exam)
        lang = rep["groups"][0]
        self.assertEqual((lang["code"], lang["scaled"], lang["minimum"]), ("language", 60, 19))
        self.assertFalse(rep["complete"])
        self.assertEqual(rep["pass_mark"], 95)

    def test_explain_mock_question(self):
        q = MockQuestion.objects.get(mondai__section__kind="vocab", number=1)
        resp = self.client.post(reverse("mock:explain", args=[q.pk]), {"chosen": "2"})
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text", resp.json())

    def test_audio_supports_ranges_and_paths_are_confined(self):
        resp = self.client.get(reverse("mock:audio", args=["n3-2099-07"]), HTTP_RANGE="bytes=10-19")
        self.assertEqual(resp.status_code, 206)
        self.assertEqual(b"".join(resp.streaming_content), bytes(range(10, 20)))
        self.assertEqual(resp["Content-Range"], "bytes 10-19/1024")
        MockExam.objects.filter(pk=self.exam.pk).update(paper_pdf="../../secret.txt")
        self.assertEqual(self.client.get(reverse("mock:paper", args=["n3-2099-07"])).status_code, 404)


class ExtractTests(MockTmpMixin, TestCase):
    def test_discover_classifies_files(self):
        d = self.tmp / "exams" / "N3" / "2099.07" / "答案解析和听力原文"
        d.mkdir()
        (d / "2099年07月N3答案解析+听力原文.pdf").write_bytes(b"%PDF")
        (d / "2099年07月N3阅读译文.pdf").write_bytes(b"%PDF")
        papers = extract.discover()
        self.assertEqual(len(papers), 1)
        p = papers[0]
        self.assertEqual((p.slug, p.paper.name, p.audio.name), ("n3-2099-07", "paper.pdf", "a.mp3"))
        self.assertEqual(len(p.answers), 1)
        self.assertEqual(len(p.scripts), 1)

    def test_discover_kanji_dated_folders_and_photo_keys(self):
        d = self.tmp / "exams" / "N3" / "2098年12月"
        (d / "答案").mkdir(parents=True)
        (d / "2098年12月N3.pdf").write_bytes(b"%PDF")
        (d / "答案" / "2098年12月N3答案.jpg").write_bytes(b"jpg")
        p = next(x for x in extract.discover() if x.slug == "n3-2098-12")
        self.assertEqual([a.suffix for a in p.answers], [".jpg"])

    def test_listening_timing_is_checked_applied_and_sent_to_the_page(self):
        data = json.loads(self.file.read_text(encoding="utf-8"))
        timing = {"duration": 4.0, "mondai": [{"number": 1, "intro_start": 0.5,
                                                "questions": [{"number": 1, "start": 1.0, "end": 3.5}]}]}
        with mock.patch("ai.gemini.generate", return_value={"clips": ["1番。男の人と…"]}) as gen:
            checked = extract.check_timing(self.tmp / "exams" / "N3" / "2099.07" / "a.mp3", timing, log=lambda *_: None)
        self.assertEqual(checked, {(1, 1): True})
        self.assertEqual(len(gen.call_args.kwargs["inline"]), 1)  # the clip is cut in memory, not saved
        extract.apply_timing(data, timing, checked)
        q = extract._listening(data)["mondai"][0]["questions"][0]
        self.assertEqual((q["audio_start"], q["audio_end"], q["audio_checked"]), (1.0, 3.5, True))
        self.file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        loader.load_file(self.file)
        self.client.post(reverse("mock:start", args=["n3-2099-07", "listening"]), {"mode": "practice"})
        page = self.client.get(reverse("mock:take", args=[MockAttempt.objects.get().pk])).content.decode()
        self.assertIn('"audioStart": 1.0', page)
        self.assertIn('id="ascript"', page)  # transcript button in practice

    def test_build_splits_sections_and_matches_answers(self):
        p = extract.discover()[0]
        language = {"mondai": [
            {"booklet": "first", "number": 1, "type": "kanji_reading", "instruction": "i",
             "questions": [{"number": 1, "prompt": "[[東]]", "choices": ["a", "b", "c", "d"]}]},
            {"booklet": "second", "number": 1, "type": "grammar_form", "instruction": "g",
             "questions": [{"number": 1, "prompt": "（　）", "choices": ["a", "b", "c", "d"]}]}]}
        listening = {"mondai": [{"booklet": "listening", "number": 1, "type": "listening", "instruction": "l",
                                 "questions": [{"number": 1, "prompt": "", "choices": [], "image_choices": True}]}]}
        answers = {"answers": [{"booklet": "first", "mondai": 1, "number": 1, "answer": 2},
                               {"booklet": "second", "mondai": 1, "number": 1, "answer": 3},
                               {"booklet": "listening", "mondai": 1, "number": 1, "answer": 4}]}
        data = extract.build(p, language, {"mondai": []}, listening, answers)
        kinds = {s["kind"]: s for s in data["sections"]}
        self.assertEqual(kinds["vocab"]["mondai"][0]["questions"][0]["answer"], 2)
        self.assertEqual(kinds["grammar"]["mondai"][0]["questions"][0]["answer"], 3)
        self.assertEqual(kinds["listening"]["mondai"][0]["questions"][0]["answer"], 4)
        self.assertEqual(loader.check(data)[0], [])

    def test_importer_uses_cache_and_writes_json(self):
        p = extract.discover()[0]
        part = {"mondai": [{"booklet": "first", "number": 1, "type": "context", "instruction": "x",
                            "questions": [{"number": 1, "prompt": "（　）", "choices": ["a", "b", "c", "d"]}]}]}
        with mock.patch("ai.gemini.generate", return_value=part) as gen:
            path = extract.Importer(p, log=lambda *_: None).run()
            extract.Importer(p, log=lambda *_: None).run()
        self.assertEqual(gen.call_count, 3)  # language, reading, listening (no answer key in this folder); cached after
        self.assertTrue(Path(path).is_file())


class UploadTests(MockTmpMixin, TestCase):
    def post(self, **files):
        from django.core.files.uploadedfile import SimpleUploadedFile as F
        data = {"level": "N1", "year": "2024", "month": "12"}
        data.update({k: [F(n, b) for n, b in v] for k, v in files.items()})
        return self.client.post(reverse("mock:upload"), data)

    def test_upload_saves_files_in_the_layout_discover_reads(self):
        resp = self.post(paper=[("whatever.pdf", b"%PDF-1.7 x")], audio=[("a.mp3", b"ID3\x04" + b"\0" * 50)],
                         answers=[("key.jpg", b"\xff\xd8\xff\xe0 x"), ("key2.pdf", b"%PDF-1.4 y")],
                         scripts=[("s.pdf", b"%PDF-1.4 z")])
        self.assertEqual(resp.status_code, 302)
        paper = next(p for p in extract.discover("N1") if p.slug == "n1-2024-12")
        self.assertTrue(paper.paper and paper.audio)
        self.assertEqual((len(paper.answers), len(paper.scripts)), (2, 1))
        self.assertIn("uploaded", str(paper.folder))

    def test_fake_files_and_duplicates_are_refused(self):
        self.post(paper=[("paper.pdf", b"MZ\x90\x00 not a pdf")])
        self.assertFalse(any(p.slug == "n1-2024-12" for p in extract.discover("N1")))
        self.post(paper=[("p.pdf", b"%PDF-1.7")])
        resp = self.post(paper=[("p.pdf", b"%PDF-1.7 other")])
        self.assertIn("already", " ".join(m.message for m in resp.wsgi_request._messages))
        self.assertEqual(len(list((self.tmp / "exams" / "N1" / "uploaded").iterdir())), 1)  # nothing replaced

    def test_user_file_names_never_reach_the_disk(self):
        self.post(paper=[("..\..\evil.pdf", b"%PDF-1.7")])
        names = [f.name for f in (self.tmp / "exams").rglob("*") if f.is_file()]
        self.assertNotIn("evil.pdf", names)
        self.assertIn("2024年12月N1真题.pdf", names)
