"""Estimated JLPT score for a mock exam.

The real JLPT uses scaled scores (equated across sessions), which cannot be reproduced exactly.
This estimate gives every question points by 問題 type, then scales each scoring section to its
official range (0–60, or 0–120 for N4/N5 language knowledge + reading) and applies the official
pass marks: a total pass mark and a minimum per scoring section.
"""

# Points per question by 問題 type (reading questions weigh more, as on the real test).
TYPE_POINTS = {"reading_short": 3, "reading_medium": 4, "reading_long": 4, "reading_integrated": 4,
               "reading_thematic": 4, "reading_info": 4}

# Scoring sections: (code, Japanese title, English title, section kinds, max scaled score, minimum to pass)
GROUPS = {
    "upper": [  # N1–N3
        ("language", "言語知識", "Vocabulary & grammar", ("vocab", "grammar"), 60, 19),
        ("reading", "読解", "Reading", ("reading",), 60, 19),
        ("listening", "聴解", "Listening", ("listening",), 60, 19),
    ],
    "lower": [  # N4–N5
        ("language", "言語知識・読解", "Vocabulary, grammar & reading", ("vocab", "grammar", "reading"), 120, 38),
        ("listening", "聴解", "Listening", ("listening",), 60, 19),
    ],
}
PASS_TOTAL = {"N1": 100, "N2": 90, "N3": 95, "N4": 90, "N5": 80}


def points(mondai_type):
    return TYPE_POINTS.get(mondai_type or "", 1)


def groups_for(level):
    return GROUPS["lower" if level in ("N4", "N5") else "upper"]


def attempt_points(attempt, questions=None):
    """(points, max points) for one attempt; questions without an answer key are not counted."""
    qs = questions if questions is not None else _questions(attempt.section)
    got = total = 0
    for q in qs:
        if not q.answer:
            continue
        p = points(q.mondai.type)
        total += p
        if attempt.answers.get(f"{q.mondai.number}.{q.number}") == q.answer:
            got += p
    return got, total


def _questions(section):
    from .models import MockQuestion

    return list(MockQuestion.objects.filter(mondai__section=section).select_related("mondai"))


def best_attempts(exam):
    """The best finished attempt per section kind."""
    best = {}
    for s in exam.sections.all():
        for a in s.attempts.filter(finished_at__isnull=False):
            ratio = a.points / a.max_points if a.max_points else 0
            cur = best.get(s.kind)
            if cur is None or ratio > (cur.points / cur.max_points if cur.max_points else 0):
                best[s.kind] = a
    return best


def exam_report(exam):
    """Per scoring section: rows per 問題 (from the best attempt of each section), raw and scaled score."""
    best = best_attempts(exam)
    sections = {s.kind: s for s in exam.sections.all()}
    out, total, all_done = [], 0, True
    for code, ja, en, kinds, scale, minimum in groups_for(exam.level):
        rows, got, mx, done = [], 0, 0, True
        for kind in kinds:
            sec = sections.get(kind)
            if not sec:
                continue
            att = best.get(kind)
            done = done and att is not None
            for md in sec.mondai.prefetch_related("questions"):
                qs = [q for q in md.questions.all() if q.answer]
                if not qs:
                    continue
                p = points(md.type)
                right = sum(1 for q in qs if att and att.answers.get(f"{md.number}.{q.number}") == q.answer)
                rows.append({"label": f"{sec.short_ja} 問題{md.number}" if len(kinds) > 1 else f"問題{md.number}",
                             "pts": p, "right": right, "count": len(qs), "score": right * p, "max": len(qs) * p,
                             "pct": round(100 * right / len(qs))})
                got += right * p
                mx += len(qs) * p
        scaled = round(got / mx * scale) if mx else 0
        all_done = all_done and done
        total += scaled
        out.append({"code": code, "ja": ja, "en": en, "rows": rows, "raw": got, "max": mx, "scale": scale,
                     "scaled": scaled, "minimum": minimum, "ok": scaled >= minimum, "done": done,
                     "right": sum(r["right"] for r in rows), "count": sum(r["count"] for r in rows),
                     "pct": round(100 * got / mx) if mx else 0})
    max_total = sum(g["scale"] for g in out)
    pass_mark = PASS_TOTAL.get(exam.level, 90)
    return {"groups": out, "total": total, "max_total": max_total, "pass_mark": pass_mark,
            "complete": all_done and bool(out),
            "passed": all_done and total >= pass_mark and all(g["ok"] for g in out),
            "marked": sum(1 for g in out if g["done"])}
