from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from vocab import importer
from vocab.models import ImportBatch, ReviewState, SavedWord, Vocabulary

HEADER = "level,word,reading,meaning_en,example_ja,example_en,tags,bunpro_url\n"


def preview(text, default_level="", delimiter=","):
    rows = importer.parse_rows(text, delimiter)
    mapping = importer.guess_mapping(rows[0][1])
    return importer.build_preview(text, delimiter, mapping, True, default_level)


class DecodeAndTypeTests(TestCase):
    def test_utf8_bom_is_accepted(self):
        text = importer.decode_upload("﻿word,meaning_en\n猫,cat\n".encode("utf-8"))
        self.assertTrue(text.startswith("word"))

    def test_non_utf8_is_rejected_with_advice(self):
        with self.assertRaisesMessage(importer.ImportFileError, "not valid UTF-8"):
            importer.decode_upload("word\n猫\n".encode("shift_jis"))

    def test_binary_is_rejected(self):
        with self.assertRaises(importer.ImportFileError):
            importer.decode_upload(b"\x89PNG\x00\x00")

    def test_extension_checked(self):
        with self.assertRaises(importer.ImportFileError):
            importer.check_extension("list.xlsx")
        self.assertEqual(importer.check_extension("LIST.TSV"), ".tsv")

    def test_delimiter_detection(self):
        self.assertEqual(importer.detect_delimiter("a.tsv", "a,b"), "\t")
        self.assertEqual(importer.detect_delimiter("a.txt", "word\tmeaning"), "\t")
        self.assertEqual(importer.detect_delimiter("a.csv", "word,meaning"), ",")


class MappingTests(TestCase):
    def test_guess_mapping_uses_aliases(self):
        mapping = importer.guess_mapping(["Kanji", "Kana", "English", "JLPT"])
        self.assertEqual(mapping["word"], 0)
        self.assertEqual(mapping["reading"], 1)
        self.assertEqual(mapping["meaning_en"], 2)
        self.assertEqual(mapping["level"], 3)
        self.assertIsNone(mapping["bunpro_url"])


class ValidationTests(TestCase):
    def test_missing_optional_fields_are_fine(self):
        p = preview("word,meaning_en\n猫,cat\n", default_level="N5")
        self.assertEqual(p.counts["new"], 1)
        self.assertEqual(p.rows[0].data["reading"], "")

    def test_required_and_level_errors(self):
        p = preview(HEADER + "N9,猫,ねこ,cat,,,,\nN3,,ねこ,cat,,,,\nN3,犬,いぬ,,,,,\n,鳥,とり,bird,,,,\n")
        errors = [r.errors for r in p.rows]
        self.assertIn("Level 'N9' is not one of N5, N4, N3, N2, N1.", errors[0])
        self.assertIn("Word is required.", errors[1])
        self.assertIn("Meaning (English) is required.", errors[2])
        self.assertTrue(any("Level is missing" in e for e in errors[3]))
        self.assertEqual(p.counts["error"], 4)

    def test_level_normalization(self):
        p = preview(HEADER + "n3,猫,ねこ,cat,,,,\n3,犬,いぬ,dog,,,,\n")
        self.assertEqual([r.data["level"] for r in p.rows], ["N3", "N3"])

    def test_bunpro_url_must_be_bunpro_https(self):
        p = preview(HEADER + "N3,猫,ねこ,cat,,,,http://bunpro.jp/x\nN3,犬,いぬ,dog,,,,https://evil.example/x\n"
                    "N3,鳥,とり,bird,,,,https://bunpro.jp/vocabs/1\n")
        self.assertEqual([r.status for r in p.rows], ["error", "error", "new"])

    def test_too_long_field(self):
        p = preview(HEADER + "N3," + "長" * 101 + ",,x,,,,\n")
        self.assertTrue(any("too long" in e for e in p.rows[0].errors))

    def test_line_numbers_account_for_multiline_cells(self):
        p = preview(HEADER + 'N3,猫,ねこ,cat,"line1\nline2",,,\nN3,,x,y,,,,\n')
        self.assertEqual(p.rows[1].line, 4)

    def test_tags_split(self):
        self.assertEqual(importer.parse_tags("a, b;c  d、a"), ["a", "b", "c", "d"])


class DuplicateTests(TestCase):
    def setUp(self):
        self.existing = Vocabulary.objects.create(level="N3", word="経験", reading="けいけん", meaning_en="experience")

    def test_duplicate_within_file_is_skipped(self):
        p = preview(HEADER + "N3,猫,ねこ,cat,,,,\nN3,猫,ねこ,cat again,,,,\n")
        self.assertEqual([r.status for r in p.rows], ["new", "duplicate"])
        self.assertIn("line 2", p.rows[1].warnings[0])

    def test_match_existing_unchanged(self):
        p = preview(HEADER + "N3,経験,けいけん,experience,,,,\n")
        self.assertEqual(p.rows[0].status, "unchanged")

    def test_update_preview_shows_changes_and_keeps_blank_fields(self):
        self.existing.example_ja = "既存の例文"
        self.existing.save()
        p = preview(HEADER + "N3,経験,けいけん,\"experience, practice\",,,tagged,\n")
        row = p.rows[0]
        self.assertEqual(row.status, "update")
        self.assertEqual(row.changes["meaning_en"], ("experience", "experience, practice"))
        self.assertNotIn("example_ja", row.changes)  # blank never erases
        self.assertIn("tags", row.changes)

    def test_same_word_different_reading_warns(self):
        p = preview(HEADER + "N3,経験,きょうけん,something,,,,\n")
        self.assertEqual(p.rows[0].status, "new")
        self.assertIn("Possible duplicate", p.rows[0].warnings[0])

    def test_unicode_normalization_matches(self):
        # Decomposed "が" (か + combining dakuten) should match composed form.
        Vocabulary.objects.create(level="N3", word="外国", reading="がいこく", meaning_en="foreign country")
        decomposed = "がいこく"
        p = preview(HEADER + f"N3,外国,{decomposed},foreign country,,,,\n")
        self.assertEqual(p.rows[0].status, "unchanged")


class ApplyTests(TestCase):
    def make_batch(self, text, **kw):
        rows = importer.parse_rows(text, ",")
        return ImportBatch.objects.create(original_filename="t.csv", raw_text=text, delimiter=",",
                                          mapping=importer.guess_mapping(rows[0][1]),
                                          status=ImportBatch.STATUS_MAPPED, **kw)

    def test_apply_creates_updates_and_preserves_progress(self):
        vocab = Vocabulary.objects.create(level="N3", word="経験", reading="けいけん", meaning_en="experience")
        ReviewState.objects.create(vocabulary=vocab, interval_days=7, repetitions=3, due_at=timezone.now())
        SavedWord.objects.create(vocabulary=vocab)
        uid = vocab.uid
        batch = self.make_batch(HEADER + "N3,経験,けいけん,experience; practice,,,demo,\nN3,猫,ねこ,cat,,,demo pet,\n"
                                         "N3,,x,bad,,,,\n")
        counts = importer.apply_batch(batch)
        self.assertEqual(counts, {"created": 1, "updated": 1, "skipped": 0, "errors": 1})
        vocab.refresh_from_db()
        self.assertEqual(vocab.uid, uid)
        self.assertEqual(vocab.meaning_en, "experience; practice")
        self.assertEqual(vocab.review_state.interval_days, 7)
        self.assertTrue(SavedWord.objects.filter(vocabulary=vocab).exists())
        cat = Vocabulary.objects.get(word="猫")
        self.assertEqual(sorted(t.name for t in cat.tags.all()), ["demo", "pet"])
        batch.refresh_from_db()
        self.assertEqual(batch.status, ImportBatch.STATUS_APPLIED)

    def test_apply_without_updates(self):
        Vocabulary.objects.create(level="N3", word="経験", reading="けいけん", meaning_en="experience")
        batch = self.make_batch(HEADER + "N3,経験,けいけん,changed,,,,\n")
        counts = importer.apply_batch(batch, include_updates=False)
        self.assertEqual(counts["updated"], 0)
        self.assertEqual(Vocabulary.objects.get(word="経験").meaning_en, "experience")

    def test_batch_cannot_be_applied_twice(self):
        batch = self.make_batch(HEADER + "N3,猫,ねこ,cat,,,,\n")
        importer.apply_batch(batch)
        with self.assertRaises(importer.BatchAlreadyApplied):
            importer.apply_batch(batch)
        self.assertEqual(Vocabulary.objects.count(), 1)


class ImportViewTests(TestCase):
    def upload(self, name, content, **extra):
        data = {"file": SimpleUploadedFile(name, content), "has_header": "on", **extra}
        return self.client.post(reverse("vocab:import_upload"), data)

    def test_full_flow(self):
        response = self.upload("../../etc/passwd.csv", (HEADER + "N3,猫,ねこ,cat,,,,\n").encode())
        batch = ImportBatch.objects.get()
        self.assertEqual(batch.original_filename, "passwd.csv")  # path components stripped
        self.assertRedirects(response, reverse("vocab:import_mapping", args=[batch.pk]))
        mapping = {name: (str(i) if i is not None else "")
                   for name, i in importer.guess_mapping(HEADER.strip().split(",")).items()}
        response = self.client.post(reverse("vocab:import_mapping", args=[batch.pk]), mapping)
        self.assertRedirects(response, reverse("vocab:import_preview", args=[batch.pk]))
        response = self.client.get(reverse("vocab:import_preview", args=[batch.pk]) + "?show=all")
        self.assertContains(response, "猫")
        self.assertEqual(Vocabulary.objects.count(), 0)  # preview writes nothing
        self.client.post(reverse("vocab:import_preview", args=[batch.pk]), {"include_updates": "on"})
        self.assertEqual(Vocabulary.objects.count(), 1)

    def test_mapping_requires_word_and_unique_columns(self):
        self.upload("a.csv", (HEADER + "N3,猫,ねこ,cat,,,,\n").encode())
        batch = ImportBatch.objects.get()
        response = self.client.post(reverse("vocab:import_mapping", args=[batch.pk]),
                                    {"level": "0", "word": "", "meaning_en": "0"})
        self.assertContains(response, "This field is required")
        self.assertContains(response, "already mapped")

    def test_rejects_wrong_type(self):
        response = self.upload("words.xlsx", b"PK\x03\x04")
        self.assertContains(response, "Unsupported file type")
        self.assertFalse(ImportBatch.objects.exists())

    @override_settings(JSH_MAX_UPLOAD_BYTES=10)
    def test_rejects_oversized_file(self):
        response = self.upload("a.csv", b"word,meaning_en\nneko,cat\n")
        self.assertContains(response, "the limit is")
        self.assertFalse(ImportBatch.objects.exists())

    def test_rejects_non_utf8(self):
        response = self.upload("a.csv", "word,meaning_en\n猫,cat\n".encode("cp932"))
        self.assertContains(response, "not valid UTF-8")
