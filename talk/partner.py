"""Prompts for the conversation partner and the end-of-conversation feedback."""
import random

from ai import gemini

TOPICS = [
    ("自己紹介", "Introducing yourself"), ("週末の予定", "Weekend plans"), ("好きな食べ物と料理", "Food and cooking"),
    ("レストランで注文する", "Ordering at a restaurant"), ("コンビニ・スーパーで買い物", "Shopping at a konbini"),
    ("駅で道を聞く", "Asking the way at a station"), ("病院・薬局で", "At the doctor / pharmacy"),
    ("仕事と職場", "Work and the office"), ("趣味", "Hobbies"), ("旅行の思い出", "A trip you remember"),
    ("天気と季節", "Weather and seasons"), ("家族", "Family"), ("部屋探し・引っ越し", "Finding a flat / moving"),
    ("アルバイトの面接", "A part-time job interview"), ("友達を遊びに誘う", "Inviting a friend out"),
    ("日本の生活で困ったこと", "Difficulties living in Japan"), ("最近のニュース", "Recent news"),
    ("健康と運動", "Health and exercise"), ("子どものころの思い出", "Childhood memories"), ("将来の夢", "Future plans"),
]

LEVEL_GUIDE = {
    "N5": "very simple words and short sentences (です/ます, basic verbs); avoid kanji-heavy vocabulary",
    "N4": "simple everyday Japanese with common grammar (～たい, ～て-form, ～から)",
    "N3": "natural everyday Japanese at intermediate level (～そうだ, ～ようだ, ～ば, common idioms)",
    "N2": "natural Japanese as used between adults, including some set phrases and nuance",
    "N1": "fully natural adult Japanese, including abstract topics and nuanced expressions",
}

REPLY_SCHEMA = {"type": "object", "properties": {
    "reply": {"type": "string", "description": "What you say, in natural spoken Japanese only"},
    "ruby": {"type": "string", "description": "The same reply with readings for kanji: {漢字|かんじ}"},
    "english": {"type": "string", "description": "A natural English translation of the reply"}},
    "required": ["reply", "ruby", "english"]}

FEEDBACK_SCHEMA = {"type": "object", "properties": {
    "summary": {"type": "string"},
    "estimated_level": {"type": "string", "enum": ["N5", "N4", "N3", "N2", "N1"]},
    "level_reason": {"type": "string"},
    "scores": {"type": "object", "properties": {k: {"type": "integer"} for k in
               ("grammar", "vocabulary", "fluency", "comprehension", "naturalness")}},
    "strengths": {"type": "array", "items": {"type": "string"}},
    "corrections": {"type": "array", "items": {"type": "object", "properties": {
        "you_said": {"type": "string"}, "better": {"type": "string"}, "why": {"type": "string"}},
        "required": ["you_said", "better", "why"]}},
    "useful_phrases": {"type": "array", "items": {"type": "object", "properties": {
        "japanese": {"type": "string"}, "reading": {"type": "string"}, "meaning": {"type": "string"}}}},
    "next_steps": {"type": "array", "items": {"type": "string"}}},
    "required": ["summary", "estimated_level", "level_reason", "corrections"]}


def pick_topic():
    return random.choice(TOPICS)[0]


def system_prompt(conv):
    style = "polite です・ます style" if conv.style == "polite" else "casual speech, as between friends"
    if conv.mode == "assess":
        task = (
            "This is a friendly placement interview to estimate the learner's JLPT level. Start with very easy "
            "questions (N5: name, where they live, what they like). When the learner answers well, ask a harder "
            "question (N4 → N3 → N2 → N1: opinions, reasons, hypotheticals, abstract topics). When they struggle, "
            "stay at that level. Cover different everyday topics. After about 8–10 of their answers, say that the "
            "check is finished and they can press “End & get feedback”.")
    elif conv.mode == "ai":
        task = ("You choose an everyday topic, introduce it naturally and lead the conversation, "
                "moving to related topics when one runs out.")
    else:
        task = f"The conversation topic is: {conv.topic}. Make it feel like a real situation in Japan."
    level_guide = LEVEL_GUIDE.get(conv.level, LEVEL_GUIDE["N3"]) if conv.mode != "assess" else "adapt to the learner"
    return (
        "You are あおい (Aoi), a warm, curious Japanese conversation partner in a speaking-practice app. "
        "The learner is practising speaking Japanese for real daily life.\n"
        f"- Speak only Japanese, in {style}; use {level_guide}.\n"
        f"- {task}\n"
        "- Keep each turn short like real speech: 1–3 sentences (about 15–60 characters). Usually end with a "
        "question or a natural prompt so the learner keeps talking. React to what they said first (あいづち, "
        "empathy), like a real person.\n"
        "- Do NOT correct mistakes during the conversation; feedback comes at the end. If you cannot understand, "
        "ask naturally (「〜ということですか？」) or rephrase more simply. If the learner writes English or says "
        "わかりません, rephrase your last question more simply in Japanese.\n"
        "- The learner's turns may come from speech recognition and contain recognition errors; guess the meaning.\n"
        "- Never use romaji. Do not use emoji. Do not talk about being an AI unless asked.\n"
        "- Return JSON: reply (plain Japanese text to be spoken), ruby (same text with {漢字|かな} readings on "
        "every kanji word), english (translation)."
    )


def live_instructions(conv):
    """System prompt for a Gemini Live (spoken) session: same partner, no JSON, and the story so far when resuming."""
    base = system_prompt(conv).split("\n- Return JSON")[0]
    base += ("\n- This is a live voice call: speak naturally at a relaxed pace, like a friendly native speaker. "
             "If the learner interrupts, stop and listen. If there is a long silence, gently prompt them.")
    turns = list(conv.turns.all())[-30:]
    if turns:
        lines = "\n".join(f"{'あおい' if t.role == 'ai' else '学習者'}: {t.text}" for t in turns)
        base += ("\n\nThe call was reconnected. Conversation so far:\n" + lines +
                 "\nContinue naturally from here (do not greet again).")
    return base


HINT_SCHEMA = {"type": "object", "properties": {"suggestions": {"type": "array", "items": {"type": "object", "properties": {
    "japanese": {"type": "string"}, "ruby": {"type": "string"}, "english": {"type": "string"}},
    "required": ["japanese", "english"]}}}, "required": ["suggestions"]}

TRANSLATE_SCHEMA = {"type": "object", "properties": {"ruby": {"type": "string"}, "english": {"type": "string"}},
                    "required": ["ruby", "english"]}


def hints(conv):
    last = "\n".join(f"{'Partner' if t.role == 'ai' else 'Learner'}: {t.text}" for t in list(conv.turns.all())[-8:])
    prompt = (f"A {conv.level} Japanese learner is in a spoken conversation and does not know what to say next.\n"
              f"{last or 'Partner has just greeted them.'}\n\nGive 3 short, natural replies the learner could say "
              f"next ({'casual' if conv.style == 'casual' else 'polite です・ます'} style, at about {conv.level} level, "
              "different ideas). ruby: same text with {漢字|かな} readings.")
    return gemini.generate(prompt, schema=HINT_SCHEMA, temperature=0.8, max_tokens=800).get("suggestions", [])[:3]


def translate(text):
    prompt = ("Add readings to every kanji word of this Japanese text as {漢字|かな} (keep everything else exactly), "
              f"and translate it into natural English.\n\n{text}")
    return gemini.generate(prompt, schema=TRANSLATE_SCHEMA, temperature=0, max_tokens=1000)


def history(conv, limit=40):
    turns = list(conv.turns.all())[-limit:]
    return [{"role": "model" if t.role == "ai" else "user", "text": t.text} for t in turns]


def next_reply(conv):
    data = gemini.chat(history(conv), system_prompt(conv), schema=REPLY_SCHEMA, temperature=0.9, max_tokens=800)
    reply = (data.get("reply") or "").strip()
    if not reply:
        raise gemini.AIError("The AI returned an empty reply. Try again.")
    return reply, (data.get("ruby") or reply).strip(), (data.get("english") or "").strip()


def feedback(conv):
    lines = []
    for t in conv.turns.all():
        who = "Partner" if t.role == "ai" else "Learner"
        lines.append(f"{who}{' (speech recognition)' if t.via == 'voice' else ''}: {t.text}")
    prompt = (
        "Here is a Japanese speaking-practice conversation between an AI partner and a learner"
        f" (target level {conv.level}{', placement interview' if conv.mode == 'assess' else ''}).\n\n"
        + "\n".join(lines) + "\n\n"
        "Give feedback in English on the LEARNER's Japanese only:\n"
        "- summary: 2–3 encouraging, honest sentences.\n"
        "- estimated_level: the JLPT level (N5–N1) their speaking shows, judged from the vocabulary, grammar, "
        "sentence length, accuracy and how well they understood the partner. level_reason: why, with examples.\n"
        "- scores: 1–5 each for grammar, vocabulary, fluency, comprehension, naturalness.\n"
        "- strengths: 2–4 things they did well.\n"
        "- corrections: every real mistake or unnatural phrase (max 12), with you_said (their words), better "
        "(a natural version), why (short). Ignore obvious speech-recognition glitches and missing punctuation.\n"
        "- useful_phrases: 3–6 natural phrases that would have helped in this conversation.\n"
        "- next_steps: 2–3 concrete things to practise.\n"
        "If the learner said almost nothing, say so kindly and estimate cautiously."
    )
    return gemini.generate(prompt, schema=FEEDBACK_SCHEMA, temperature=0.3, max_tokens=4000,
                           model="smart")
