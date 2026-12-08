"""Load prepared content (study/content/*.json) idempotently, with validation.

* Two levels: N3 content in study/content/*.json, N2 content in study/content/n2/*.json
  (personal word lists: private_data/content/wordlist.json and wordlist_n2.json).
* Grammar points are matched by (level, key), passages/exercises by slug, words by (level, word, reading).
* Exercise choices are updated in place by label, so past answers keep their link.
* Anything failing validation is saved as status=draft (hidden) and reported — never published.
* Review progress (Card, ReviewEvent) is never read or changed here.
"""

import json
import re
from pathlib import Path

from django.conf import settings
from django.db import transaction

from vocab.models import Tag, Vocabulary

from .models import Exercise, ExerciseChoice, GrammarExample, GrammarPoint, ReadingPassage
from .templatetags.jtext import RUBY_RE, TARGET_RE, plain_text

CONTENT_DIR = Path(__file__).resolve().parent / "content"
PRIVATE_CONTENT_DIR = Path(settings.DATA_DIR) / "content"
GAP = "（　）"
SEED_MARK = "Japanese Study Hub seed"


def validate_exercise(spec, passage_text=None):
    problems = []
    choices = spec.get("choices", [])
    if not 2 <= len(choices) <= 4:
        problems.append("needs 2–4 choices")
    if sum(1 for c in choices if c.get("correct")) != 1:
        problems.append("needs exactly one correct choice")
    if any(not (c.get("why") or "").strip() for c in choices):
        problems.append("every choice needs a 'why'")
    if len({c["label"] for c in choices}) != len(choices):
        problems.append("duplicate choice labels")
    if not (spec.get("clue") or "").strip():
        problems.append("missing clue explanation")
    kind = spec["kind"]
    prompt = spec.get("prompt", "")
    if kind in ("gap", "vocab_gap") and prompt.count(GAP) != 1:
        problems.append("gap prompt must contain （　） exactly once")
    if kind == "order":
        if prompt.count("★") != 1:
            problems.append("order prompt must contain ★ once")
        if not spec.get("full_sentence"):
            problems.append("order question needs full_sentence")
    if kind == "vocab_reading":
        targets = TARGET_RE.findall(prompt)
        if len(targets) != 1:
            problems.append("reading question needs exactly one [[target]]")
        elif RUBY_RE.search(targets[0]):
            problems.append("target must not carry furigana (it would reveal the answer)")
        correct = next((c for c in choices if c.get("correct")), None)
        if correct and correct["text"] in plain_text(prompt):
            problems.append("the correct reading appears in the prompt")
    if kind == "reading":
        spans = [s for s in (spec.get("evidence") or "").split("\n") if s.strip()]
        if not spans:
            problems.append("reading question needs evidence")
        for s in spans:
            if passage_text is not None and s.strip() not in passage_text:
                problems.append(f"evidence not found in passage: {s[:30]}…")
            if s.count("{") != s.count("}"):
                problems.append("evidence cuts through furigana markup")
    for c in choices:
        if c.get("correct") and kind in ("gap",) and plain_text(c["text"]) in plain_text(prompt).replace(GAP, ""):
            problems.append("the answer already appears in the prompt")
    return problems


def _upsert_exercise(spec, report, *, point=None, word=None, passage=None, order=0, level="N3"):
    problems = validate_exercise(spec, passage.text_ja if passage else None)
    status = "draft" if problems or spec.get("status") == "draft" else "verified"
    if problems:
        report["drafts"].append(f"{spec['slug']}: {'; '.join(problems)}")
    ex, created = Exercise.objects.update_or_create(slug=spec["slug"], defaults={
        "kind": spec["kind"], "grammar_point": point, "vocabulary": word, "passage": passage,
        "instruction": spec.get("instruction", ""), "prompt": spec["prompt"], "hint": spec.get("hint", ""),
        "clue": spec.get("clue", ""), "alt_context_note": spec.get("alt_context_note", ""),
        "full_sentence": spec.get("full_sentence", ""), "evidence": spec.get("evidence", ""),
        "strategy": spec.get("strategy", ""), "provenance": spec.get("provenance", "original"),
        "source_ref": spec.get("source_ref", ""), "status": status, "order": order, "level": level,
    })
    labels = []
    for c in spec.get("choices", []):
        ExerciseChoice.objects.update_or_create(exercise=ex, label=c["label"], defaults={
            "text": c["text"], "is_correct": bool(c.get("correct")), "why": c.get("why", "")})
        labels.append(c["label"])
    ex.choices.exclude(label__in=labels).delete()
    report["exercises_created" if created else "exercises_updated"] += 1
    return ex


def load_grammar(data, report, level="N3"):
    for spec in data["points"]:
        point, created = GrammarPoint.objects.get_or_create(level=level, key=spec["key"],
                                                            defaults={"pattern": spec["pattern"]})
        if created:
            report["warnings"].append(f"{level} {spec['key']}: not in the supplied lists (created as a new point)")
        for field in ("pattern", "pattern_reading", "meaning_en", "formation", "nuance", "contrast_note",
                      "memory_cue", "order"):
            setattr(point, field, spec.get(field, getattr(point, field)))
        point.explanation_source = "original"
        point.save()
        point.examples.all().delete()  # examples are content only; nothing links to them
        for i, ex in enumerate(spec.get("examples", [])):
            if len(TARGET_RE.findall(ex["ja"])) != 1:
                report["warnings"].append(f"{spec['key']} example {i + 1}: should mark exactly one [[target]]")
            GrammarExample.objects.create(point=point, order=i, ja=ex["ja"], en=ex["en"])
        report["points"] += 1
        for j, ex in enumerate(spec.get("exercises", [])):
            _upsert_exercise(ex, report, point=point, order=point.order * 10 + j, level=level)
    for spec in data["points"]:
        if spec.get("contrast_key"):
            GrammarPoint.objects.filter(level=level, key=spec["key"]).update(
                contrast_with=GrammarPoint.objects.filter(level=level, key=spec["contrast_key"]).first())


def load_vocab(data, report, level="N3"):
    exam_tag, _ = Tag.objects.get_or_create(name="exam-2024-12")
    words = {}
    for spec in data["words"]:
        note = (f"{SEED_MARK}: word and reading from JLPT N3 2024-12 vocabulary Q{spec['q']} "
                f"({data['source_file']} p.{spec['page']}); meaning and example are original.")
        word, created = Vocabulary.objects.get_or_create(
            level="N3", word=spec["word"], reading=spec["reading"],
            defaults={"meaning_en": spec["meaning_en"], "source_note": note})
        managed = created or word.source_note.startswith(SEED_MARK)
        for field in ("meaning_en", "example_ja", "example_en", "kanji_note"):
            if managed or not getattr(word, field):
                setattr(word, field, spec.get(field, ""))
        if managed:
            word.source_note = note
        word.save()
        word.tags.add(exam_tag)
        words[spec["word"]] = word
        report["words_created" if created else "words_updated"] += 1
    for i, spec in enumerate(data.get("exercises", [])):
        word = words.get(spec["word"])
        spec = {**spec, "provenance": "original",
                "source_ref": f"Target word from JLPT N3 2024-12 ({data['source_file']}); question is original."}
        _upsert_exercise(spec, report, word=word, order=5000 + i)


WORDLIST_MARK = f"{SEED_MARK} (word list)"
PART_NAMES = {"V": "vocabulary", "G": "grammar", "R": "reading", "L": "listening"}
# Tags per level: in the past papers / in 3+ papers / on a personal list.
WORDLIST_TAGS = {"N3": ("exam-n3", "exam-3plus", "tango"), "N2": ("exam-n2", "exam-n2-3plus", "book-n2")}
LIST_NAMES = {"N3": "on my Tango list", "N2": "in the index of my N2 vocabulary book (新完全マスター語彙 N2)"}


def wordlist_note(spec, level="N3"):
    parts = []
    if spec.get("sessions"):
        n = len(spec["sessions"])
        where = ", ".join(PART_NAMES[p] for p in "VGRL" if p in spec.get("parts", ""))
        parts.append(f"seen in {n} JLPT {level} past paper{'s' if n != 1 else ''} ({', '.join(spec['sessions'])}; {where})")
    if spec.get("tango") or spec.get("book"):
        parts.append(LIST_NAMES[level])
    return (f"{WORDLIST_MARK} {level}: {'; '.join(parts)}. "
            f"Meaning{' and example are' if spec.get('example_ja') else ' is'} original.")


def load_wordlist(data, report, level="N3"):
    """Exam + personal word list. Matches existing words by spelling so nothing is duplicated: a word already
    in the library at another level (e.g. an N2 exam word you have at N3) is only tagged. Words added or
    edited by hand are only tagged too (and get a meaning if they had none)."""
    exam_tag, frequent_tag, list_tag = (Tag.objects.get_or_create(name=n)[0] for n in WORDLIST_TAGS[level])
    for spec in data["words"]:
        note = wordlist_note(spec, level)
        same = Vocabulary.objects.filter(word=spec["word"])  # any level: never add a second copy of a word
        word = same.filter(level=level).first() or same.first()
        created = word is None
        if created:
            word = Vocabulary(level=level, word=spec["word"], reading=spec["reading"])
        # Only words this loader created at this level are rewritten ("WORDLIST_MARK" alone = older N3 notes).
        own_note = word.source_note.startswith(f"{WORDLIST_MARK} {level}:") or (
            level == "N3" and word.source_note.startswith(f"{WORDLIST_MARK}:"))
        managed = created or (word.level == level and own_note)
        if managed:
            word.reading, word.meaning_en, word.source_note = spec["reading"], spec["meaning_en"], note
            word.notes = spec.get("note", "") or word.notes
        elif not word.meaning_en and spec.get("meaning_en"):
            word.meaning_en = spec["meaning_en"]
        if spec.get("example_ja") and (managed or not word.example_ja):
            word.example_ja, word.example_en = spec["example_ja"], spec.get("example_en", "")
        word.save()
        if spec.get("sessions"):
            word.tags.add(exam_tag)
            if len(spec["sessions"]) >= 3:
                word.tags.add(frequent_tag)
        if spec.get("tango") or spec.get("book"):
            word.tags.add(list_tag)
        counter = "words_created" if created else ("words_updated" if word.level == level else "words_other_level")
        report[counter] = report.get(counter, 0) + 1


def load_reading(data, report, level="N3"):
    for spec in data["passages"]:
        passage, _ = ReadingPassage.objects.update_or_create(slug=spec["slug"], defaults={"level": level,
            "title": spec["title"], "kind": spec.get("kind", "essay"), "difficulty": spec.get("difficulty", 1),
            "text_ja": spec["text_ja"], "translation_en": spec.get("translation_en", ""),
            "provenance": spec.get("provenance", "original"), "source_ref": spec.get("source_ref", ""),
            "order": spec.get("order", 0)})
        report["passages"] += 1
        for j, q in enumerate(spec.get("questions", [])):
            _upsert_exercise({**q, "kind": "reading"}, report, passage=passage, order=j, level=level)


LEVEL_DIRS = {"N3": "", "N2": "n2"}  # sub-folder of study/content (and suffix of the private word list)


@transaction.atomic
def load_all(directory=None, levels=("N3", "N2")):
    """directory: load one folder as N3 content (used by tests). Default: every level's folder."""
    report = {"points": 0, "passages": 0, "words_created": 0, "words_updated": 0, "words_other_level": 0,
              "exercises_created": 0, "exercises_updated": 0, "drafts": [], "warnings": []}
    loaders = {"grammar.json": load_grammar, "vocab.json": load_vocab, "reading.json": load_reading,
               "wordlist.json": load_wordlist}
    jobs = [(Path(directory), "N3", False)] if directory else [
        (CONTENT_DIR / LEVEL_DIRS[lv], lv, True) for lv in levels]
    for folder, level, default in jobs:
        for name, fn in loaders.items():
            path = folder / name
            if default and name == "wordlist.json":  # personal lists: kept out of Git
                path = PRIVATE_CONTENT_DIR / ("wordlist.json" if level == "N3" else f"wordlist_{level.lower()}.json")
            if path.is_file():
                fn(json.loads(path.read_text(encoding="utf-8")), report, level)
    return report


def check_text(text):
    """Unbalanced markup check used by tests."""
    return re.sub(r"\{[^{}|]+\|[^{}|]+\}", "", text).count("{") == 0
