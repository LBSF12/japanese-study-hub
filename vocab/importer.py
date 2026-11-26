"""Vocabulary CSV/TSV import: decode, map columns, validate, preview, apply.

Rules (documented in docs/content-format.md):
* Files must be UTF-8 (a BOM is accepted).
* `word` and `meaning_en` are required; `level` comes from a column or a default.
* Rows are matched to existing entries by (level, word, reading).
* Blank cells never erase existing data during an update.
* Learner progress (review state, saved words) is never touched by an import.
"""

import csv
import io
import os
import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from django.db import transaction
from django.utils import timezone

from core.models import LEVEL_CODES

from .models import ImportBatch, Tag, Vocabulary

TARGET_FIELDS = ["level", "word", "reading", "meaning_en", "example_ja", "example_en", "tags", "bunpro_url"]
REQUIRED_FIELDS = ["word", "meaning_en"]
FIELD_LABELS = {
    "level": "Level (N5–N1)",
    "word": "Word",
    "reading": "Reading (kana)",
    "meaning_en": "Meaning (English)",
    "example_ja": "Example (Japanese)",
    "example_en": "Example (English)",
    "tags": "Tags",
    "bunpro_url": "Bunpro URL",
}
MAX_LENGTHS = {"word": 100, "reading": 100, "meaning_en": 500, "example_ja": 2000, "example_en": 2000,
               "bunpro_url": 200}
HEADER_ALIASES = {
    "level": {"level", "jlpt", "jlpt_level", "jlptlevel", "レベル"},
    "word": {"word", "vocab", "vocabulary", "expression", "kanji", "term", "単語", "語彙"},
    "reading": {"reading", "kana", "furigana", "yomi", "hiragana", "読み", "よみ"},
    "meaning_en": {"meaning_en", "meaning", "english", "definition", "gloss", "translation", "意味"},
    "example_ja": {"example_ja", "example", "sentence", "example_jp", "sentence_ja", "例文"},
    "example_en": {"example_en", "example_translation", "sentence_en", "translation_en"},
    "tags": {"tags", "tag", "labels", "category", "タグ"},
    "bunpro_url": {"bunpro_url", "bunpro", "bunpro_link", "url", "link"},
}
ALLOWED_EXTENSIONS = {".csv", ".tsv", ".txt"}
BUNPRO_HOSTS = {"bunpro.jp", "www.bunpro.jp"}


class ImportFileError(ValueError):
    """The uploaded file cannot be used at all (encoding, type, size)."""


def normalize(value: str) -> str:
    return unicodedata.normalize("NFC", value or "").strip()


def check_extension(filename: str) -> str:
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ImportFileError(
            f"Unsupported file type '{ext or 'none'}'. Upload a .csv, .tsv or .txt file saved as UTF-8."
        )
    return ext


def decode_upload(data: bytes) -> str:
    if b"\x00" in data:
        raise ImportFileError("This looks like a binary file (or UTF-16). Save it as 'CSV UTF-8' and try again.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportFileError(
            f"The file is not valid UTF-8 (problem at byte {exc.start}). In Excel use "
            "'Save As → CSV UTF-8'; in Google Sheets 'Download → .csv' is already UTF-8."
        ) from None
    if not text.strip():
        raise ImportFileError("The file is empty.")
    return text


def detect_delimiter(filename: str, text: str) -> str:
    ext = os.path.splitext(filename or "")[1].lower()
    if ext == ".tsv":
        return "\t"
    first_line = text.splitlines()[0] if text else ""
    if first_line.count("\t") > first_line.count(","):
        return "\t"
    return ","


def parse_rows(text: str, delimiter: str):
    """Return [(line_number, cells)] skipping completely blank rows."""
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    rows = []
    start_line = 1
    for cells in reader:
        if any(cell.strip() for cell in cells):
            rows.append((start_line, cells))
        start_line = reader.line_num + 1
    return rows


def header_key(value: str) -> str:
    return re.sub(r"[\s\-]+", "_", normalize(value).lower())


def guess_mapping(headers):
    """Map each target field to a column index using header names, or None."""
    mapping = {}
    used = set()
    keys = [header_key(h) for h in headers]
    for target in TARGET_FIELDS:
        mapping[target] = None
        for index, key in enumerate(keys):
            if index not in used and (key == target or key in HEADER_ALIASES[target]):
                mapping[target] = index
                used.add(index)
                break
    return mapping


def parse_level(value: str):
    value = normalize(value).upper().replace("Ｎ", "N")
    if re.fullmatch(r"[1-5]", value):
        value = "N" + value
    return value if value in LEVEL_CODES else None


def parse_tags(value: str):
    tags = []
    for part in re.split(r"[,;、，\s]+", normalize(value)):
        if part and part not in tags:
            tags.append(part[:50])
    return tags


def validate_bunpro_url(url: str):
    """Return an error message or None. Only https links on bunpro.jp are accepted."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "Bunpro URL is not a valid URL."
    if parts.scheme != "https" or (parts.hostname or "").lower() not in BUNPRO_HOSTS:
        return "Bunpro URL must start with https://bunpro.jp/."
    if parts.username or parts.password:
        return "Bunpro URL must not contain credentials."
    return None


@dataclass
class RowResult:
    line: int
    data: dict
    status: str = "new"  # new | update | unchanged | duplicate | error
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    changes: dict = field(default_factory=dict)  # field -> (old, new)
    existing: object = None

    @property
    def key(self):
        return (self.data.get("level"), self.data.get("word"), self.data.get("reading", ""))


@dataclass
class Preview:
    rows: list
    headers: list

    def count(self, status):
        return sum(1 for r in self.rows if r.status == status)

    @property
    def counts(self):
        return {s: self.count(s) for s in ("new", "update", "unchanged", "duplicate", "error")}

    @property
    def warning_count(self):
        return sum(1 for r in self.rows if r.warnings)


def _cell(cells, index):
    if index is None or index >= len(cells):
        return ""
    return normalize(cells[index])


def _compare(existing: Vocabulary, data: dict, mapped_fields):
    """Fields that would change. Blank import values never overwrite existing data."""
    changes = {}
    for name in ("meaning_en", "example_ja", "example_en", "bunpro_url"):
        if name not in mapped_fields:
            continue
        new = data.get(name, "")
        old = getattr(existing, name)
        if new and new != old:
            changes[name] = (old, new)
    if "tags" in mapped_fields and data.get("tags"):
        old_tags = sorted(t.name for t in existing.tags.all())
        new_tags = sorted(set(old_tags) | set(data["tags"]))
        if new_tags != old_tags:
            changes["tags"] = (", ".join(old_tags), ", ".join(new_tags))
    return changes


def build_preview(text, delimiter, mapping, has_header=True, default_level=""):
    """Validate every row and classify it without writing to the database."""
    all_rows = parse_rows(text, delimiter)
    headers = all_rows[0][1] if (has_header and all_rows) else []
    data_rows = all_rows[1:] if has_header else all_rows
    mapped_fields = {f for f, idx in mapping.items() if idx is not None}

    results = []
    for line, cells in data_rows:
        data = {name: _cell(cells, mapping.get(name)) for name in TARGET_FIELDS if name != "tags"}
        data["tags"] = parse_tags(_cell(cells, mapping.get("tags")))
        result = RowResult(line=line, data=data)

        level_raw = data["level"]
        if level_raw:
            level = parse_level(level_raw)
            if not level:
                result.errors.append(f"Level '{level_raw}' is not one of N5, N4, N3, N2, N1.")
            data["level"] = level or level_raw
        elif default_level:
            data["level"] = default_level
        else:
            result.errors.append("Level is missing. Add a level column or choose a default level.")

        for name in REQUIRED_FIELDS:
            if not data[name]:
                result.errors.append(f"{FIELD_LABELS[name]} is required.")
        for name, limit in MAX_LENGTHS.items():
            if len(data[name]) > limit:
                result.errors.append(f"{FIELD_LABELS[name]} is too long ({len(data[name])} > {limit} characters).")
        if data["bunpro_url"]:
            error = validate_bunpro_url(data["bunpro_url"])
            if error:
                result.errors.append(error)
        if result.errors:
            result.status = "error"
        results.append(result)

    # Duplicate detection within the file and against the database.
    valid = [r for r in results if r.status != "error"]
    words = {r.data["word"] for r in valid}
    existing_by_key, existing_by_word = {}, {}
    for vocab in Vocabulary.objects.filter(word__in=words).prefetch_related("tags"):
        existing_by_key[(vocab.level, vocab.word, vocab.reading)] = vocab
        existing_by_word.setdefault((vocab.level, vocab.word), []).append(vocab)

    first_line_for_key, readings_in_file = {}, {}
    for r in valid:
        if r.key in first_line_for_key:
            r.status = "duplicate"
            r.warnings.append(
                f"Same level, word and reading as line {first_line_for_key[r.key]}; this row will be skipped."
            )
            continue
        first_line_for_key[r.key] = r.line
        readings_in_file.setdefault((r.data["level"], r.data["word"]), []).append(r)

        existing = existing_by_key.get(r.key)
        if existing:
            r.existing = existing
            r.changes = _compare(existing, r.data, mapped_fields)
            r.status = "update" if r.changes else "unchanged"
        else:
            r.status = "new"
            for other in existing_by_word.get((r.data["level"], r.data["word"]), []):
                r.warnings.append(
                    f"Possible duplicate: '{other.word}' already exists at {other.level} "
                    f"with reading '{other.reading or '(none)'}'."
                )

    for rows in readings_in_file.values():
        if len(rows) > 1:
            for r in rows:
                others = ", ".join(str(o.line) for o in rows if o is not r)
                r.warnings.append(f"Same word with a different reading on line(s) {others}.")

    return Preview(rows=results, headers=headers)


def preview_batch(batch: ImportBatch) -> Preview:
    mapping = {k: (int(v) if v is not None else None) for k, v in batch.mapping.items()}
    return build_preview(batch.raw_text, batch.delimiter, mapping, batch.has_header, batch.default_level)


def _tag_objects(names):
    return [Tag.objects.get_or_create(name=name)[0] for name in names]


@transaction.atomic
def apply_preview(preview: Preview, batch=None, include_updates=True, source_note=""):
    """Write new rows and (optionally) updates. Returns a counts dict."""
    created = updated = skipped = 0
    for r in preview.rows:
        if r.status == "new":
            vocab = Vocabulary.objects.create(
                level=r.data["level"], word=r.data["word"], reading=r.data["reading"],
                meaning_en=r.data["meaning_en"], example_ja=r.data["example_ja"],
                example_en=r.data["example_en"], bunpro_url=r.data["bunpro_url"],
                source_note=source_note[:255], import_batch=batch,
            )
            if r.data["tags"]:
                vocab.tags.set(_tag_objects(r.data["tags"]))
            created += 1
        elif r.status == "update" and include_updates:
            vocab = r.existing
            for name, (_old, new) in r.changes.items():
                if name == "tags":
                    vocab.tags.add(*_tag_objects(r.data["tags"]))
                else:
                    setattr(vocab, name, new)
                    if name == "bunpro_url":
                        vocab.bunpro_verified = False
            vocab.import_batch = batch
            vocab.save()
            updated += 1
        elif r.status != "error":
            skipped += 1
    return {"created": created, "updated": updated, "skipped": skipped,
            "errors": preview.count("error")}


class BatchAlreadyApplied(Exception):
    pass


def apply_batch(batch: ImportBatch, include_updates=True):
    with transaction.atomic():
        locked = ImportBatch.objects.select_for_update().get(pk=batch.pk)
        if locked.status == ImportBatch.STATUS_APPLIED:
            raise BatchAlreadyApplied()
        preview = preview_batch(locked)
        counts = apply_preview(preview, batch=locked, include_updates=include_updates,
                               source_note=locked.source_note or f"Imported from {locked.original_filename}")
        locked.status = ImportBatch.STATUS_APPLIED
        locked.applied_at = timezone.now()
        locked.created_count = counts["created"]
        locked.updated_count = counts["updated"]
        locked.skipped_count = counts["skipped"]
        locked.error_count = counts["errors"]
        locked.save()
    return counts
