"""Anki-compatible TSV export (one-way; not synchronization).

The file uses Anki's plain-text header lines (Anki 2.1.55+):
    #separator:tab  #html:true  #columns:...  #tags column:N
Fields are HTML-escaped, newlines become <br>, tabs become spaces, so every
note is exactly one line. The first column is a stable identifier so that
re-importing updates notes instead of creating duplicates: Anki uses it as
the note GUID (#guid column:1) and it is also the first field.
"""

import html
import re

COLUMNS = ["ID", "Word", "Reading", "Meaning", "ExampleJa", "ExampleEn", "KanjiNote", "Source", "SourceURL", "Level", "Tags"]
FORMULA_PREFIXES = ("=", "+", "-", "@")
RUBY_RE = re.compile(r"\{([^{}|\n]+)\|([^{}|\n]+)\}")
TARGET_RE = re.compile(r"\[\[([^\[\]\n]+)\]\]")


def readable(text):
    """{漢字|かんじ} → 漢字（かんじ）; [[x]] → x."""
    return TARGET_RE.sub(r"\1", RUBY_RE.sub(r"\1（\2）", text or ""))


def clean_field(value: str, spreadsheet_safe: bool = True) -> str:
    value = (value or "").replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    value = html.escape(value, quote=False)
    value = value.replace("\n", "<br>")
    if spreadsheet_safe and value.startswith(FORMULA_PREFIXES):
        # Stops spreadsheet apps from treating the cell as a formula.
        value = "'" + value
    return value


def anki_tag(name: str) -> str:
    """Anki tags are space-separated, so internal whitespace becomes '_'."""
    return re.sub(r"\s+", "_", name.strip())


def note_row(vocab, spreadsheet_safe=True):
    tags = ["japanese-study-hub", vocab.level] + [anki_tag(t.name) for t in vocab.tags.all()]
    values = [
        vocab.stable_id,
        vocab.word,
        vocab.reading,
        vocab.meaning_en,
        readable(vocab.example_ja),
        vocab.example_en,
        vocab.kanji_note,
        vocab.source_note,
        vocab.bunpro_url,
        vocab.level,
    ]
    fields = [clean_field(v, spreadsheet_safe) for v in values]
    fields.append(clean_field(" ".join(dict.fromkeys(t for t in tags if t)), spreadsheet_safe))
    return "\t".join(fields)


def build_tsv(queryset, spreadsheet_safe=True) -> str:
    lines = [
        "#separator:tab",
        "#html:true",
        "#guid column:1",
        "#columns:" + "\t".join(COLUMNS),
        f"#tags column:{len(COLUMNS)}",
    ]
    for vocab in queryset.prefetch_related("tags"):
        lines.append(note_row(vocab, spreadsheet_safe))
    return "\n".join(lines) + "\n"
