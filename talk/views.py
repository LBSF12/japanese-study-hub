import json

from django import forms
from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ai import config as ai_config
from ai import gemini
from ai.gemini import AIError
from core.levels import current_level
from study.templatetags.jtext import render_inline

from . import partner
from .models import LEVELS, MODES, STYLES, Conversation, Turn


class StartForm(forms.Form):
    mode = forms.ChoiceField(choices=MODES, widget=forms.RadioSelect, initial="ai")
    topic = forms.CharField(required=False, max_length=200)
    level = forms.ChoiceField(choices=LEVELS)
    style = forms.ChoiceField(choices=STYLES, initial="polite")

    def clean(self):
        data = super().clean()
        if data.get("mode") == "topic" and not data.get("topic", "").strip():
            self.add_error("topic", "Choose or type a topic.")
        return data


def home(request):
    level = current_level()
    form = StartForm(initial={"level": level if level in dict(LEVELS) else "N3"})
    past = Conversation.objects.all()[:20]
    return render(request, "talk/home.html", {"form": form, "past": past, "topics": partner.TOPICS,
                                              "ai_ready": ai_config.is_configured()})


@require_POST
def start(request):
    form = StartForm(request.POST)
    if not ai_config.is_configured():
        messages.error(request, "Add your free Gemini API key first (Settings → AI assistant).")
        return redirect("ai:settings")
    if not form.is_valid():
        past = Conversation.objects.all()[:20]
        return render(request, "talk/home.html", {"form": form, "past": past, "topics": partner.TOPICS,
                                                  "ai_ready": True})
    d = form.cleaned_data
    topic = d["topic"].strip() if d["mode"] == "topic" else (partner.pick_topic() if d["mode"] == "random" else "")
    conv = Conversation.objects.create(mode=d["mode"], level=d["level"], style=d["style"], topic=topic)
    return redirect("talk:room", pk=conv.pk)


def _turn_json(t):
    return {"id": t.pk, "role": t.role, "text": t.text, "html": render_inline(t.ruby or t.text),
            "english": t.english, "via": t.via}


def room(request, pk):
    conv = get_object_or_404(Conversation, pk=pk)
    if conv.ended_at:
        return redirect("talk:feedback", pk=pk)
    cfg = ai_config.load()
    data = {"turns": [_turn_json(t) for t in conv.turns.all()],
            "sayUrl": reverse("talk:say", args=[pk]), "endUrl": reverse("talk:end", args=[pk]),
            "liveUrl": reverse("talk:live", args=[pk]), "recordUrl": reverse("talk:record", args=[pk]),
            "hintUrl": reverse("talk:hint", args=[pk]), "translateUrl": reverse("talk:translate", args=[0]),
            "liveModel": cfg.get("live_model")}
    return render(request, "talk/room.html", {"conv": conv, "data": data})


@require_POST
def say(request, pk):
    conv = get_object_or_404(Conversation, pk=pk, ended_at__isnull=True)
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except ValueError:
        payload = {}
    text = (payload.get("text") or "").strip()[:1000]
    mine = None
    if text:
        mine = Turn.objects.create(conversation=conv, role="me", text=text,
                                   via="voice" if payload.get("via") == "voice" else "text")
    elif conv.turns.exists():
        return JsonResponse({"error": "Say or type something first."}, status=400)
    try:
        reply, ruby, english = partner.next_reply(conv)
    except AIError as e:
        return JsonResponse({"error": str(e), "me": _turn_json(mine) if mine else None}, status=502)
    ai = Turn.objects.create(conversation=conv, role="ai", text=reply, ruby=ruby, english=english)
    return JsonResponse({"me": _turn_json(mine) if mine else None, "ai": _turn_json(ai)})


@require_POST
def live(request, pk):
    """Everything the browser needs to open a Gemini Live call itself (single-use token, not the key)."""
    conv = get_object_or_404(Conversation, pk=pk, ended_at__isnull=True)
    cfg = ai_config.load()
    try:
        token = gemini.live_token()
    except AIError as e:
        return JsonResponse({"error": str(e)}, status=502)
    return JsonResponse({"token": token, "model": cfg["live_model"], "voice": cfg["voice"],
                         "system": partner.live_instructions(conv), "resume": conv.turns.exists()})


def _json_body(request):
    try:
        return json.loads(request.body.decode("utf-8"))
    except ValueError:
        return {}


@require_POST
def record(request, pk):
    """Save one finished turn of a live call (from Gemini's own transcription)."""
    conv = get_object_or_404(Conversation, pk=pk, ended_at__isnull=True)
    p = _json_body(request)
    text = (p.get("text") or "").strip()[:2000]
    role = "ai" if p.get("role") == "ai" else "me"
    if not text:
        return JsonResponse({"error": "empty"}, status=400)
    t = Turn.objects.create(conversation=conv, role=role, text=text,
                            via="text" if p.get("via") == "text" else "voice")
    return JsonResponse({"turn": _turn_json(t)})


@require_POST
def hint(request, pk):
    conv = get_object_or_404(Conversation, pk=pk)
    try:
        items = partner.hints(conv)
    except AIError as e:
        return JsonResponse({"error": str(e)}, status=502)
    return JsonResponse({"suggestions": [{"html": render_inline(i.get("ruby") or i.get("japanese", "")),
                                          "japanese": i.get("japanese", ""), "english": i.get("english", "")}
                                         for i in items]})


@require_POST
def translate(request, turn_pk):
    t = get_object_or_404(Turn, pk=turn_pk)
    if not t.english:
        try:
            data = partner.translate(t.text)
        except AIError as e:
            return JsonResponse({"error": str(e)}, status=502)
        t.ruby, t.english = (data.get("ruby") or t.text), data.get("english", "")
        t.save(update_fields=["ruby", "english"])
    return JsonResponse({"turn": _turn_json(t)})


@require_POST
def end(request, pk):
    conv = get_object_or_404(Conversation, pk=pk)
    if not conv.turns.filter(role="me").exists():
        conv.delete()
        messages.info(request, "Conversation discarded (you had not said anything yet).")
        return redirect("talk:home")
    if not conv.feedback:
        try:
            fb = partner.feedback(conv)
        except AIError as e:
            messages.error(request, f"Could not get feedback: {e}")
            return redirect("talk:room", pk=pk)
        conv.feedback = fb
        conv.estimated_level = fb.get("estimated_level", "")
    conv.ended_at = conv.ended_at or timezone.now()
    conv.save()
    return redirect("talk:feedback", pk=pk)


def feedback(request, pk):
    conv = get_object_or_404(Conversation, pk=pk)
    if not conv.ended_at:
        return redirect("talk:room", pk=pk)
    turns = [{"t": t, "html": render_inline(t.ruby or t.text)} for t in conv.turns.all()]
    return render(request, "talk/feedback.html", {"conv": conv, "fb": conv.feedback, "turns": turns})


@require_POST
def delete(request, pk):
    get_object_or_404(Conversation, pk=pk).delete()
    messages.success(request, "Conversation deleted.")
    return redirect("talk:home")
