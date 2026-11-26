"""Find sentences in the app's own content that use a word (fallback when a word has no example).

Only sentences already in the app are shown, labelled with where they come from; nothing is generated.
"""

import re

KANA_END = re.compile(r"[ぁ-ゖ]$")
SENTENCE_END = re.compile(r"(?<=[。！？])")


def _stems(word):
    """The word itself, plus the stem of an inflecting word (調べる → 調べ) when the stem is still specific."""
    stems = [word]
    if KANA_END.search(word) and len(word) >= 3 and re.search(r"[一-鿿]", word):
        stems.append(word[:-1])
    return stems


def find_sentences(vocab, limit=2):
    from study.models import GrammarExample, ReadingPassage
    from study.templatetags.jtext import plain_text

    from .models import Vocabulary

    if len(vocab.word) < 2:
        return []  # one character (空, 汗) would also match inside other words (空気, 空港)
    stems = _stems(vocab.word)

    def hit(markup):
        text = plain_text(markup)
        return any(s in text for s in stems)

    found = []
    for v in Vocabulary.objects.exclude(pk=vocab.pk).exclude(example_ja=""):
        if hit(v.example_ja):
            found.append({"ja": v.example_ja, "en": v.example_en, "source": f"example for {v.word}"})
    for ex in GrammarExample.objects.select_related("point"):
        if hit(ex.ja):
            found.append({"ja": ex.ja, "en": ex.en, "source": f"grammar example ({ex.point.pattern})"})
    for p in ReadingPassage.objects.all():
        for paragraph in p.text_ja.split("\n"):
            for sentence in SENTENCE_END.split(paragraph):
                if sentence.strip() and hit(sentence) and sentence.count("{") == sentence.count("}"):
                    found.append({"ja": sentence.strip(), "en": "", "source": f"reading passage “{p.title}”"})
    found.sort(key=lambda s: len(plain_text(s["ja"])))  # shortest first: easiest to read
    return found[:limit]
