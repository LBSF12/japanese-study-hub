import json
import mimetypes
import re
import threading
from pathlib import Path

from django.conf import settings
from django.contrib import messages

from django.http import FileResponse, Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ai import config as ai_config
from ai.views import _answer
from ai.explain import describe
from core.levels import current_level
from core.models import LEVEL_CODES
from study.templatetags.jtext import plain_text, render_inline

from . import extract, loader, scoring
from .models import MockAttempt, MockExam, MockQuestion, MockSection


# --- Lists ------------------------------------------------------------------------------------

def exam_list(request):
    level = (request.GET.get("level") or current_level()).upper()
    show_all = level == "ALL"
    if not show_all and level not in LEVEL_CODES:
        level = current_level()
    exams = MockExam.objects.prefetch_related("sections__attempts")
    if not show_all:
        exams = exams.filter(level=level)
    cards = []
    for e in exams:
        best = {}
        for s in e.sections.all():
            done = [a for a in s.attempts.all() if a.finished_at and a.max_points]
            if done:
                best[s.kind] = max(round(100 * a.points / a.max_points) for a in done)
        cards.append({"exam": e, "chips": [{"s": s, "pct": best.get(s.kind)} for s in e.sections.all()],
                      "started": bool(best)})
    counts = {lv: MockExam.objects.filter(level=lv).count() for lv in ["N5", "N4", "N3", "N2", "N1"]}
    return render(request, "mock/list.html", {
        "cards": cards, "level": "ALL" if show_all else level, "counts": counts,
        "papers_found": 0 if show_all else len(extract.discover(level))})


def exam_detail(request, slug):
    exam = get_object_or_404(MockExam, slug=slug)
    sections = []
    for s in exam.sections.all():
        sections.append({"s": s, "mondai": list(s.mondai.all()),
                         "attempts": list(s.attempts.filter(finished_at__isnull=False)[:5]),
                         "open": s.attempts.filter(finished_at__isnull=True).first()})
    return render(request, "mock/detail.html", {"exam": exam, "sections": sections,
                                                "report": scoring.exam_report(exam)})


@require_POST
def reset(request, slug):
    exam = get_object_or_404(MockExam, slug=slug)
    n, _ = MockAttempt.objects.filter(section__exam=exam).delete()
    messages.success(request, f"{exam.title}: scores and unfinished answers cleared.")
    return redirect("mock:detail", slug=slug)


@require_POST
def start(request, slug, kind):
    section = get_object_or_404(MockSection, exam__slug=slug, kind=kind)
    mode = "practice" if request.POST.get("mode") == "practice" else "test"
    attempt = section.attempts.filter(finished_at__isnull=True, mode=mode).first()
    if attempt is None or request.POST.get("fresh"):
        section.attempts.filter(finished_at__isnull=True, mode=mode).delete()
        attempt = MockAttempt.objects.create(section=section, mode=mode, total=section.question_count)
    return redirect("mock:take", pk=attempt.pk)


# --- Taking a section -----------------------------------------------------------------------------

def _passage_html(md, pid):
    p = md.passage(pid) if pid else None
    if not p:
        return ""
    paras = re.split(r"\n\s*\n", p.get("text", ""))
    title = f'<h3 class="passage-title">{render_inline(p["title"])}</h3>' if p.get("title") else ""
    return title + "".join(f"<p>{render_inline(x)}</p>" for x in paras if x.strip())


def section_payload(section, practice=False):
    items = []
    for md in section.mondai.prefetch_related("questions"):
        for q in md.questions.all():
            items.append({
                "id": q.pk, "key": f"{md.number}.{q.number}", "mondai": md.number, "number": q.number,
                "instruction": render_inline(md.instruction), "prompt": render_inline(q.prompt),
                "choices": [render_inline(c) for c in q.choices] or (["1", "2", "3", "4"] if q.image_choices else []),
                "passage": _passage_html(md, q.passage_id), "passageKey": f"{md.number}:{q.passage_id}" if q.passage_id else "",
                "imageChoices": q.image_choices, "page": q.page,
                "audioStart": q.audio_start, "audioEnd": q.audio_end, "introStart": md.audio_start,
            })
            if practice:  # answers are only sent to the page in practice mode
                items[-1].update(answer=q.answer, explanation=q.explanation, script=q.script,
                                 explainUrl=reverse("mock:explain", args=[q.pk]))
    return items


def take(request, pk):
    attempt = get_object_or_404(MockAttempt.objects.select_related("section__exam"), pk=pk)
    if attempt.finished_at:
        return redirect("mock:result", pk=attempt.pk)
    section, exam = attempt.section, attempt.section.exam
    practice = attempt.mode == "practice"
    data = {
        "items": section_payload(section, practice), "answers": attempt.answers, "mode": attempt.mode,
        "aiReady": ai_config.is_configured(),
        "secondsLeft": max(0, section.minutes * 60 - attempt.seconds_used), "secondsUsed": attempt.seconds_used,
        "saveUrl": reverse("mock:save", args=[attempt.pk]), "submitUrl": reverse("mock:submit", args=[attempt.pk]),
        "pdfUrl": reverse("mock:paper", args=[exam.slug]) if exam.paper_pdf else "",
        "storageKey": f"jsh-mock-{attempt.pk}",
    }
    return render(request, "mock/take.html", {
        "attempt": attempt, "section": section, "exam": exam, "data": data,
        "audio_url": reverse("mock:audio", args=[exam.slug]) if section.kind == "listening" and exam.audio else ""})


def _apply(attempt, request):
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except ValueError:
        payload = {}
    answers = payload.get("answers")
    if isinstance(answers, dict):
        attempt.answers = {str(k)[:12]: int(v) for k, v in answers.items() if str(v).isdigit() and 0 < int(v) < 6}
    secs = payload.get("secondsUsed")
    if isinstance(secs, int) and secs >= attempt.seconds_used:
        attempt.seconds_used = min(secs, 6 * 3600)


@require_POST
def save(request, pk):
    attempt = get_object_or_404(MockAttempt, pk=pk, finished_at__isnull=True)
    _apply(attempt, request)
    attempt.save(update_fields=["answers", "seconds_used"])
    return JsonResponse({"ok": True})


@require_POST
def submit(request, pk):
    attempt = get_object_or_404(MockAttempt.objects.select_related("section"), pk=pk)
    if not attempt.finished_at:
        _apply(attempt, request)
        score(attempt)
        attempt.finished_at = timezone.now()
        attempt.save()
    return JsonResponse({"ok": True, "url": reverse("mock:result", args=[attempt.pk])})


def score(attempt):
    qs = list(MockQuestion.objects.filter(mondai__section=attempt.section).select_related("mondai"))
    attempt.total = len(qs)
    attempt.score = sum(1 for q in qs if q.answer and attempt.answers.get(f"{q.mondai.number}.{q.number}") == q.answer)
    attempt.points, attempt.max_points = scoring.attempt_points(attempt, qs)


# --- Results ----------------------------------------------------------------------------------------

def result(request, pk):
    attempt = get_object_or_404(MockAttempt.objects.select_related("section__exam"), pk=pk)
    if not attempt.finished_at:
        return redirect("mock:take", pk=pk)
    section = attempt.section
    blocks = []
    for md in section.mondai.prefetch_related("questions"):
        rows = []
        for q in md.questions.all():
            mine = attempt.answers.get(f"{md.number}.{q.number}")
            rows.append({"q": q, "mine": mine, "ok": bool(q.answer) and mine == q.answer,
                         "choices": [(i, render_inline(c)) for i, c in enumerate(q.choices, 1)],
                         "prompt": render_inline(q.prompt), "passage": _passage_html(md, q.passage_id)})
        right = sum(1 for r in rows if r["ok"])
        blocks.append({"md": md, "rows": rows, "right": right, "instruction": render_inline(md.instruction)})
    return render(request, "mock/result.html", {
        "attempt": attempt, "section": section, "exam": section.exam, "blocks": blocks,
        "ai_ready": ai_config.is_configured(),
        "audio_url": reverse("mock:audio", args=[section.exam.slug]) if section.kind == "listening" and section.exam.audio else ""})


@require_POST
def explain_question(request, pk):
    q = get_object_or_404(MockQuestion.objects.select_related("mondai__section__exam"), pk=pk)
    md = q.mondai
    chosen = request.POST.get("chosen", "")
    chosen_text = q.choices[int(chosen) - 1] if chosen.isdigit() and 0 < int(chosen) <= len(q.choices) else None
    passage = md.passage(q.passage_id) if q.passage_id else None
    context = plain_text(passage["text"]) if passage else ""
    if q.script:
        context = (context + "\n\nListening transcript:\n" + q.script).strip()
    correct = (q.choices[q.answer - 1] if q.answer and q.answer <= len(q.choices) else f"choice {q.answer}")
    question = f"{md.section.exam.level} {md.section.get_kind_display()}, 問題{md.number}: {plain_text(md.instruction)}\n" \
               f"Q{q.number}: {plain_text(q.prompt) or '(spoken question)'}"
    desc = describe(question, [plain_text(c) for c in q.choices] or ["(picture choices 1–4)"],
                    f"{q.answer}. {plain_text(correct)}", f"{chosen}. {plain_text(chosen_text)}" if chosen_text else None,
                    context, q.explanation)
    return _answer("mock", q.pk, desc, request.POST.get("follow_up", ""))


# --- Files (read in place from EXAMS_DIR) ---------------------------------------------------------

def _source(rel):
    if not rel:
        raise Http404
    root = Path(settings.EXAMS_DIR).resolve()
    path = (root / rel).resolve()
    if root not in path.parents or not path.is_file():
        raise Http404
    return path


def paper_pdf(request, slug):
    exam = get_object_or_404(MockExam, slug=slug)
    path = _source(exam.paper_pdf)
    resp = FileResponse(open(path, "rb"), content_type="application/pdf")
    resp["Content-Disposition"] = "inline"
    return resp


def audio(request, slug):
    """Stream the MP3 with HTTP Range support so the player can seek."""
    exam = get_object_or_404(MockExam, slug=slug)
    path = _source(exam.audio)
    size = path.stat().st_size
    ctype = mimetypes.guess_type(str(path))[0] or "audio/mpeg"
    rng = re.match(r"bytes=(\d*)-(\d*)", request.headers.get("Range", ""))
    if not rng:
        resp = FileResponse(open(path, "rb"), content_type=ctype)
        resp["Accept-Ranges"] = "bytes"
        return resp
    start = int(rng.group(1)) if rng.group(1) else max(0, size - int(rng.group(2) or 0))
    end = min(int(rng.group(2)), size - 1) if rng.group(1) and rng.group(2) else size - 1
    if start >= size:
        resp = HttpResponse(status=416)
        resp["Content-Range"] = f"bytes */{size}"
        return resp

    def chunks(s=start, e=end, block=256 * 1024):
        with open(path, "rb") as fh:
            fh.seek(s)
            left = e - s + 1
            while left > 0:
                data = fh.read(min(block, left))
                if not data:
                    break
                left -= len(data)
                yield data

    resp = StreamingHttpResponse(chunks(), status=206, content_type=ctype)
    resp["Content-Range"] = f"bytes {start}-{end}/{size}"
    resp["Content-Length"] = str(end - start + 1)
    resp["Accept-Ranges"] = "bytes"
    return resp


# --- Importer page (runs one background import at a time) -----------------------------------------

_job = {"running": False, "log": [], "current": "", "queue": []}
_lock = threading.Lock()


def _run_queue():
    from ai.gemini import AIError
    try:
        while True:
            with _lock:
                if not _job["queue"]:
                    break
                paper = _job["queue"].pop(0)
                _job["current"] = paper.slug
            _log(f"{paper.slug}: started")
            try:
                path = extract.Importer(paper, log=_log).run()
                exam, warnings = loader.load_file(path)
                _log(f"{paper.slug}: done — {exam.total_questions} questions"
                     + (f", {len(warnings)} warnings" if warnings else ""))
            except AIError as e:
                _log(f"{paper.slug}: stopped — {e}")
                if "quota" in str(e):
                    with _lock:
                        _job["queue"].clear()
                    _log("Stopped the queue: the free quota is used up. Try again later; finished parts are kept.")
            except Exception as e:  # noqa: BLE001 - shown to the user, never fatal for the server
                _log(f"{paper.slug}: failed — {type(e).__name__}: {e}")
    finally:
        with _lock:
            _job["running"], _job["current"] = False, ""
        from django.db import connection
        connection.close()


def _log(line):
    with _lock:
        _job["log"].append(f"{timezone.localtime():%H:%M:%S} {line}")
        del _job["log"][:-200]


def _queue(papers):
    with _lock:
        queued = {p.slug for p in _job["queue"]}
        _job["queue"].extend(p for p in papers if p.slug not in queued)
        start_thread = not _job["running"] and _job["queue"]
        if start_thread:
            _job["running"] = True
    if start_thread:
        threading.Thread(target=_run_queue, daemon=True).start()


@require_POST
def upload(request):
    """Save an exam sent from the browser into exams/<level>/uploaded/<year>年<month>月/, then queue its import."""
    from .upload import KINDS, UploadError, save

    level = request.POST.get("level", "")
    try:
        year, month = int(request.POST.get("year", 0)), int(request.POST.get("month", 0))
        folder = save(level, year, month, {k: request.FILES.getlist(k) for k in KINDS})
    except (ValueError, UploadError) as e:
        messages.error(request, str(e) if isinstance(e, UploadError) else "Pick the exam's year and month.")
        return redirect(f"{reverse('mock:import')}?level={level if level in LEVEL_CODES else ''}#upload")
    paper = next((p for p in extract.discover(level) if p.folder == folder), None)
    note = "" if paper and paper.answers else " No answer key was added, so answers can't be checked."
    if paper and request.POST.get("import_now") and ai_config.is_configured():
        _queue([paper])
        messages.success(request, f"Uploaded {level} {year}年{month}月 and started importing it.{note}")
    else:
        messages.success(request, f"Uploaded {level} {year}年{month}月. Select it below and press Import.{note}")
    return redirect(f"{reverse('mock:import')}?level={level}")


def import_page(request):
    level = request.GET.get("level") or current_level()
    papers = extract.discover(level if level in LEVEL_CODES else None)
    loaded = set(MockExam.objects.values_list("slug", flat=True))
    if request.method == "POST":
        if not ai_config.is_configured():
            messages.error(request, "Add your free Gemini API key first (Settings → AI assistant).")
            return redirect("ai:settings")
        wanted = set(request.POST.getlist("slug"))
        todo = [p for p in papers if p.slug in wanted or (request.POST.get("all") and not p.json_path.is_file())]
        _queue(todo)
        messages.success(request, f"{len(todo)} paper(s) queued. Each takes a few minutes; you can keep studying.")
        return redirect(f"{reverse('mock:import')}?level={level}")
    if request.GET.get("reload"):
        done, failed = loader.load_all()
        for name, err in failed:
            messages.error(request, f"{name}: {err}")
        messages.success(request, f"{len(done)} exam file(s) loaded.")
        return redirect(f"{reverse('mock:import')}?level={level}")
    rows = [{"p": p, "loaded": p.slug in loaded, "extracted": p.json_path.is_file()} for p in papers]
    return render(request, "mock/import.html", {
        "rows": rows, "level": level, "ai_ready": ai_config.is_configured(), "exams_dir": settings.EXAMS_DIR,
        "mock_dir": settings.MOCK_DIR, "years": range(timezone.localdate().year, 2009, -1),
        "audio_limit_mb": settings.JSH_MAX_AUDIO_UPLOAD_BYTES // (1024 * 1024)})


def import_status(request):
    with _lock:
        return JsonResponse({"running": _job["running"], "current": _job["current"],
                             "queue": [p.slug for p in _job["queue"]], "log": _job["log"][-40:]})
