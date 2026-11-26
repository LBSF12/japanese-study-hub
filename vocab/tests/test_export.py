import csv
import io

from django.test import TestCase
from django.urls import reverse

from vocab import export
from vocab.models import SavedWord, Tag, Vocabulary


class CleanFieldTests(TestCase):
    def test_tabs_newlines_and_html(self):
        self.assertEqual(export.clean_field("a\tb\r\nc<d>&"), "a b<br>c&lt;d&gt;&amp;")

    def test_formula_prefix(self):
        for value in ("=SUM(A1)", "+1", "-x", "@cmd"):
            self.assertTrue(export.clean_field(value).startswith("'"))
            self.assertFalse(export.clean_field(value, spreadsheet_safe=False).startswith("'"))
        self.assertEqual(export.clean_field("経験"), "経験")

    def test_tag_spaces(self):
        self.assertEqual(export.anki_tag("verb group 1"), "verb_group_1")


class BuildTsvTests(TestCase):
    def setUp(self):
        self.v = Vocabulary.objects.create(
            level="N3", word="経験", reading="けいけん", meaning_en="=experience",
            example_ja="一行目\n二行目", example_en="tab\there", bunpro_url="https://bunpro.jp/x",
        )
        self.v.tags.add(Tag.objects.create(name="my list"))

    def test_structure(self):
        text = export.build_tsv(Vocabulary.objects.all())
        lines = text.split("\n")
        self.assertEqual(lines[0], "#separator:tab")
        self.assertEqual(lines[1], "#html:true")
        self.assertEqual(lines[2], "#guid column:1")
        self.assertTrue(lines[3].startswith("#columns:ID\tWord"))
        self.assertEqual(lines[4], f"#tags column:{len(export.COLUMNS)}")
        self.assertEqual(lines[-1], "")
        rows = [line for line in lines if line and not line.startswith("#")]
        self.assertEqual(len(rows), 1)  # embedded newline did not split the note
        fields = dict(zip(export.COLUMNS, rows[0].split("\t")))
        self.assertEqual(len(rows[0].split("\t")), len(export.COLUMNS))
        self.assertEqual(fields["ID"], f"jsh-vocab-{self.v.uid}")
        self.assertEqual(fields["Word"], "経験")
        self.assertEqual(fields["Meaning"], "'=experience")
        self.assertEqual(fields["ExampleJa"], "一行目<br>二行目")
        self.assertEqual(fields["ExampleEn"], "tab here")
        self.assertEqual(fields["SourceURL"], "https://bunpro.jp/x")
        self.assertEqual(fields["Tags"], "japanese-study-hub N3 my_list")

    def test_furigana_markup_is_made_readable(self):
        self.v.example_ja = "{配|くば}る[[資料]]"
        self.v.save()
        row = [l for l in export.build_tsv(Vocabulary.objects.all()).split("\n") if l.startswith("jsh-")][0]
        self.assertEqual(dict(zip(export.COLUMNS, row.split("\t")))["ExampleJa"], "配（くば）る資料")

    def test_stable_id_is_unchanged_across_exports(self):
        first = export.build_tsv(Vocabulary.objects.all())
        second = export.build_tsv(Vocabulary.objects.all())
        self.assertEqual(first, second)

    def test_parses_as_tsv(self):
        body = "\n".join(l for l in export.build_tsv(Vocabulary.objects.all()).split("\n") if not l.startswith("#"))
        rows = list(csv.reader(io.StringIO(body), delimiter="\t", quoting=csv.QUOTE_NONE))
        self.assertEqual(len(rows[0]), len(export.COLUMNS))


class ExportViewTests(TestCase):
    def setUp(self):
        self.a = Vocabulary.objects.create(level="N3", word="経験", reading="けいけん", meaning_en="experience")
        self.b = Vocabulary.objects.create(level="N2", word="把握", reading="はあく", meaning_en="grasp")

    def test_filtered_download(self):
        r = self.client.get(reverse("vocab:export"), {"download": "1", "level": "N3", "spreadsheet_safe": "on"})
        self.assertEqual(r["Content-Type"], "text/tab-separated-values; charset=utf-8")
        self.assertIn("attachment;", r["Content-Disposition"])
        body = r.content.decode("utf-8")
        self.assertIn("経験", body)
        self.assertNotIn("把握", body)

    def test_saved_filter(self):
        SavedWord.objects.create(vocabulary=self.b)
        body = self.client.get(reverse("vocab:export"), {"download": "1", "saved": "on"}).content.decode()
        self.assertIn("把握", body)
        self.assertNotIn("経験", body)

    def test_selected_ids(self):
        r = self.client.post(reverse("vocab:export"), {"ids": [str(self.b.pk)]})
        body = r.content.decode()
        self.assertIn("把握", body)
        self.assertNotIn("経験", body)

    def test_no_selection_redirects(self):
        r = self.client.post(reverse("vocab:export"), {})
        self.assertEqual(r.status_code, 302)
