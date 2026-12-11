"""AI layer tests. No request ever reaches Google: urlopen is mocked or JSH_AI_FAKE is on."""
import io
import json
import shutil
import tempfile
import urllib.error
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from ai import config, explain, gemini
from ai.models import Explanation


class TmpDataMixin:
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        ov = override_settings(DATA_DIR=self.tmp)
        ov.enable()
        self.addCleanup(ov.disable)
        env = mock.patch.dict("os.environ", {"GEMINI_API_KEY": "", "JSH_AI_FAKE": ""})
        env.start()
        self.addCleanup(env.stop)


class FakeResponse(io.BytesIO):
    def __init__(self, payload, headers=None):
        super().__init__(json.dumps(payload).encode("utf-8"))
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class ConfigTests(TmpDataMixin, TestCase):
    def test_key_is_saved_privately_and_masked(self):
        self.assertFalse(config.is_configured())
        config.save(api_key="AIzaSyTESTKEY123456", model="gemini-2.5-flash")
        self.assertTrue((self.tmp / "ai.json").is_file())
        self.assertTrue(config.is_configured())
        self.assertEqual(config.load()["model"], "gemini-2.5-flash")
        self.assertNotIn("TESTKEY", config.masked_key())
        config.save(api_key=None)
        self.assertFalse(config.is_configured())

    def test_old_slow_default_is_upgraded(self):
        config.save(model="gemini-flash-latest")
        self.assertEqual(config.load()["model"], config.DEFAULT_MODEL)

    def test_settings_page_never_shows_the_key(self):
        base = {"model": "gemini-flash-lite-latest", "smart_model": "gemini-3.5-flash", "voice": "Kore",
                "live_model": "gemini-2.5-flash-native-audio-latest", "explain_language": "en"}
        self.client.post(reverse("ai:settings"), {**base, "api_key": "AIzaSyTESTKEY123456"})
        self.assertEqual(config.api_key(), "AIzaSyTESTKEY123456")
        resp = self.client.get(reverse("ai:settings"))
        self.assertNotContains(resp, "TESTKEY123")
        # Saving again with an empty field keeps the key.
        self.client.post(reverse("ai:settings"), {**base, "api_key": "", "explain_language": "ja"})
        self.assertEqual(config.api_key(), "AIzaSyTESTKEY123456")
        self.client.post(reverse("ai:settings"), {**base, "forget": "1"})
        self.assertEqual(config.api_key(), "")


class GeminiClientTests(TmpDataMixin, TestCase):
    def setUp(self):
        super().setUp()
        config.save(api_key="k-123456789012345")

    def test_generate_sends_key_in_header_and_parses_json(self):
        payload = {"candidates": [{"content": {"parts": [{"text": '```json\n{"a": 1}\n```'}]}}]}
        with mock.patch("urllib.request.urlopen", return_value=FakeResponse(payload)) as up:
            out = gemini.generate("hi", schema={})
        self.assertEqual(out, {"a": 1})
        req = up.call_args[0][0]
        self.assertEqual(req.get_header("X-goog-api-key"), "k-123456789012345")
        self.assertNotIn("k-123456789012345", req.full_url)
        body = json.loads(req.data)
        self.assertEqual(body["generationConfig"]["responseMimeType"], "application/json")

    def test_errors_are_friendly(self):
        err = urllib.error.HTTPError("u", 400, "bad", {}, io.BytesIO(b'{"error": {"message": "API key not valid"}}'))
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaisesMessage(gemini.AIError, "rejected the API key"):
                gemini.generate("hi")
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
            with self.assertRaisesMessage(gemini.AIError, "Could not reach Google"):
                gemini.generate("hi")

    def test_daily_quota_moves_to_the_next_model(self):
        daily = urllib.error.HTTPError("u", 429, "quota", {}, io.BytesIO(
            b'{"error": {"message": "Quota exceeded", "details": [{"violations": '
            b'[{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}'))
        ok = FakeResponse({"candidates": [{"content": {"parts": [{"text": "done"}]}}]})
        with mock.patch("urllib.request.urlopen", side_effect=[daily, ok]) as up:
            self.assertEqual(gemini.generate("hi", model="smart"), "done")
        urls = [c.args[0].full_url for c in up.call_args_list]
        self.assertIn(config.DEFAULT_SMART_MODEL, urls[0])
        self.assertIn(config.SMART_CHAIN[0], urls[1])

    def test_thoughts_are_dropped(self):
        payload = {"candidates": [{"content": {"parts": [{"text": "secret", "thought": True}, {"text": "answer"}]}}]}
        with mock.patch("urllib.request.urlopen", return_value=FakeResponse(payload)):
            self.assertEqual(gemini.generate("hi"), "answer")


@override_settings(JSH_AI_FAKE=True)
class ExplainTests(TmpDataMixin, TestCase):
    def test_explanations_are_cached(self):
        desc = explain.describe("Q", ["a", "b"], "a", "b")
        with mock.patch.object(gemini, "generate", wraps=gemini.generate) as gen:
            text, cached = explain.explain("mock", 1, desc)
            text2, cached2 = explain.explain("mock", 1, desc)
        self.assertFalse(cached)
        self.assertTrue(cached2)
        self.assertEqual(text, text2)
        self.assertEqual(gen.call_count, 1)
        self.assertEqual(Explanation.objects.count(), 1)


@override_settings(JSH_AI_FAKE=True)
class AssistantTests(TmpDataMixin, TestCase):
    def test_chat_answers_and_needs_a_question(self):
        url = reverse("ai:chat")
        ok = self.client.post(url, json.dumps({"messages": [{"role": "user", "text": "は と が?"}]}),
                              content_type="application/json")
        self.assertIn("text", ok.json())
        bad = self.client.post(url, "{}", content_type="application/json")
        self.assertEqual(bad.status_code, 400)
        self.assertContains(self.client.get("/"), "ai-dock")
