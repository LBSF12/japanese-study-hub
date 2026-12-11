"""Explain-why for practice questions.

Both the app's own exercises and imported mock-exam questions are turned into a
plain description (question, choices, the learner's answer, the key) and sent to
Gemini with a tutor prompt. Answers are cached in ai.Explanation.
"""
import hashlib

from . import config, gemini
from .models import Explanation

TUTOR = (
    "You are a patient, precise Japanese teacher helping a learner prepare for the JLPT. "
    "Explain in {lang}. Be concrete and short (under 220 words). Structure:\n"
    "1. Why the correct answer is right (meaning, grammar or the clue in the sentence/passage).\n"
    "2. Why the learner's choice is wrong, if they chose one, and when it WOULD be right.\n"
    "3. One extra natural example sentence using the correct answer, with a translation.\n"
    "Quote Japanese with readings for difficult kanji in brackets, e.g. 普及(ふきゅう). "
    "If the given answer key looks wrong, say so politely instead of inventing a justification. "
    "Use plain text with short paragraphs or '-' bullets; no tables, no headings with #."
)
LANG = {"en": "English", "ja": "simple Japanese (N4 level)", "fr": "French"}


def describe(question, choices, correct, chosen=None, context="", extra=""):
    lines = []
    if context:
        lines.append(f"Context / passage:\n{context.strip()}\n")
    lines.append(f"Question:\n{question.strip()}")
    lines.append("Choices:")
    for i, c in enumerate(choices, 1):
        lines.append(f"  {i}. {c}")
    lines.append(f"Correct answer (answer key): {correct}")
    if chosen:
        lines.append(f"The learner chose: {chosen}")
    if extra:
        lines.append(f"Notes from the answer book (may be in Chinese): {extra.strip()}")
    return "\n".join(lines)


def explain(kind, ref, description, follow_up=""):
    """Return (text, cached?). `ref` identifies the question; the learner's choice is part of the cache key."""
    lang = config.load().get("explain_language", "en")
    digest = hashlib.sha1(f"{description}\n{follow_up}\n{lang}".encode("utf-8")).hexdigest()[:16]
    key = f"{kind}:{ref}:{digest}"
    hit = Explanation.objects.filter(cache_key=key).first()
    if hit:
        return hit.answer, True
    prompt = description + (f"\n\nThe learner asks a follow-up question: {follow_up.strip()}" if follow_up else "")
    text = gemini.generate(prompt, system=TUTOR.format(lang=LANG.get(lang, "English")), temperature=0.3, max_tokens=1500)
    Explanation.objects.create(cache_key=key, kind=kind, question=prompt[:4000], answer=text,
                               model=config.load().get("model", ""))
    return text, False
