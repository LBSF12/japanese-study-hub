from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from core.models import LearnerPreference

from . import export, importer, queries
from .forms import ExportForm, MappingForm, UploadForm, VocabFilterForm
from .examples import find_sentences
from .models import ImportBatch, SavedWord, Vocabulary, WordMark

BUNPRO_GENERAL_URL = "https://bunpro.jp/search"
PREVIEW_ROW_LIMIT = 500


def jisho_url(text):
    return "https://jisho.org/search/" + quote(text, safe="")


def _safe_next(request, fallback):
    target = request.POST.get("next") or request.GET.get("next")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                                  require_https=request.is_secure()):
        return target
    return fallback


def _default_level():
    level = LearnerPreference.load().current_level
    return "" if level == "ALL" else level


def _filtered(request, form_class=VocabFilterForm, default_level=True):
    data = request.GET.copy()
    if default_level and "level" not in data:
        data["level"] = _default_level()
    form = form_class(data)
    form.is_valid()
    cd = getattr(form, "cleaned_data", {})
    qs = queries.filter_vocab(q=cd.get("q", ""), level=cd.get("level", ""), tag=cd.get("tag"),
                              saved=cd.get("saved", False), status=cd.get("status", ""))
    return form, qs


# --- Browse, detail, saved, mistakes -------------------------------------------------

def vocab_list(request, saved_only=False):
    """One page with every matching word as a large tile. Details open in place (vocab_peek),
    so reading through the list never loses your position."""
    if saved_only:
        request.GET = request.GET.copy()
        request.GET["saved"] = "on"
    form, qs = _filtered(request)
    words = list(qs.select_related("mark").only("pk", "word", "mark__known").order_by("pk"))
    marks = {"known": sum(1 for w in words if _mark(w) == "known"),
             "unknown": sum(1 for w in words if _mark(w) == "unknown")}
    marks["unmarked"] = len(words) - marks["known"] - marks["unknown"]
    q = form.cleaned_data.get("q", "") if hasattr(form, "cleaned_data") else ""
    return render(request, "vocab/list.html", {
        "form": form, "words": [(w, _mark(w)) for w in words], "count": len(words), "marks": marks,
        "querystring": request.GET.urlencode(), "saved_only": saved_only,
        "total": Vocabulary.objects.count(), "search_text": q,
        "jisho_search_url": jisho_url(q) if q else "",
    })


def _mark(word):
    try:
        return "known" if word.mark.known else "unknown"
    except WordMark.DoesNotExist:
        return ""


def phone_page(request):
    """A single self-contained HTML file with the words matching the current filters, for offline use on a phone.
    Marks made on the phone are kept in the phone's browser; the file starts with the app's current marks."""
    _, qs = _filtered(request)
    words = qs.select_related("mark").prefetch_related("tags").order_by("pk")
    data = [{
        "id": str(w.uid), "w": w.word, "r": w.reading if w.reading != w.word else "", "m": w.meaning_en,
        "ex": w.example_ja, "en": w.example_en, "k": w.kanji_note, "n": w.notes,
        "t": sorted(t.name for t in w.tags.all()), "mk": {"known": "k", "unknown": "u"}.get(_mark(w), ""),
    } for w in words]
    built = timezone.localtime()
    response = render(request, "vocab/phone_page.html", {"data": data, "count": len(data), "built": built})
    response["Content-Disposition"] = f'attachment; filename="japanese-words-{built:%Y%m%d-%H%M}.html"'
    return response


def vocab_peek(request, pk):
    """Word details as an HTML fragment for the grid's detail panel."""
    vocab = get_object_or_404(Vocabulary.objects.prefetch_related("tags"), pk=pk)
    return render(request, "vocab/_peek.html", {
        "vocab": vocab, "mark": _mark(vocab),
        "found": [] if vocab.example_ja else find_sentences(vocab),
        "jisho_search_url": jisho_url(vocab.word),
    })


@require_POST
def mark_word(request, pk):
    vocab = get_object_or_404(Vocabulary, pk=pk)
    state = request.POST.get("state", "")
    if state in ("known", "unknown"):
        WordMark.objects.update_or_create(vocabulary=vocab, defaults={
            "known": state == "known", "marked_at": timezone.now()})
    elif state == "clear":
        WordMark.objects.filter(vocabulary=vocab).delete()
        state = ""
    else:
        return JsonResponse({"error": "state must be known, unknown or clear"}, status=400)
    if request.headers.get("x-requested-with") != "fetch":
        return redirect(_safe_next(request, "vocab:list"))
    return JsonResponse({"id": vocab.pk, "state": state})


@require_POST
def reset_marks(request):
    """Clear the Know / Don't know marks of the words matching the current filters."""
    query = request.POST.get("querystring", "")
    request.GET = QueryDict(query)
    _, qs = _filtered(request)
    deleted, _ = WordMark.objects.filter(vocabulary__in=qs).delete()
    messages.success(request, f"Reset {deleted} mark{'s' if deleted != 1 else ''}. Those words are unchecked again.")
    return redirect(reverse("vocab:list") + (f"?{query}" if query else ""))


def vocab_detail(request, pk):
    vocab = get_object_or_404(Vocabulary.objects.prefetch_related("tags"), pk=pk)
    card = vocab.cards.filter(kind="vocab").first()
    return render(request, "vocab/detail.html", {
        "vocab": vocab, "card": card, "label": card.label() if card else "New",
        "events": card.events.all()[:10] if card else [], "exercises": vocab.exercises.filter(status="verified"), "is_saved": SavedWord.objects.filter(vocabulary=vocab).exists(),
        "jisho_search_url": jisho_url(vocab.word),
        "bunpro_general_url": BUNPRO_GENERAL_URL,
    })


@require_POST
def toggle_saved(request, pk):
    vocab = get_object_or_404(Vocabulary, pk=pk)
    deleted, _ = SavedWord.objects.filter(vocabulary=vocab).delete()
    if not deleted:
        SavedWord.objects.create(vocabulary=vocab)
        messages.success(request, f"Saved “{vocab.word}”.")
    else:
        messages.info(request, f"Removed “{vocab.word}” from saved words.")
    return redirect(_safe_next(request, vocab.get_absolute_url()))


# --- Import --------------------------------------------------------------------------------

def import_upload(request):
    if request.method == "POST":
        form = UploadForm(request.POST, request.FILES)
        if form.is_valid():
            upload = form.cleaned_data["file"]
            name = upload.name.replace("\\", "/").rsplit("/", 1)[-1][:255]
            batch = ImportBatch.objects.create(
                original_filename=name, raw_text=form.cleaned_text,
                delimiter=importer.detect_delimiter(name, form.cleaned_text),
                has_header=form.cleaned_data["has_header"], default_level=form.cleaned_data["default_level"],
                source_note=form.cleaned_data["source_note"],
            )
            return redirect("vocab:import_mapping", pk=batch.pk)
    else:
        form = UploadForm()
    return render(request, "vocab/import_upload.html", {
        "form": form, "batches": ImportBatch.objects.all()[:10],
        "max_mb": round(settings.JSH_MAX_UPLOAD_BYTES / 1048576),
    })


def import_mapping(request, pk):
    batch = get_object_or_404(ImportBatch, pk=pk)
    if batch.status == ImportBatch.STATUS_APPLIED:
        return redirect("vocab:import_preview", pk=pk)
    rows = importer.parse_rows(batch.raw_text, batch.delimiter)
    headers = rows[0][1] if (batch.has_header and rows) else []
    samples = rows[1:6] if batch.has_header else rows[:5]
    width = max((len(cells) for _, cells in rows[:50]), default=0)
    kwargs = {"headers": headers, "sample_count": width, "has_default_level": bool(batch.default_level)}
    if request.method == "POST":
        form = MappingForm(request.POST, **kwargs)
        if form.is_valid():
            batch.mapping = form.mapping()
            batch.status = ImportBatch.STATUS_MAPPED
            batch.save(update_fields=["mapping", "status"])
            return redirect("vocab:import_preview", pk=pk)
    else:
        guess = batch.mapping or importer.guess_mapping(headers)
        form = MappingForm(initial={k: ("" if v is None else str(v)) for k, v in guess.items()}, **kwargs)
    return render(request, "vocab/import_mapping.html", {
        "batch": batch, "form": form, "headers": headers or [f"Column {i + 1}" for i in range(width)],
        "samples": samples, "row_count": len(rows) - (1 if batch.has_header and rows else 0),
    })


def import_preview(request, pk):
    batch = get_object_or_404(ImportBatch, pk=pk)
    if batch.status == ImportBatch.STATUS_UPLOADED:
        return redirect("vocab:import_mapping", pk=pk)
    if request.method == "POST":
        try:
            counts = importer.apply_batch(batch, include_updates=bool(request.POST.get("include_updates")))
        except importer.BatchAlreadyApplied:
            messages.warning(request, "This import was already applied; nothing was changed.")
        else:
            messages.success(request, f"Import applied: {counts['created']} created, {counts['updated']} updated, "
                                      f"{counts['skipped']} skipped, {counts['errors']} rows with errors not imported.")
        return redirect("vocab:import_preview", pk=pk)
    preview = None if batch.status == ImportBatch.STATUS_APPLIED else importer.preview_batch(batch)
    show_filter = request.GET.get("show", "attention")
    rows = []
    if preview:
        if show_filter == "all":
            rows = preview.rows
        else:
            rows = [r for r in preview.rows if r.status in ("error", "update", "duplicate") or r.warnings]
    return render(request, "vocab/import_preview.html", {
        "batch": batch, "preview": preview, "rows": rows[:PREVIEW_ROW_LIMIT],
        "truncated": len(rows) > PREVIEW_ROW_LIMIT, "show_filter": show_filter,
        "field_labels": importer.FIELD_LABELS,
    })


# --- Export --------------------------------------------------------------------------------

def _tsv_response(qs, spreadsheet_safe):
    body = export.build_tsv(qs.order_by("level", "word"), spreadsheet_safe=spreadsheet_safe)
    response = HttpResponse(body, content_type="text/tab-separated-values; charset=utf-8")
    filename = f"japanese-study-hub-vocab-{timezone.localdate():%Y%m%d}.tsv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def export_view(request):
    if request.method == "POST":
        ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()]
        if not ids:
            messages.warning(request, "Select at least one word to export.")
            return redirect(_safe_next(request, "vocab:list"))
        return _tsv_response(Vocabulary.objects.filter(pk__in=ids), True)
    if request.GET.get("download"):
        data = request.GET.copy()
        form = ExportForm(data)
        form.is_valid()
        cd = form.cleaned_data
        qs = queries.filter_vocab(q=cd.get("q", ""), level=cd.get("level", ""), tag=cd.get("tag"),
                                  saved=cd.get("saved", False), status=cd.get("status", ""))
        qs = queries.filter_mark(qs, cd.get("mark", ""))
        return _tsv_response(qs, cd.get("spreadsheet_safe", False))
    form = ExportForm(initial={"level": _default_level(), "spreadsheet_safe": True})
    return render(request, "vocab/export.html", {"form": form, "total": Vocabulary.objects.count()})


# --- Dictionary lookup and quick add (used by reading pages) -----------------------------

LOOKUP_MAX_CHARS = 40


def lookup(request):
    """Local dictionary search. `?partial=1` returns just the results fragment."""
    import unicodedata

    from django.db.models import Case, IntegerField, Value, When

    from .forms import QuickAddForm

    q = unicodedata.normalize("NFC", request.GET.get("q", "")).strip()[:LOOKUP_MAX_CHARS]
    level = request.GET.get("level", "")
    results = []
    if q:
        results = list(
            Vocabulary.objects.filter(Q(word__icontains=q) | Q(reading__icontains=q) | Q(meaning_en__icontains=q))
            .annotate(rank=Case(When(word=q, then=Value(0)), When(reading=q, then=Value(1)),
                                default=Value(2), output_field=IntegerField()))
            .select_related("saved").order_by("rank", "level", "word")[:8]
        )
    context = {
        "q": q, "results": results, "jisho_search_url": jisho_url(q) if q else "",
        "add_form": QuickAddForm(initial={"word": q, "level": level or _default_level() or "N3",
                                          "source_note": request.GET.get("source", "")[:255]}),
        "next": _safe_next(request, request.get_full_path()),
    }
    template = "vocab/_lookup_results.html" if request.GET.get("partial") else "vocab/lookup.html"
    return render(request, template, context)


@require_POST
def quick_add(request):
    from .forms import QuickAddForm

    form = QuickAddForm(request.POST)
    target = _safe_next(request, "vocab:saved")
    if not form.is_valid():
        messages.error(request, "Word and English meaning are required to add a word.")
        return redirect(target)
    cd = form.cleaned_data
    from .importer import normalize

    vocab, created = Vocabulary.objects.get_or_create(
        level=cd["level"], word=normalize(cd["word"]), reading=normalize(cd["reading"]),
        defaults={"meaning_en": normalize(cd["meaning_en"]),
                  "source_note": cd["source_note"] or "Added while reading"},
    )
    SavedWord.objects.get_or_create(vocabulary=vocab)
    messages.success(request, f"{'Added and saved' if created else 'Saved existing word'} “{vocab.word}”.")
    return redirect(target)
