"""Where the AI settings live.

The API key is private: it is read from the GEMINI_API_KEY environment variable
(or `.env`), or from `ai.json` in the private data folder, which is git-ignored.
It is never written to logs, templates or the database.
"""
import json
import os

from django.conf import settings

# Fast model: chat, hints, explanations, the floating assistant (about 1 s per answer).
DEFAULT_MODEL = "gemini-flash-lite-latest"
# Careful model: reading scanned exam papers and the end-of-conversation review.
DEFAULT_SMART_MODEL = "gemini-3.5-flash"
# When the careful model's free daily requests (about 20) are used up, these take over in order.
SMART_CHAIN = ["gemini-3-flash-preview", "gemini-flash-lite-latest"]
# Real-time voice (Gemini Live): listens and speaks at the same time, can be interrupted.
DEFAULT_LIVE_MODEL = "gemini-2.5-flash-native-audio-latest"
DEFAULT_VOICE = "Kore"
LIVE_VOICES = ["Kore", "Aoede", "Leda", "Zephyr", "Puck", "Charon", "Fenrir", "Orus"]
# Earlier defaults that turned out far too slow (60-90 s per answer); upgraded automatically.
_OLD_DEFAULTS = {"gemini-flash-latest"}


def _path():
    return settings.DATA_DIR / "ai.json"


def load():
    data = {}
    p = _path()
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
    env_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if env_key:
        data["api_key"] = env_key
        data["key_from_env"] = True
    if not data.get("model") or data.get("model") in _OLD_DEFAULTS:
        data["model"] = DEFAULT_MODEL
    data.setdefault("smart_model", DEFAULT_SMART_MODEL)
    data.setdefault("live_model", DEFAULT_LIVE_MODEL)
    data.setdefault("voice", DEFAULT_VOICE)
    data.setdefault("explain_language", "en")
    return data


def save(**changes):
    data = {}
    p = _path()
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
    for k, v in changes.items():
        if v is None:
            data.pop(k, None)
        else:
            data[k] = v
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def api_key():
    return load().get("api_key", "")


def is_configured():
    return bool(api_key()) or fake_enabled()


def fake_enabled():
    """Tests and offline demos use canned answers instead of calling Google."""
    return getattr(settings, "JSH_AI_FAKE", False) or os.environ.get("JSH_AI_FAKE") == "1"


def masked_key():
    key = api_key()
    return f"{key[:4]}…{key[-4:]}" if len(key) > 12 else ("set" if key else "")
