"""Validate and load mock-exam JSON files (settings.MOCK_DIR/<level>/<slug>.json).

File format (format 1):
{
  "format": 1, "level": "N2", "year": 2023, "month": 12, "title": "2023年12月 N2",
  "sources": {"paper": "<path under EXAMS_DIR>", "audio": "...mp3", "answers": "...pdf", "script": "...pdf"},
  "sections": [
    {"kind": "vocab" | "grammar" | "reading" | "listening",
     "mondai": [
       {"number": 1, "type": "kanji_reading", "instruction": "…", "page": 3,
        "passages": [{"id": "1", "title": "", "text": "…"}],
        "questions": [
          {"number": 1, "prompt": "[[東]]の ほうには…", "choices": ["きた", "にし", "みなみ", "ひがし"],
           "answer": 4, "passage": "1", "explanation": "…", "script": "…", "image_choices": false, "page": 3}
        ]}
     ]}
  ]
}
Answers are stored per attempt as {"<mondai number>.<question number>": choice}, so
re-loading a corrected file never loses attempts.
"""
import json
import re
from pathlib import Path

from django.conf import settings
from django.db import transaction

from .models import SECTION_MINUTES, MockExam, MockMondai, MockQuestion, MockSection

KINDS = ("vocab", "grammar", "reading", "listening")
GRAMMAR_TYPES = {"grammar_form", "sentence_order", "text_grammar"}


def _split_old(data):
    """Files from the first importer had one "grammar_reading" section: split it by 問題 type."""
    out = []
    for s in data.get("sections", []):
        if s.get("kind") != "grammar_reading":
            out.append(s)
            continue
        g = [m for m in s.get("mondai", []) if m.get("type") in GRAMMAR_TYPES]
        r = [m for m in s.get("mondai", []) if m.get("type") not in GRAMMAR_TYPES]
        out += [x for x in ({"kind": "grammar", "mondai": g}, {"kind": "reading", "mondai": r}) if x["mondai"]]
    data["sections"] = out
    return data


def check(data):
    """Return (errors, warnings). Errors stop loading; warnings are shown on the exam page."""
    errors, warnings = [], []
    _split_old(data)
    if data.get("level") not in SECTION_MINUTES:
        errors.append(f"unknown level {data.get('level')!r}")
    for k in ("year", "month"):
        if not isinstance(data.get(k), int):
            errors.append(f"{k} must be a number")
    seen = set()
    for s in data.get("sections", []):
        kind = s.get("kind")
        if kind not in KINDS:
            errors.append(f"unknown section kind {kind!r}")
            continue
        if kind in seen:
            errors.append(f"section {kind} appears twice")
        seen.add(kind)
        for m in s.get("mondai", []):
            pids = {str(p.get("id")) for p in m.get("passages", [])}
            for q in m.get("questions", []):
                where = f"{kind} 問題{m.get('number')} Q{q.get('number')}"
                ch = q.get("choices") or []
                if not q.get("image_choices") and len(ch) not in (3, 4):
                    warnings.append(f"{where}: {len(ch)} choices")
                n = len(ch) or (4 if q.get("image_choices") else 0)
                if q.get("answer") is None:
                    warnings.append(f"{where}: no answer in the key")
                elif not (1 <= int(q["answer"]) <= max(n, 3)):
                    errors.append(f"{where}: answer {q['answer']} out of range")
                if q.get("passage") and str(q["passage"]) not in pids:
                    warnings.append(f"{where}: passage {q['passage']} not found")
    missing = [k for k in KINDS if k not in seen]
    if missing:
        warnings.append("missing sections: " + ", ".join(missing))
    return errors, warnings


def slug_for(data):
    return f"{data['level'].lower()}-{data['year']}-{data['month']:02d}"


@transaction.atomic
def load_file(path):
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    errors, warnings = check(data)
    if errors:
        raise ValueError(f"{path.name}: " + "; ".join(errors[:8]))
    src = data.get("sources", {})
    exam, _ = MockExam.objects.update_or_create(slug=slug_for(data), defaults={
        "level": data["level"], "year": data["year"], "month": data["month"],
        "title": data.get("title") or f"{data['year']}年{data['month']}月 {data['level']}",
        "paper_pdf": src.get("paper", ""), "audio": src.get("audio", ""),
        "script_pdf": src.get("script", ""), "answers_pdf": src.get("answers", ""),
        "data_file": str(path), "warnings": warnings,
    })
    minutes = SECTION_MINUTES[data["level"]]
    kept = []
    for s in data.get("sections", []):
        kind = s["kind"]
        sec, _ = MockSection.objects.update_or_create(
            exam=exam, kind=kind, defaults={"order": KINDS.index(kind), "minutes": s.get("minutes") or minutes[kind]})
        kept.append(sec.pk)
        sec.mondai.all().delete()
        count = 0
        for mi, m in enumerate(s.get("mondai", [])):
            md = MockMondai.objects.create(section=sec, number=m.get("number") or mi + 1, order=mi,
                                           type=(m.get("type") or ("listening" if kind == "listening" else ""))[:30],
                                           instruction=m.get("instruction", ""), passages=m.get("passages", []),
                                           page=m.get("page"), audio_start=m.get("audio_start"))
            qs = []
            for qi, q in enumerate(m.get("questions", [])):
                qs.append(MockQuestion(
                    mondai=md, number=q.get("number") or qi + 1, order=qi, prompt=q.get("prompt", ""),
                    choices=q.get("choices") or [], answer=q.get("answer"), passage_id=str(q.get("passage") or ""),
                    explanation=q.get("explanation", ""), script=q.get("script", ""),
                    image_choices=bool(q.get("image_choices")), page=q.get("page") or m.get("page"),
                    audio_start=q.get("audio_start"), audio_end=q.get("audio_end"),
                    audio_checked=bool(q.get("audio_checked"))))
            MockQuestion.objects.bulk_create(qs)
            count += len(qs)
        sec.question_count = count
        sec.save(update_fields=["question_count"])
    exam.sections.exclude(pk__in=kept).delete()
    return exam, warnings


def load_all(level=None):
    """Load every JSON in MOCK_DIR. Returns (loaded exams, [(file, error)])."""
    root = Path(settings.MOCK_DIR)
    loaded, failed = [], []
    if not root.is_dir():
        return loaded, failed
    for f in sorted(root.glob("*/*.json")):
        if level and f.parent.name.upper() != level:
            continue
        if not re.fullmatch(r"n\d-\d{4}-\d{2}", f.stem):
            continue
        try:
            loaded.append(load_file(f)[0])
        except (ValueError, KeyError, TypeError) as e:
            failed.append((f.name, str(e)))
    return loaded, failed


def answer_key(q):
    return f"{q.mondai.number}.{q.number}"
