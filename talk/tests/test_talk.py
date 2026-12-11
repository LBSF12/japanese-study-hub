import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from talk import partner
from talk.models import Conversation, Turn


class TalkTests(TestCase):
    def setUp(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        ov = override_settings(JSH_AI_FAKE=True, DATA_DIR=tmp)
        ov.enable()
        self.addCleanup(ov.disable)

    def test_full_conversation(self):
        self.assertContains(self.client.get(reverse("talk:home")), "Start talking")
        resp = self.client.post(reverse("talk:start"), {"mode": "random", "level": "N3", "style": "polite"})
        conv = Conversation.objects.get()
        self.assertRedirects(resp, reverse("talk:room", args=[conv.pk]))
        self.assertTrue(conv.topic)
        self.assertFalse(conv.turns.exists())  # the live call or the first typed request opens the conversation
        self.assertContains(self.client.get(reverse("talk:room", args=[conv.pk])), "talk-data")
        opening = self.client.post(reverse("talk:say", args=[conv.pk]), "{}", content_type="application/json")
        self.assertIsNone(opening.json()["me"])
        r = self.client.post(reverse("talk:say", args=[conv.pk]), json.dumps({"text": "はい、元気です", "via": "voice"}),
                             content_type="application/json")
        self.assertEqual(set(r.json()), {"me", "ai"})
        self.assertEqual(Turn.objects.filter(role="me").get().via, "voice")
        self.client.post(reverse("talk:end", args=[conv.pk]))
        conv.refresh_from_db()
        self.assertIsNotNone(conv.ended_at)
        self.assertEqual(conv.estimated_level, "N5")  # fake AI returns the first enum value
        self.assertContains(self.client.get(reverse("talk:feedback", args=[conv.pk])), "How you did")

    def test_topic_mode_needs_a_topic(self):
        resp = self.client.post(reverse("talk:start"), {"mode": "topic", "topic": "", "level": "N3", "style": "polite"})
        self.assertContains(resp, "Choose or type a topic")
        self.assertFalse(Conversation.objects.exists())

    def test_ending_without_speaking_discards(self):
        conv = Conversation.objects.create(mode="ai", level="N3")
        Turn.objects.create(conversation=conv, role="ai", text="こんにちは")
        self.client.post(reverse("talk:end", args=[conv.pk]))
        self.assertFalse(Conversation.objects.exists())

    def test_assess_prompt_and_history_roles(self):
        conv = Conversation.objects.create(mode="assess", level="N3")
        Turn.objects.create(conversation=conv, role="ai", text="a")
        Turn.objects.create(conversation=conv, role="me", text="b")
        self.assertIn("placement interview", partner.system_prompt(conv))
        self.assertEqual([h["role"] for h in partner.history(conv)], ["model", "user"])

    def test_without_key_start_redirects_to_settings(self):
        with override_settings(JSH_AI_FAKE=False), mock.patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
            resp = self.client.post(reverse("talk:start"), {"mode": "ai", "level": "N3", "style": "polite"})
        self.assertRedirects(resp, reverse("ai:settings"))

    def test_live_token_record_hint_translate(self):
        conv = Conversation.objects.create(mode="ai", level="N3")
        info = self.client.post(reverse("talk:live", args=[conv.pk])).json()
        self.assertEqual(info["token"], "auth_tokens/fake")
        self.assertIn("あおい", info["system"])
        self.assertNotIn("Return JSON", info["system"])
        for role, text in (("ai", "こんにちは"), ("me", "こんにちは、元気です")):
            r = self.client.post(reverse("talk:record", args=[conv.pk]), json.dumps({"role": role, "text": text}),
                                 content_type="application/json")
            self.assertEqual(r.status_code, 200)
        self.assertEqual(list(conv.turns.values_list("role", "via")), [("ai", "voice"), ("me", "voice")])
        self.assertIn("Conversation so far", partner.live_instructions(conv))
        self.assertEqual(self.client.post(reverse("talk:hint", args=[conv.pk])).status_code, 200)
        t = conv.turns.first()
        out = self.client.post(reverse("talk:translate", args=[t.pk])).json()
        self.assertTrue(out["turn"]["english"])
