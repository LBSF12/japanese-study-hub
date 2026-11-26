import json
import re

from django.test import TestCase
from django.urls import reverse

from study.models import GrammarExample, GrammarPoint
from study.planner import plan_today
from study.models import StudySettings
from vocab.models import Vocabulary, WordMark


class WordGridTests(TestCase):
    def setUp(self):
        self.a = Vocabulary.objects.create(level="N3", word="調べる", reading="しらべる", meaning_en="to look into")
        self.b = Vocabulary.objects.create(level="N3", word="経験", reading="けいけん", meaning_en="experience")
        self.c = Vocabulary.objects.create(level="N3", word="普段", reading="ふだん", meaning_en="usually")
        self.url = reverse("vocab:list") + "?level=N3"

    def mark(self, word, state):
        return self.client.post(reverse("vocab:mark", args=[word.pk]), {"state": state},
                                HTTP_X_REQUESTED_WITH="fetch")

    def test_grid_shows_all_words_on_one_page_with_marks(self):
        WordMark.objects.create(vocabulary=self.b, known=True)
        r = self.client.get(self.url)
        self.assertContains(r, 'class="word-tile"', count=3)
        self.assertContains(r, f'data-id="{self.b.pk}" data-mark="known"')
        self.assertEqual(r.context["marks"], {"known": 1, "unknown": 0, "unmarked": 2})
        self.assertNotContains(r, "to look into")  # tiles show only the Japanese

    def test_mark_change_and_clear(self):
        self.assertEqual(self.mark(self.a, "unknown").json(), {"id": self.a.pk, "state": "unknown"})
        self.assertFalse(WordMark.objects.get(vocabulary=self.a).known)
        self.mark(self.a, "known")
        self.assertTrue(WordMark.objects.get(vocabulary=self.a).known)
        self.assertEqual(WordMark.objects.count(), 1)
        self.mark(self.a, "clear")
        self.assertFalse(WordMark.objects.exists())
        self.assertEqual(self.mark(self.a, "bogus").status_code, 400)
        self.assertEqual(self.client.get(reverse("vocab:mark", args=[self.a.pk])).status_code, 405)

    def test_reset_only_touches_filtered_words(self):
        self.mark(self.a, "known")
        self.mark(self.b, "unknown")
        self.client.post(reverse("vocab:reset_marks"), {"querystring": "level=N3&q=経験"})
        self.assertEqual(list(WordMark.objects.values_list("vocabulary", flat=True)), [self.a.pk])
        self.client.post(reverse("vocab:reset_marks"), {"querystring": "level=N3"})
        self.assertFalse(WordMark.objects.exists())

    def test_peek_shows_details_and_finds_an_app_sentence(self):
        point = GrammarPoint.objects.create(key="x", pattern="てみる")
        GrammarExample.objects.create(point=point, ja="{辞書|じしょ}で[[調べて]]みる。", en="Look it up in a dictionary.")
        r = self.client.get(reverse("vocab:peek", args=[self.a.pk]))
        self.assertContains(r, "しらべる")
        self.assertContains(r, "to look into")
        self.assertContains(r, "Look it up in a dictionary.")
        self.assertContains(r, "grammar example (てみる)")
        self.assertContains(self.client.get(reverse("vocab:peek", args=[self.c.pk])), "No example sentence yet")

    def test_export_by_mark(self):
        self.mark(self.b, "unknown")
        r = self.client.get(reverse("vocab:export"), {"download": "1", "level": "N3", "mark": "unknown"})
        body = r.content.decode("utf-8")
        self.assertIn("経験", body)
        self.assertNotIn("普段", body)

    def test_today_skips_known_words_and_starts_with_dont_know(self):
        self.mark(self.a, "known")
        self.mark(self.c, "unknown")
        settings = StudySettings.load()
        plan = plan_today(settings=settings)
        ids = [i["id"] for i in plan["queue"] if i["t"] == "learn_vocab"]
        self.assertNotIn(self.a.pk, ids)
        self.assertEqual(ids[0], self.c.pk)


class PhonePageTests(TestCase):
    def test_download_is_one_self_contained_file_with_filtered_words_and_marks(self):
        a = Vocabulary.objects.create(level="N3", word="経験", reading="けいけん", meaning_en="experience",
                                      example_ja="</script><b>x</b>")
        Vocabulary.objects.create(level="N4", word="普段", reading="ふだん", meaning_en="usually")
        WordMark.objects.create(vocabulary=a, known=True)
        r = self.client.get(reverse("vocab:phone_page"), {"level": "N3"})
        self.assertEqual(r.status_code, 200)
        self.assertIn('attachment; filename="japanese-words-', r["Content-Disposition"])
        body = r.content.decode("utf-8")
        raw = re.search(r'<script id="words-data" type="application/json">(.*?)</script>', body, re.S).group(1)
        data = json.loads(raw)
        self.assertEqual([(w["w"], w["mk"]) for w in data], [("経験", "k")])  # filters apply; app marks included
        self.assertNotIn("</script><b>", body)  # data is escaped inside the script tag
        self.assertNotIn("<link", body)  # nothing loaded from elsewhere: works offline
        self.assertNotIn('src="http', body)
