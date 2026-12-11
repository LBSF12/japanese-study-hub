"""Turn scanned past papers into mock-exam JSON with Gemini.

Discovery: under EXAMS_DIR, every folder named like 2023.12 (or 2023-12) that
holds a paper PDF is one exam. Files are classified by name:
  *.mp3                          → audio
  PDF with 答案 / 解析 / answer    → answer key (and often the listening script)
  PDF with 听力原文 / 聴解スクリプト → listening script
  PDF with 译文 / translation     → skipped (Chinese translations)
  any other PDF                  → the question paper

Per exam, four Gemini requests (cached in MOCK_DIR/_raw/<slug>/ so a stopped
import resumes where it left off): language knowledge, reading, listening,
answer key. The parts are merged, split into the three Bunpro-style sections,
checked by mock.loader.check() and written to MOCK_DIR/<LEVEL>/<slug>.json.
"""
import json
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings

from ai import gemini

MAX_PDF_BYTES = 45 * 1024 * 1024
VOCAB_TYPES = {"kanji_reading", "orthography", "word_formation", "context", "paraphrase", "usage"}
GRAMMAR_TYPES = {"grammar_form", "sentence_order", "text_grammar"}


@dataclass
class Paper:
    level: str
    year: int
    month: int
    folder: Path
    paper: Path = None
    audio: Path = None
    answers: list = field(default_factory=list)
    scripts: list = field(default_factory=list)

    @property
    def slug(self):
        return f"{self.level.lower()}-{self.year}-{self.month:02d}"

    @property
    def json_path(self):
        return Path(settings.MOCK_DIR) / self.level / f"{self.slug}.json"

    def rel(self, p):
        if not p:
            return ""
        try:
            return Path(p).resolve().relative_to(Path(settings.EXAMS_DIR)).as_posix()
        except ValueError:
            return str(p)


def discover(level=None, root=None):
    root = Path(root or settings.EXAMS_DIR)
    found = {}
    if not root.is_dir():
        return []
    for folder in root.rglob("*"):
        if not folder.is_dir():
            continue
        # "2023.12", "2023-12", "2023年12月", "2025年07月，暂无解析" …
        m = re.match(r"(20\d\d)\s*(?:[.\-_]|年)\s*(0?[1-9]|1[0-2])(?!\d)", folder.name)
        if not m:
            continue
        lv = next((p.upper() for p in folder.relative_to(root).parts if re.fullmatch(r"[Nn][1-5]", p)), None)
        if not lv:
            hit = re.search(r"N[1-5]", str(folder))
            lv = hit.group(0) if hit else None
        if not lv or (level and lv != level):
            continue
        paper = Paper(lv, int(m.group(1)), int(m.group(2)), folder)
        for f in sorted(folder.rglob("*")):
            name = f.name
            if f.suffix.lower() == ".mp3":
                paper.audio = paper.audio or f
            elif f.suffix.lower() in (".jpg", ".jpeg", ".png") and re.search(r"答案|解答|answer", name, re.I):
                paper.answers.append(f)  # some answer keys are photos
                continue
            elif f.suffix.lower() != ".pdf":
                continue
            elif re.search(r"答案|解析|解答|answer", name, re.I):
                paper.answers.append(f)
                if re.search(r"听力原文|スクリプト|script", name, re.I):
                    paper.scripts.append(f)
            elif re.search(r"译文|翻訳|translation", name, re.I):
                continue
            elif re.search(r"听力原文|スクリプト|script", name, re.I):
                paper.scripts.append(f)
            elif f.parent == folder:
                paper.paper = paper.paper or f
        if paper.paper:
            found[paper.slug] = paper
    return sorted(found.values(), key=lambda p: (p.level, p.year, p.month))


# --- Gemini requests ------------------------------------------------------------------------------

def _str(desc=""):
    return {"type": "string", "description": desc} if desc else {"type": "string"}


PASSAGE = {"type": "object", "properties": {"id": _str(), "title": _str(), "text": _str()}, "required": ["id", "text"]}
QUESTION = {"type": "object", "properties": {
    "number": {"type": "integer"}, "prompt": _str(), "choices": {"type": "array", "items": _str()},
    "passage": _str("id of the passage this question is about, or empty"),
    "image_choices": {"type": "boolean"}, "page": {"type": "integer"}, "script": _str()},
    "required": ["number", "prompt", "choices"]}
MONDAI = {"type": "object", "properties": {
    "booklet": {"type": "string", "enum": ["first", "second", "listening"]},
    "number": {"type": "integer"}, "type": _str(), "instruction": _str(), "page": {"type": "integer"},
    "passages": {"type": "array", "items": PASSAGE}, "questions": {"type": "array", "items": QUESTION}},
    "required": ["booklet", "number", "type", "instruction", "questions"]}
PART_SCHEMA = {"type": "object", "properties": {"mondai": {"type": "array", "items": MONDAI}}, "required": ["mondai"]}
ANSWER_SCHEMA = {"type": "object", "properties": {"answers": {"type": "array", "items": {"type": "object", "properties": {
    "booklet": {"type": "string", "enum": ["first", "second", "listening"]},
    "mondai": {"type": "integer"}, "number": {"type": "integer"}, "answer": {"type": "integer"},
    "explanation": _str("one or two sentences, in English")},
    "required": ["booklet", "mondai", "number", "answer"]}}}, "required": ["answers"]}

COMMON = """You are transcribing a scanned JLPT {level} past paper for a private study app owned by the learner.
Transcribe EXACTLY what is printed, in Japanese, without correcting or inventing anything.
Booklets: "first" = the first test booklet ({first}); "second" = {second}; "listening" = 聴解.
Markup rules:
- An underlined word or phrase → wrap it in [[ ]] (e.g. [[東]]の ほうには).
- A blank to fill → （　）. Sentence-order (★) questions: write the blanks as ＿＿ and the starred one as ★, e.g. あの ＿＿ ＿＿ ★ ＿＿ です。
- Furigana printed above kanji → {{漢字|かな}}. Keep line breaks inside passages as \\n; separate paragraphs with a blank line.
- Choices: the text only, without the numbers 1–4, in printed order.
- Skip the example question (例) and the cover/instruction pages.
- "page" = the 1-based page number of the PDF file where the 問題 or question appears.
"""
BOOKLETS = {
    "N1": ("言語知識（文字・語彙・文法）・読解, which contains vocabulary, grammar AND reading", "not used at this level"),
    "N2": ("言語知識（文字・語彙・文法）・読解, which contains vocabulary, grammar AND reading", "not used at this level"),
    "N3": ("言語知識（文字・語彙）", "言語知識（文法）・読解"),
    "N4": ("言語知識（文字・語彙）", "言語知識（文法）・読解"),
    "N5": ("言語知識（文字・語彙）", "言語知識（文法）・読解"),
}

PART_TASKS = {
    "language": (
        "Transcribe every VOCABULARY and GRAMMAR 問題 of the written booklets (not reading passages, not listening).\n"
        "Set \"type\" per 問題 to one of: kanji_reading, orthography, word_formation, context, paraphrase, usage "
        "(vocabulary) or grammar_form, sentence_order, text_grammar (grammar). For text_grammar (文章の文法) put the "
        "passage in passages with id \"1\" and link each question to it; the passage blanks look like ＿50＿."),
    "reading": (
        "Transcribe every READING (読解) 問題: short, medium and long passages, integrated comprehension (A/B), "
        "thematic and information retrieval. Set \"type\" to reading_short, reading_medium, reading_long, "
        "reading_integrated, reading_thematic or reading_info. Each passage gets an id (\"1\", \"2\" … within the "
        "問題; integrated: \"A\" and \"B\" — put both texts into ONE passage with id \"AB\" headed by Ａ and Ｂ). "
        "Copy the passage text completely. For tables/notices keep their structure using lines like '・項目：内容'. "
        "Link every question to its passage."),
    "listening": (
        "Transcribe the LISTENING (聴解) part. Use the question paper for printed questions/choices and the script "
        "file for what is spoken. For each 問題 give the instruction as printed; for each numbered question "
        "(1番, 2番 … numbered 1, 2 …; skip 例) give: prompt = the printed question if any (else empty), choices = "
        "the printed text choices (empty list if the choices are only spoken), image_choices = true if the choices "
        "are pictures, page = page of the paper with that question, script = the full Japanese transcript of that "
        "question from the script file (speaker labels like 男：/女： kept). If the choices are spoken (e.g. 即時応答), "
        "put the spoken options 1/2/3 as choices too. Set booklet to \"listening\" and type to listening."),
}


def _prompt(level, task):
    first, second = BOOKLETS[level]
    return COMMON.format(level=level, first=first, second=second) + "\nTASK:\n" + task


def _pdf_parts(path, tmpdir):
    """Split PDFs over the Gemini size limit into page ranges (temporary files, deleted afterwards)."""
    path = Path(path)
    if path.stat().st_size <= MAX_PDF_BYTES:
        return [path]
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(str(path))
    n = len(reader.pages)
    chunks = max(2, -(-path.stat().st_size // MAX_PDF_BYTES))
    per = -(-n // chunks)
    out = []
    for i in range(0, n, per):
        w = PdfWriter()
        for p in reader.pages[i:i + per]:
            w.add_page(p)
        target = Path(tmpdir) / f"{path.stem}-p{i + 1}.pdf"
        with open(target, "wb") as fh:
            w.write(fh)
        out.append(target)
    return out


class Importer:
    def __init__(self, paper, log=print, force=False):
        self.paper, self.log, self.force = paper, log, force
        self.raw_dir = Path(settings.MOCK_DIR) / "_raw" / paper.slug
        self._uploads = {}

    def _upload(self, path, tmpdir):
        if path in self._uploads:
            return self._uploads[path]
        files = []
        if Path(path).suffix.lower() != ".pdf":
            self.log(f"  uploading {Path(path).name}")
            files.append(gemini.upload_file(path, display_name=Path(path).name))
            self._uploads[path] = files
            return files
        for part in _pdf_parts(path, tmpdir):
            self.log(f"  uploading {part.name} ({part.stat().st_size // 1024} KB)")
            files.append(gemini.upload_file(part, "application/pdf", display_name=part.name))
        self._uploads[path] = files
        return files

    def _part(self, name, files, prompt, schema, max_tokens=60000):
        cache = self.raw_dir / f"{name}.json"
        if cache.is_file() and not self.force:
            return json.loads(cache.read_text(encoding="utf-8"))
        self.log(f"  asking Gemini: {name}")
        data = gemini.generate(prompt, schema=schema, files=files, temperature=0, max_tokens=max_tokens, model="smart")
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return data

    def run(self):
        p = self.paper
        tmpdir = tempfile.mkdtemp(prefix="jsh-pdf-")
        try:
            paper_files = self._upload(p.paper, tmpdir)
            script_files = [f for s in p.scripts for f in self._upload(s, tmpdir)]
            answer_files = [f for a in p.answers for f in self._upload(a, tmpdir)]
            language = self._part("language", paper_files, _prompt(p.level, PART_TASKS["language"]), PART_SCHEMA)
            reading = self._part("reading", paper_files, _prompt(p.level, PART_TASKS["reading"]), PART_SCHEMA)
            listening = self._part("listening", paper_files + script_files,
                                   _prompt(p.level, PART_TASKS["listening"]), PART_SCHEMA)
            answers = {"answers": []}
            if answer_files:
                answers = self._part("answers", answer_files, _prompt(p.level, (
                    "This file is the answer key with explanations (in Chinese). For EVERY question of every booklet "
                    "give booklet, the 問題 number, the question number as printed, the correct choice number (1-4), "
                    "and a one- or two-sentence English summary of the explanation. Listening questions are numbered "
                    "per 問題 (1番 → 1).")), ANSWER_SCHEMA, max_tokens=30000)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        data = build(p, language, reading, listening, answers)
        p.json_path.parent.mkdir(parents=True, exist_ok=True)
        p.json_path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        if p.audio and _listening(data):
            try:
                add_timing(p, self.log, self.force)
            except gemini.AIError as e:  # the exam still works with the full recording
                self.log(f"  audio timing skipped: {e}")
        return p.json_path


# --- Listening: where each question starts in the MP3 -------------------------------------------------

TIMING_SCHEMA = {"type": "object", "properties": {
    "duration": {"type": "number", "description": "Length of the whole recording in seconds"},
    "mondai": {"type": "array", "items": {"type": "object", "properties": {
        "number": {"type": "integer"},
        "intro_start": {"type": "number", "description": "Seconds where this 問題's instructions start"},
        "questions": {"type": "array", "items": {"type": "object", "properties": {
            "number": {"type": "integer"},
            "start": {"type": "number", "description": "Seconds where the announcer says this question's number (〜番)"},
            "end": {"type": "number", "description": "Seconds where this question's audio ends (before the next one)"}},
            "required": ["number", "start", "end"]}}},
        "required": ["number", "intro_start", "questions"]}}},
    "required": ["duration", "mondai"]}
CHECK_SCHEMA = {"type": "object", "properties": {"clips": {"type": "array", "items": _str()}}, "required": ["clips"]}
CLIP_SECONDS = 6


def _listening(data):
    return next((s for s in data.get("sections", []) if s.get("kind") == "listening"), None)


def timing_prompt(data):
    lines = []
    for m in _listening(data)["mondai"]:
        lines.append(f"問題{m['number']}: {m.get('instruction', '')[:80]}")
        for q in m["questions"]:
            first = (q.get("script") or "").strip().split("\n")[0][:60]
            lines.append(f"  {q['number']}番: {first}")
    return ("This MP3 is the listening part (聴解) of a JLPT exam. Find timestamps in the recording, in SECONDS from "
            "the start of the file (e.g. 125.5). For each 問題: intro_start = when its instructions begin "
            "(「問題1では…」). For each question: start = the moment the announcer says the question number "
            "(「1番」「2番」… — NOT the example 例), end = the moment just before the next question number or the next "
            "問題 begins (for the last question, the end of its answer pause). Also give the total duration. "
            "Be precise to about one second. The questions and the first line of each script:\n" + "\n".join(lines))


def mp3_duration(raw):
    """Length in seconds, by walking the MPEG frame headers (no ffmpeg needed)."""
    off = 0
    if raw[:3] == b"ID3":
        off = 10 + ((raw[6] & 0x7f) << 21 | (raw[7] & 0x7f) << 14 | (raw[8] & 0x7f) << 7 | (raw[9] & 0x7f))
    rates = {3: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
             2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}
    srs = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}
    i, n, dur = off, len(raw), 0.0
    while i < n - 4:
        h1, h2 = raw[i + 1], raw[i + 2]
        ver, layer, bri, sri = (h1 >> 3) & 3, (h1 >> 1) & 3, h2 >> 4, (h2 >> 2) & 3
        if raw[i] != 0xFF or (h1 & 0xE0) != 0xE0 or layer != 1 or ver == 1 or bri in (0, 15) or sri == 3:
            i += 1
            continue
        br, sr = rates[3 if ver == 3 else 2][bri] * 1000, srs[ver][sri]
        dur += (1152 if ver == 3 else 576) / sr
        i += (144 if ver == 3 else 72) * br // sr + ((h2 >> 1) & 1)
    return dur


def _clip(mp3_bytes, bps, start, seconds=CLIP_SECONDS):
    a = max(0, int(start * bps))
    return mp3_bytes[a:a + int(seconds * bps)]


def check_timing(audio_path, timing, log=print, only=None):
    """Cut a few seconds at each question start (straight from the MP3 bytes, in memory) and ask Gemini what is
    said. A question passes when its clip starts with its number (〜番). Returns {(mondai, number): bool}."""
    raw = Path(audio_path).read_bytes()
    bps = len(raw) / max(1.0, mp3_duration(raw) or float(timing.get("duration") or 1))
    keys, clips = [], []
    for m in timing.get("mondai", []):
        for q in m.get("questions", []):
            if only is not None and (m["number"], q["number"]) not in only:
                continue
            keys.append((m["number"], q["number"]))
            clips.append((_clip(raw, bps, max(0, q["start"] - 0.5)), "audio/mpeg"))
    out = {}
    for i in range(0, len(clips), 15):  # 15 clips (~2 MB) per request
        batch, kb = clips[i:i + 15], keys[i:i + 15]
        res = gemini.generate(
            f"There are {len(batch)} short audio clips in order. For each clip, write what is said in its first "
            "two seconds, in Japanese (numbers as digits, e.g. 「3番」).", schema=CHECK_SCHEMA, inline=batch,
            temperature=0, max_tokens=2000)
        heard = res.get("clips", [])
        for k, text in zip(kb, heard + [""] * (len(kb) - len(heard))):
            n = k[1]
            kana = ["", "いちばん", "にばん", "さんばん", "よんばん", "ごばん", "ろくばん", "ななばん", "はちばん",
                    "きゅうばん", "じゅうばん", "じゅういちばん", "じゅうにばん", "じゅうさんばん"]
            ok = any(x in (text or "") for x in (f"{n}番", f"{chr(0xFF10 + n) if n < 10 else n}番",
                                                  kana[n] if n < len(kana) else "@@"))
            out[k] = ok
    good = sum(out.values())
    log(f"  audio check: {good}/{len(out)} question starts confirmed")
    return out


FIND_SCHEMA = {"type": "object", "properties": {"offsets": {"type": "array", "items": {"type": "number"}}},
               "required": ["offsets"]}
WINDOW = 60


def refine_timing(audio_path, timing, checked, log=print):
    """For starts the check did not confirm: send a 60 s window around the guess and ask where 「N番」 is said.
    Moves the start (and the previous question's end), then checks those questions again."""
    raw = Path(audio_path).read_bytes()
    bps = len(raw) / max(1.0, mp3_duration(raw) or float(timing.get("duration") or 1))
    todo = [(m, q) for m in timing.get("mondai", []) for q in m.get("questions", [])
            if not checked.get((m["number"], q["number"]))]
    if not todo:
        return checked
    for i in range(0, len(todo), 5):  # 5 windows (~10 MB at 256 kbps) per request
        batch = todo[i:i + 5]
        clips, names = [], []
        for m, q in batch:
            a = max(0.0, q["start"] - WINDOW / 2)
            q["_win"] = a
            clips.append((_clip(raw, bps, a, WINDOW), "audio/mpeg"))
            names.append(f"{q['number']}番")
        res = gemini.generate(
            f"There are {len(batch)} audio clips of {WINDOW} seconds each, from a JLPT listening test. For each clip, "
            f"give the time in seconds from the start of THAT clip where the announcer says the question number: "
            f"{', '.join(f'clip {k + 1}: 「{n}」' for k, n in enumerate(names))}. Use -1 if it is not said in the clip.",
            schema=FIND_SCHEMA, inline=clips, temperature=0, max_tokens=4000, model="smart")
        for (m, q), off in zip(batch, res.get("offsets", [])):
            win = q.pop("_win")
            if off is not None and 0 <= off <= WINDOW:
                q["start"] = round(win + off, 1)
        for m, q in batch:
            q.pop("_win", None)
    for m in timing.get("mondai", []):  # keep each question ending where the next one starts
        qs = m.get("questions", [])
        for a, b in zip(qs, qs[1:]):
            if b["start"] > a["start"]:
                a["end"] = b["start"] - 0.5
    again = check_timing(audio_path, timing, log, only={(m["number"], q["number"]) for m, q in todo})
    checked.update(again)
    return checked


def apply_timing(data, timing, checked=None):
    by = {(m.get("number"), q.get("number")): q for m in timing.get("mondai", []) for q in m.get("questions", [])}
    intro = {m.get("number"): m.get("intro_start") for m in timing.get("mondai", [])}
    sec = _listening(data)
    if not sec:
        return data
    for m in sec["mondai"]:
        if intro.get(m["number"]) is not None:
            m["audio_start"] = round(float(intro[m["number"]]), 1)
        prev = None
        for q in m["questions"]:
            t = by.get((m["number"], q["number"])) or prev  # e.g. 3番 質問1/質問2 share one recording
            prev = t
            if t and t.get("end", 0) > t.get("start", 0):
                q["audio_start"], q["audio_end"] = round(float(t["start"]), 1), round(float(t["end"]), 1)
                if checked is not None:
                    q["audio_checked"] = bool(checked.get((m["number"], q["number"])))
    data["audio_duration"] = timing.get("duration")
    return data


def add_timing(paper, log=print, force=False):
    """Find per-question audio times for an already extracted paper and save them into its JSON."""
    data = json.loads(paper.json_path.read_text(encoding="utf-8"))
    if not paper.audio or not _listening(data):
        log("  no audio or no listening section")
        return paper.json_path
    imp = Importer(paper, log=log, force=force)
    timing = imp._part("timing", imp._upload(paper.audio, None), timing_prompt(data), TIMING_SCHEMA, max_tokens=30000)
    cache = imp.raw_dir / "timing_check.json"
    if cache.is_file() and not force:
        checked = {tuple(map(int, k.split("."))): v for k, v in json.loads(cache.read_text(encoding="utf-8")).items()}
    else:
        checked = check_timing(paper.audio, timing, log)
        for _round in range(2):
            if all(checked.values()):
                break
            log("  correcting the starts that were off")
            checked = refine_timing(paper.audio, timing, checked, log)
            (imp.raw_dir / "timing.json").write_text(json.dumps(timing, ensure_ascii=False, indent=1), encoding="utf-8")
        cache.write_text(json.dumps({f"{a}.{b}": v for (a, b), v in checked.items()}), encoding="utf-8")
    apply_timing(data, timing, checked)
    paper.json_path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return paper.json_path


def build(p, language, reading, listening, answers):
    """Merge the raw parts into the loader's format."""
    key = {(a.get("booklet"), a.get("mondai"), a.get("number")): a for a in answers.get("answers", [])}
    # Answer books sometimes number questions continuously without the 問題; fall back to (booklet, number).
    key_by_num = {}
    for a in answers.get("answers", []):
        if a.get("booklet") != "listening":
            key_by_num.setdefault((a.get("booklet"), a.get("number")), a)
    sections = {"vocab": [], "grammar": [], "reading": [], "listening": []}
    for m in language.get("mondai", []) + reading.get("mondai", []) + listening.get("mondai", []):
        booklet = m.get("booklet") or "first"
        if booklet == "listening" or m.get("type") == "listening":
            kind, booklet = "listening", "listening"
        elif m.get("type") in VOCAB_TYPES:
            kind = "vocab"
        elif m.get("type") in GRAMMAR_TYPES:
            kind = "grammar"
        else:
            kind = "reading"
        qs = []
        for q in m.get("questions", []):
            a = key.get((booklet, m.get("number"), q.get("number"))) or (
                key_by_num.get((booklet, q.get("number"))) if booklet != "listening" else None)
            qs.append({
                "number": q.get("number"), "prompt": (q.get("prompt") or "").strip(),
                "choices": [c.strip() for c in q.get("choices", [])], "answer": a.get("answer") if a else None,
                "passage": q.get("passage") or "", "explanation": (a or {}).get("explanation", ""),
                "script": q.get("script", ""), "image_choices": bool(q.get("image_choices")), "page": q.get("page"),
            })
        sections[kind].append({"number": m.get("number"), "booklet": booklet, "type": m.get("type", ""),
                               "instruction": m.get("instruction", ""), "page": m.get("page"),
                               "passages": m.get("passages", []), "questions": qs})
    for kind in sections:
        sections[kind].sort(key=lambda m: (m["booklet"], m["number"] or 0))
    return {
        "format": 1, "level": p.level, "year": p.year, "month": p.month,
        "title": f"{p.year}年{p.month}月 {p.level}",
        "sources": {"paper": p.rel(p.paper), "audio": p.rel(p.audio),
                    "answers": p.rel(p.answers[0]) if p.answers else "",
                    "script": p.rel(p.scripts[0]) if p.scripts else ""},
        "note": "Extracted with Gemini from a past paper the learner owns. Private: do not share or commit.",
        "sections": [{"kind": k, "mondai": v} for k, v in sections.items() if v],
    }
