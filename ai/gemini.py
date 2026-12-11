"""A small client for the Google Gemini API, using only the standard library.

Functions:
- generate(): one request, text or JSON out.
- chat(): multi-turn, for the conversation partner.
- upload_file(): send a PDF/MP3 once and reuse it (File API), for the exam importer.
- list_models(): which models this key can use.

All failures raise AIError with a message that is safe to show on screen
(the key is never included).
"""
import json
import mimetypes
import time
import urllib.error
import urllib.request

from . import config

API = "https://generativelanguage.googleapis.com"
TIMEOUT = 300


class AIError(Exception):
    """A user-facing problem talking to the AI service."""


class QuotaError(AIError):
    """429: `daily` is True when the model's free requests for today are used up (waiting a minute won't help)."""

    def __init__(self, msg, daily=False):
        super().__init__(msg)
        self.daily = daily


def _request(url, body=None, headers=None, method=None, raw=False, timeout=TIMEOUT):
    key = config.api_key()
    if not key:
        raise AIError("No Gemini API key yet. Add one under Settings → AI assistant.")
    h = {"x-goog-api-key": key}
    if body is not None and not isinstance(body, bytes):
        body = json.dumps(body).encode("utf-8")
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    req = urllib.request.Request(url, data=body, headers=h, method=method or ("POST" if body is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            if raw:
                return resp, data
            return json.loads(data.decode("utf-8")) if data else {}
    except urllib.error.HTTPError as e:
        detail, quota_ids = "", ""
        try:
            err = json.loads(e.read().decode("utf-8")).get("error", {})
            detail = err.get("message", "")
            quota_ids = " ".join(v.get("quotaId", "") for d in err.get("details", []) for v in d.get("violations", []))
        except Exception:  # noqa: BLE001 - best effort only
            pass
        detail = detail.replace(key, "<key>")
        if e.code == 403 and ("has not been used" in detail or "disabled" in detail or "blocked" in detail):
            raise AIError(
                "Google blocks this key for Gemini: the Gemini API is not enabled for the key's project, or the key is "
                "restricted to other APIs. Easiest fix: create the key in Google AI Studio (aistudio.google.com/apikey), "
                f"which sets this up for you. Google said: {detail[:240]}") from None
        if e.code == 400 and "key" not in detail.lower():
            raise AIError(f"Gemini could not handle the request: {detail[:240] or e.reason}") from None
        if e.code in (400, 401, 403):
            raise AIError(f"Google rejected the API key ({detail[:200] or e.reason}). "
                          "Check it under Settings → AI assistant.") from None
        if e.code == 429:
            raise QuotaError("The free Gemini quota is used up for now (too many requests). Wait a minute and try again. "
                          f"({quota_ids or detail[:200]})", daily="PerDay" in detail + quota_ids) from None
        if e.code == 404:
            raise AIError(f"Model not found. Pick another model under Settings → AI assistant. ({detail[:160]})") from None
        raise AIError(f"Gemini error {e.code}: {detail[:300] or e.reason}") from None
    except urllib.error.URLError as e:
        raise AIError(f"Could not reach Google ({e.reason}). Are you online?") from None
    except TimeoutError:
        raise AIError("Gemini took too long to answer. Try again.") from None


def _model(model=None):
    if model == "smart":
        model = config.load().get("smart_model") or config.DEFAULT_SMART_MODEL
    name = model or config.load().get("model") or config.DEFAULT_MODEL
    return name if name.startswith("models/") else f"models/{name}"


def _text_of(resp):
    cands = resp.get("candidates") or []
    if not cands:
        reason = (resp.get("promptFeedback") or {}).get("blockReason")
        raise AIError(f"Gemini returned no answer{f' ({reason})' if reason else ''}.")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text.strip():
        raise AIError(f"Gemini returned an empty answer ({cands[0].get('finishReason', 'unknown')}).")
    return text


def _generate_raw(contents, system=None, schema=None, temperature=0.4, max_tokens=4096, model=None, retries=2):
    body = {"contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens}}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if schema is not None:
        body["generationConfig"]["responseMimeType"] = "application/json"
        if schema:
            body["generationConfig"]["responseSchema"] = schema
    names = [_model(m) for m in (config.SMART_CHAIN if model == "smart" else [model])]
    if model == "smart":
        names = [_model("smart")] + [n for n in names if n != _model("smart")]
    for i, name in enumerate(names):
        url = f"{API}/v1beta/{name}:generateContent"
        for attempt in range(retries + 1):
            try:
                return _request(url, body)
            except QuotaError as e:
                if e.daily and i < len(names) - 1:
                    break  # today's free requests for this model are used up: try the next model
                if not e.daily and attempt < retries:
                    time.sleep(20 * (attempt + 1))
                    continue
                raise
            except AIError as e:
                busy = any(x in str(e) for x in ("error 503", "error 500", "unavailable", "overloaded"))
                if busy and attempt < retries:
                    time.sleep(10 * (attempt + 1))  # Google is busy: wait a little and try again
                    continue
                if busy and i < len(names) - 1:
                    break
                raise


def generate(prompt, system=None, schema=None, temperature=0.4, max_tokens=4096, files=(), model=None, inline=()):
    """One request. `files`: [(file_uri, mime_type)] from upload_file(); `inline`: [(bytes, mime_type)] for
    small media sent with the request. With `schema`, returns parsed JSON."""
    import base64

    if config.fake_enabled():
        return _fake(prompt, schema)
    parts = [{"file_data": {"file_uri": uri, "mime_type": mime}} for uri, mime in files]
    parts += [{"inline_data": {"mime_type": mime, "data": base64.b64encode(b).decode("ascii")}} for b, mime in inline]
    parts.append({"text": prompt})
    resp = _generate_raw([{"role": "user", "parts": parts}], system, schema, temperature, max_tokens, model)
    text = _text_of(resp)
    if schema is None:
        return text.strip()
    return parse_json(text)


def chat(history, system, schema=None, temperature=0.8, max_tokens=1024, model=None):
    """history: [{"role": "user"|"model", "text": "..."}]."""
    if config.fake_enabled():
        return _fake(history[-1]["text"] if history else "", schema)
    contents = [{"role": h["role"], "parts": [{"text": h["text"]}]} for h in history]
    if not contents or contents[0]["role"] != "user":
        contents.insert(0, {"role": "user", "parts": [{"text": "（会話を始めてください）"}]})
    resp = _generate_raw(contents, system, schema, temperature, max_tokens, model)
    text = _text_of(resp)
    return parse_json(text) if schema is not None else text.strip()


def parse_json(text):
    t = text.strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[t.find("\n") + 1:] if "\n" in t else t
    try:
        return json.loads(t)
    except ValueError:
        start, end = t.find("{"), t.rfind("}")
        if start >= 0 and end > start:
            try:
                return json.loads(t[start:end + 1])
            except ValueError:
                pass
    raise AIError("Gemini's answer was not valid JSON (it may have been cut off). Try again.")


def upload_file(path, mime=None, display_name=None):
    """Upload with the resumable File API; returns (file_uri, mime). Files are kept by Google for 48 hours."""
    if config.fake_enabled():
        return (f"fake://{path}", mime or "application/pdf")
    mime = mime or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    data = open(path, "rb").read()
    start_headers = {
        "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
        "X-Goog-Upload-Header-Content-Length": str(len(data)), "X-Goog-Upload-Header-Content-Type": mime,
    }
    resp, _ = _request(f"{API}/upload/v1beta/files", {"file": {"display_name": display_name or "jsh-upload"}},
                       start_headers, raw=True)
    upload_url = resp.headers.get("x-goog-upload-url")
    if not upload_url:
        raise AIError("Gemini did not accept the upload.")
    info = _request(upload_url, data, {"X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize",
                                       "Content-Length": str(len(data))})
    f = info.get("file", {})
    name, uri = f.get("name"), f.get("uri")
    # Wait until Google has processed the file.
    for _ in range(60):
        if f.get("state") in (None, "ACTIVE"):
            break
        if f.get("state") == "FAILED":
            raise AIError(f"Gemini could not process {display_name or path}.")
        time.sleep(3)
        f = _request(f"{API}/v1beta/{name}")
    return uri, mime


def live_token(minutes=30):
    """A short-lived, single-use token so the browser can open a Gemini Live session itself.
    The real key never leaves this PC."""
    import datetime as dt
    if config.fake_enabled():
        return "auth_tokens/fake"
    now = dt.datetime.now(dt.timezone.utc)
    iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S.000Z")  # noqa: E731
    resp = _request(f"{API}/v1alpha/auth_tokens", {
        "uses": 1, "expireTime": iso(now + dt.timedelta(minutes=minutes)),
        "newSessionExpireTime": iso(now + dt.timedelta(minutes=2))}, timeout=30)
    if not resp.get("name"):
        raise AIError("Google did not return a voice-session token.")
    return resp["name"]


def list_models(include_live=False):
    if config.fake_enabled():
        return ["gemini-flash-latest"]
    out, token = [], ""
    for _ in range(10):
        resp = _request(f"{API}/v1beta/models?pageSize=200" + (f"&pageToken={token}" if token else ""))
        for m in resp.get("models", []):
            methods = m.get("supportedGenerationMethods", [])
            if "generateContent" in methods or (include_live and "bidiGenerateContent" in methods):
                out.append(m["name"].split("/", 1)[1])
        token = resp.get("nextPageToken")
        if not token:
            break
    return out


# --- Offline stand-in used by tests (JSH_AI_FAKE) ---------------------------------------------

def _fake(prompt, schema):
    if schema is None:
        return "（テスト）This is a canned explanation used when JSH_AI_FAKE is on."
    props = (schema or {}).get("properties", {})
    out = {}
    for k, spec in props.items():
        t = spec.get("type")
        if spec.get("enum"):
            out[k] = spec["enum"][0]
            continue
        out[k] = ([] if t == "array" else 0 if t in ("integer", "number") else False if t == "boolean"
                  else {} if t == "object" else f"（テスト）{k}")
    return out
