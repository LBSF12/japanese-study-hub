"""Japanese text markup, rendered safely (text is HTML-escaped first).

    {漢字|かんじ}  furigana, only where a reading was entered by a person
    [[word]]       underlined target
    blank line     new paragraph
    evidence       exact spans (one per line) wrapped in <mark> on reading results
"""

import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()

RUBY_RE = re.compile(r"\{([^{}|\n]+)\|([^{}|\n]+)\}")
TARGET_RE = re.compile(r"\[\[([^\[\]\n]+)\]\]")
OPEN, CLOSE = "\x01", "\x02"


def render_inline(text, spans=()):
    html = escape(text or "")
    for span in spans:
        esc = escape(span)
        if esc and esc in html:
            html = html.replace(esc, OPEN + esc + CLOSE, 1)
    html = RUBY_RE.sub(r"<ruby>\1<rt>\2</rt></ruby>", html)
    html = TARGET_RE.sub(r'<span class="target-word">\1</span>', html)
    html = html.replace(OPEN, '<mark class="evidence">').replace(CLOSE, "</mark>")
    return html.replace("\n", "<br>")


def plain_text(text):
    return TARGET_RE.sub(r"\1", RUBY_RE.sub(r"\1", text or ""))


def evidence_spans(evidence):
    return [s.strip() for s in (evidence or "").split("\n") if s.strip()]


@register.filter
def jmarkup(text):
    return mark_safe(render_inline(text))


@register.filter
def jparagraphs(text, evidence=""):
    spans = evidence_spans(evidence) if isinstance(evidence, str) else list(evidence or [])
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", (text or "").replace("\r\n", "\n")) if p.strip()]
    return mark_safe("".join(f"<p>{render_inline(p, spans)}</p>" for p in paragraphs))


@register.filter
def plain(text):
    return plain_text(text)


@register.filter
def get_item(mapping, key):
    return mapping.get(key) if mapping else None
