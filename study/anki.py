"""Anki TSV exports (one-way). Each file uses Anki's text-import headers.

* Every file has a stable GUID column (#guid column:1) so re-importing updates
  notes instead of duplicating them.
* Fields are HTML-escaped; newlines become <br>; tabs become spaces (vocab.export.clean_field).
* Cloze cards go in their own file with #notetype:Cloze and {{c1::…}} on one target only.
"""

import re

from django.utils import timezone

from core.levels import current_level
from vocab.export import anki_tag, clean_field

from . import planner
from .models import Card, Exercise, GrammarPoint
from .templatetags.jtext import RUBY_RE, TARGET_RE, plain_text

GAP = "（　）"


def _furigana_text(text):
    """{漢字|かんじ} → 漢字（かんじ）, for the back of a card."""
    return TARGET_RE.sub(r"\1", RUBY_RE.sub(r"\1（\2）", text or ""))


def _tsv(columns, rows, notetype=None):
    head = ["#separator:tab", "#html:true", "#guid column:1"]
    if notetype:
        head.append(f"#notetype:{notetype}")
    head += ["#columns:" + "\t".join(columns), f"#tags column:{len(columns)}"]
    lines = head + ["\t".join(clean_field(v, spreadsheet_safe=False) for v in row) for row in rows]
    return "\n".join(lines) + "\n"


def _tags(level, *names):
    return " ".join(dict.fromkeys(anki_tag(n) for n in ("japanese-study-hub", level) + names if n))


def grammar_recall_tsv(level=None):
    """Grammar points of one level (default: the level being studied)."""
    level = level or current_level()
    rows = []
    for p in GrammarPoint.objects.filter(level=level).prefetch_related("examples").order_by("order", "pattern"):
        if not p.is_prepared:
            continue
        ex = p.examples.first()
        rows.append([f"jsh-grammar-{p.pk}", p.pattern, p.pattern_reading, p.meaning_en, p.formation, p.nuance,
                     _furigana_text(ex.ja) if ex else "", ex.en if ex else "",
                     p.contrast_note, "Explanation: original (Japanese Study Hub)", _tags(level, "grammar")])
    return _tsv(["GUID", "Pattern", "Reading", "Meaning", "Formation", "Nuance", "Example", "ExampleEn",
                 "Contrast", "Source", "Tags"], rows)


def _cloze_safe(text):
    # Stop stray "::" or "}}" in content from breaking Anki's cloze syntax.
    return text.replace("::", "：：").replace("}}", "｝｝").replace("{{", "｛｛")


def _cloze_from_example(ex):
    match = list(TARGET_RE.finditer(ex.ja))
    if len(match) != 1:
        return None
    target = plain_text(match[0].group(1))
    sentence = plain_text(ex.ja)
    if sentence.count(target) != 1:
        return None  # the answer would appear twice
    return _cloze_safe(sentence).replace(_cloze_safe(target), "{{c1::" + _cloze_safe(target) + "}}", 1)


def grammar_cloze_tsv(level=None):
    level = level or current_level()
    rows = []
    for p in GrammarPoint.objects.filter(level=level).prefetch_related("examples").order_by("order", "pattern"):
        if not p.is_prepared:
            continue
        for ex in p.examples.all():
            text = _cloze_from_example(ex)
            if text:
                extra = f"{ex.en}\n{p.pattern} — {p.meaning_en}\n{_furigana_text(ex.ja)}"
                rows.append([f"jsh-cloze-ex-{ex.pk}", text, extra, _tags(level, "grammar", "cloze")])
    for ex in Exercise.objects.filter(kind="gap", status="verified", level=level).select_related("grammar_point"):
        correct = ex.correct_choice()
        prompt = plain_text(ex.prompt)
        if not correct or prompt.count(GAP) != 1:
            continue
        text = _cloze_safe(prompt).replace(GAP, "{{c1::" + _cloze_safe(plain_text(correct.text)) + "}}")
        extra = f"{ex.clue}\n{ex.hint}"
        rows.append([f"jsh-cloze-gap-{ex.pk}", text, extra,
                     _tags(level, "grammar", "cloze", ex.grammar_point.pattern if ex.grammar_point else "")])
    return _tsv(["GUID", "Text", "Back Extra", "Tags"], rows, notetype="Cloze")


def _card_front_back(card):
    if card.kind == "vocab" and card.vocabulary:
        v = card.vocabulary
        return v.word, f"{v.reading}\n{v.meaning_en}\n{_furigana_text(v.example_ja)}\n{v.example_en}", v.source_note
    if card.kind == "grammar" and card.grammar_point:
        p = card.grammar_point
        return p.pattern, f"{p.meaning_en}\n{p.formation}", "Explanation: original (Japanese Study Hub)"
    ex = card.exercise
    if ex is None:
        return None
    choices = "\n".join(f"{c.label}. {plain_text(c.text)}" for c in ex.choices.all())
    front = f"{plain_text(ex.prompt)}\n{choices}"
    correct = ex.correct_choice()
    back = f"{correct.label}. {plain_text(correct.text)}\n{ex.clue}" if correct else ex.clue
    return front, back, ex.source_ref or ex.get_provenance_display()


def mistakes_tsv(level=None):
    level = level or current_level()
    rows = []
    for card in (planner.seen_cards(level).filter(mistake_open=True).select_related("vocabulary", "grammar_point", "exercise")
                 .order_by("-last_lapse_at")):
        fb = _card_front_back(card)
        if fb:
            rows.append([f"jsh-card-{card.pk}", fb[0], fb[1], fb[2], _tags(level, "mistake", card.topic)])
    return _tsv(["GUID", "Front", "Back", "Source", "Tags"], rows)


def filename(kind, level=None):
    level = (level or current_level()).lower()
    return f"jsh-{level}-{kind}-{timezone.localdate():%Y%m%d}.tsv"


def safe_tag(text):
    return re.sub(r"\s+", "_", text.strip())
