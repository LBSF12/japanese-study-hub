from django import forms
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from study.models import Exercise
from study.templatetags.jtext import plain_text

from . import config, gemini
from .explain import describe, explain


class AISettingsForm(forms.Form):
    api_key = forms.CharField(
        label="Gemini API key", required=False, strip=True,
        widget=forms.PasswordInput(render_value=False, attrs={"class": "form-control", "autocomplete": "off"}),
        help_text="Leave empty to keep the current key. Stored only in private_data\\ai.json on this PC.")
    model = forms.CharField(label="Fast model (chat, hints, explanations)",
                            widget=forms.TextInput(attrs={"class": "form-control", "list": "models"}),
                            help_text="A 'flash-lite' model answers in about a second.")
    smart_model = forms.CharField(label="Careful model (exam import, conversation review)",
                                  widget=forms.TextInput(attrs={"class": "form-control", "list": "models"}))
    live_model = forms.CharField(label="Live voice model (real-time speaking)",
                                 widget=forms.TextInput(attrs={"class": "form-control", "list": "models"}),
                                 help_text="Must be a 'native-audio' or 'live' model.")
    voice = forms.ChoiceField(label="Partner's voice", choices=[(v, v) for v in config.LIVE_VOICES],
                              widget=forms.Select(attrs={"class": "form-select"}))
    explain_language = forms.ChoiceField(
        label="Explanations in", choices=[("en", "English"), ("ja", "Simple Japanese"), ("fr", "French")],
        widget=forms.Select(attrs={"class": "form-select"}))


def settings_page(request):
    cfg = config.load()
    models_list = []
    if request.method == "POST":
        form = AISettingsForm(request.POST)
        if "forget" in request.POST:
            config.save(api_key=None)
            messages.success(request, "The API key was removed from this PC.")
            return redirect("ai:settings")
        if form.is_valid():
            cd = form.cleaned_data
            changes = {k: cd[k].replace("models/", "") for k in ("model", "smart_model", "live_model")}
            changes.update(explain_language=cd["explain_language"], voice=cd["voice"])
            if form.cleaned_data["api_key"]:
                changes["api_key"] = form.cleaned_data["api_key"]
            config.save(**changes)
            if "check" in request.POST:
                try:
                    models_list = gemini.list_models(include_live=True)
                    reply = gemini.generate("Reply with the single word: OK", max_tokens=20, temperature=0)
                    messages.success(request, f"The key works ({len(models_list)} models available; test reply: {reply[:20]}).")
                except gemini.AIError as e:
                    messages.error(request, str(e))
            else:
                messages.success(request, "AI settings saved.")
            if not models_list:
                return redirect("ai:settings")
    else:
        form = AISettingsForm(initial={k: cfg.get(k) for k in
                                       ("model", "smart_model", "live_model", "voice", "explain_language")})
    return render(request, "ai/settings.html", {
        "form": form, "masked": config.masked_key(), "from_env": cfg.get("key_from_env"),
        "models_list": [m for m in models_list if "gemini" in m], "fake": config.fake_enabled()})


@require_POST
def explain_exercise(request, pk):
    """Explain an app exercise (grammar / word / reading question). Returns JSON {text} or {error}."""
    ex = get_object_or_404(Exercise.objects.prefetch_related("choices"), pk=pk)
    choices = list(ex.choices.all())
    correct = next((c for c in choices if c.is_correct), None)
    chosen = next((c for c in choices if c.label == request.POST.get("chosen")), None)
    context = plain_text(ex.passage.text_ja) if ex.passage_id else ""
    notes = " ".join(filter(None, [f"Clue: {plain_text(ex.clue)}" if ex.clue else "",
                                   f"Why the chosen option fails: {chosen.why}" if chosen and not chosen.is_correct else ""]))
    desc = describe(f"{ex.instruction}\n{plain_text(ex.prompt)}", [plain_text(c.text) for c in choices],
                    plain_text(correct.text) if correct else "?", plain_text(chosen.text) if chosen else None,
                    context, notes)
    return _answer("exercise", ex.pk, desc, request.POST.get("follow_up", ""))


def _answer(kind, ref, desc, follow_up=""):
    if not config.is_configured():
        return JsonResponse({"error": "Add a free Gemini API key under Settings → AI assistant to use this."}, status=400)
    try:
        text, cached = explain(kind, ref, desc, follow_up[:500])
    except gemini.AIError as e:
        return JsonResponse({"error": str(e)}, status=502)
    return JsonResponse({"text": text, "cached": cached})


ASSISTANT = (
    "You are a friendly, precise Japanese teacher inside a JLPT study app. The learner studies {level}. "
    "Answer in {lang}, short and clear (usually under 150 words), with 1–2 Japanese example sentences when useful. "
    "Write readings for harder kanji like 漢字(かんじ). Use **bold** for key points and '- ' for lists. "
    "If asked about something other than Japanese or the app, answer briefly and steer back to Japanese.")


@require_POST
def chat(request):
    """The floating “Ask AI” box. Body: {messages: [{role: user|model, text}], page: "..."}."""
    import json as _json

    if not config.is_configured():
        return JsonResponse({"error": "Add a free Gemini API key under AI assistant first."}, status=400)
    try:
        body = _json.loads(request.body.decode("utf-8"))
    except ValueError:
        body = {}
    history = [{"role": "model" if m.get("role") == "model" else "user", "text": str(m.get("text", ""))[:2000]}
               for m in (body.get("messages") or [])[-12:] if m.get("text")]
    if not history or history[-1]["role"] != "user":
        return JsonResponse({"error": "Type a question first."}, status=400)
    from core.levels import current_level

    lang = {"ja": "simple Japanese", "fr": "French"}.get(config.load().get("explain_language"), "English")
    system = ASSISTANT.format(level=current_level(), lang=lang)
    page = str(body.get("page", ""))[:120]
    if page:
        system += f" The learner is on the page: {page}."
    try:
        reply = gemini.chat(history, system, temperature=0.5, max_tokens=900)
    except gemini.AIError as e:
        return JsonResponse({"error": str(e)}, status=502)
    return JsonResponse({"text": reply})
