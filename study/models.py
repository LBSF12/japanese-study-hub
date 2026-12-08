"""JLPT revision (N3, N2): syllabus, prepared content, exercises, and one shared review queue.

Content (replaceable by `load_n3_content` / `import_grammar_lists`):
    GrammarPoint, GrammarExample, GrammarSourceEntry, ReadingPassage, Exercise, ExerciseChoice
Progress (never touched by content loaders):
    Card, ReviewEvent, DaySession, StudySettings
"""

from datetime import timedelta

from django.db import models
from django.urls import reverse
from django.utils import timezone

PROVENANCE_CHOICES = [
    ("original", "Original practice content (written for this app)"),
    ("source", "Source-backed (from a supplied exam or list)"),
    ("draft", "Unverified extracted draft"),
]
STABLE_DAYS = 3
STUDY_LEVELS = [("N3", "N3"), ("N2", "N2")]  # levels with prepared content; switch in the sidebar
STABLE_INTERVAL = 14


class StudySettings(models.Model):
    daily_minutes = models.PositiveSmallIntegerField(default=45)
    new_grammar_per_day = models.PositiveSmallIntegerField(default=3)
    new_vocab_per_day = models.PositiveSmallIntegerField(default=10)
    readings_per_day = models.PositiveSmallIntegerField(default=1)
    backlog_limit = models.PositiveSmallIntegerField(
        default=60, help_text="When more reviews than this are due, no new items are added (half as many above half).")
    retry_gap = models.PositiveSmallIntegerField(
        default=4, help_text="Questions in between before a missed item comes back in the same session.")
    drill_minutes = models.PositiveSmallIntegerField(default=8)
    drill_size = models.PositiveSmallIntegerField(default=10)

    class Meta:
        verbose_name_plural = "study settings"

    def __str__(self):
        return "Study settings"

    @classmethod
    def load(cls):
        return cls.objects.get_or_create(pk=1)[0]


class GrammarPoint(models.Model):
    level = models.CharField(max_length=2, choices=STUDY_LEVELS, default="N3", db_index=True)
    key = models.CharField(max_length=80, help_text="Canonical pattern key used to merge list entries (unique per level).")
    pattern = models.CharField(max_length=80)
    pattern_reading = models.CharField(max_length=80, blank=True, help_text="Kana, only if the pattern has kanji.")
    meaning_en = models.CharField(max_length=200, blank=True)
    formation = models.TextField(blank=True)
    nuance = models.TextField(blank=True, help_text="Usage notes and restrictions.")
    contrast_with = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    contrast_note = models.TextField(blank=True)
    memory_cue = models.CharField(max_length=300, blank=True, help_text="Shown labelled as a learning aid.")
    explanation_source = models.CharField(max_length=20, choices=PROVENANCE_CHOICES, blank=True)
    order = models.PositiveIntegerField(default=1000)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "pattern"]
        constraints = [models.UniqueConstraint(fields=["level", "key"], name="unique_grammar_key_per_level")]

    def __str__(self):
        return self.pattern

    def get_absolute_url(self):
        return reverse("study:grammar_detail", args=[self.pk])

    @property
    def is_prepared(self):
        return bool(self.meaning_en and self.formation) and self.examples.count() >= 2


class GrammarExample(models.Model):
    point = models.ForeignKey(GrammarPoint, on_delete=models.CASCADE, related_name="examples")
    order = models.PositiveSmallIntegerField(default=0)
    ja = models.TextField(help_text="Furigana markup {漢字|かんじ}; target in [[…]].")
    en = models.TextField()

    class Meta:
        ordering = ["point", "order"]


class GrammarSourceEntry(models.Model):
    """One row of a supplied grammar list, with exactly where it was found."""

    SOURCE_CHOICES = [("jlptsensei_xlsx", "JLPT Grammar.xlsx (jlptsensei.com list)"),
                      ("passjapanesetest_pdf", "passjapanesetest.com_N3_Grammar.pdf")]

    source = models.CharField(max_length=30, choices=SOURCE_CHOICES)
    location = models.CharField(max_length=120, help_text="Sheet/row or page in the supplied file.")
    raw_pattern = models.CharField(max_length=120)
    raw_meaning = models.CharField(max_length=300, blank=True)
    points = models.ManyToManyField(GrammarPoint, related_name="source_entries")

    class Meta:
        ordering = ["source", "id"]
        constraints = [models.UniqueConstraint(fields=["source", "location"], name="unique_grammar_source_row")]

    def __str__(self):
        return f"{self.raw_pattern} ({self.location})"


class ReadingPassage(models.Model):
    KIND_CHOICES = [("notice", "Notice / information"), ("essay", "Short essay"), ("email", "Email / letter"),
                    ("dialogue", "Conversation")]
    level = models.CharField(max_length=2, choices=STUDY_LEVELS, default="N3", db_index=True)
    slug = models.SlugField(max_length=80, unique=True)
    title = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default="essay")
    difficulty = models.PositiveSmallIntegerField(default=1, help_text="1 = short and direct, 3 = longer.")
    text_ja = models.TextField()
    translation_en = models.TextField(blank=True)
    provenance = models.CharField(max_length=20, choices=PROVENANCE_CHOICES, default="original")
    source_ref = models.CharField(max_length=255, blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["difficulty", "order", "slug"]

    def __str__(self):
        return self.title


class Exercise(models.Model):
    KIND_CHOICES = [
        ("gap", "Grammar: sentence gap"), ("meaning", "Grammar: meaning in context"),
        ("order", "Grammar: sentence order (★)"), ("distinguish", "Grammar: similar patterns"),
        ("vocab_reading", "Kanji word → reading"), ("vocab_kanji", "Kana → correct kanji"),
        ("vocab_gap", "Vocabulary gap"), ("paraphrase", "Close paraphrase"), ("usage", "Correct usage"),
        ("reading", "Reading comprehension"),
    ]
    STATUS_CHOICES = [("draft", "Draft (hidden)"), ("verified", "Verified")]

    level = models.CharField(max_length=2, choices=STUDY_LEVELS, default="N3", db_index=True)
    slug = models.SlugField(max_length=80, unique=True)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    grammar_point = models.ForeignKey(GrammarPoint, null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="exercises")
    vocabulary = models.ForeignKey("vocab.Vocabulary", null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="exercises")
    passage = models.ForeignKey(ReadingPassage, null=True, blank=True, on_delete=models.CASCADE,
                                related_name="exercises")
    instruction = models.CharField(max_length=200, blank=True)
    prompt = models.TextField(help_text="Japanese prompt with markup. Gap: （　）. Order: ★ marks the asked slot.")
    hint = models.TextField(blank=True, help_text="Learning-mode hint (e.g. translation). Never shown in drills.")
    clue = models.TextField(help_text="Why the answer is right: the contextual clue.")
    alt_context_note = models.TextField(blank=True, help_text="When another option could work in a different context.")
    full_sentence = models.TextField(blank=True, help_text="Order questions: the completed sentence.")
    evidence = models.TextField(blank=True, help_text="Reading: exact text from the passage that supports the answer.")
    strategy = models.TextField(blank=True, help_text="Reading: the strategy this question teaches.")
    provenance = models.CharField(max_length=20, choices=PROVENANCE_CHOICES, default="original")
    source_ref = models.CharField(max_length=255, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="verified")
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "slug"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.slug}"

    @property
    def topic(self):
        if self.kind == "reading":
            return "reading"
        if self.kind.startswith("vocab") or self.kind in ("paraphrase", "usage"):
            return "vocab"
        return "grammar"

    def correct_choice(self):
        return next((c for c in self.choices.all() if c.is_correct), None)


class ExerciseChoice(models.Model):
    exercise = models.ForeignKey(Exercise, on_delete=models.CASCADE, related_name="choices")
    label = models.CharField(max_length=4)
    text = models.TextField()
    is_correct = models.BooleanField(default=False)
    why = models.TextField(help_text="Why this choice is right, or why it fails in this sentence.")

    class Meta:
        ordering = ["exercise", "label"]


class Card(models.Model):
    """Review state for one thing to remember. One per grammar point / word / exercise."""

    KIND_CHOICES = [("grammar", "Grammar recall"), ("vocab", "Word recall"), ("exercise", "Question")]
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    grammar_point = models.ForeignKey(GrammarPoint, null=True, blank=True, on_delete=models.CASCADE,
                                      related_name="cards")
    vocabulary = models.ForeignKey("vocab.Vocabulary", null=True, blank=True, on_delete=models.CASCADE,
                                   related_name="cards")
    exercise = models.ForeignKey(Exercise, null=True, blank=True, on_delete=models.CASCADE, related_name="cards")
    ease = models.FloatField(default=2.5)
    interval_days = models.PositiveIntegerField(default=0)
    reps = models.PositiveIntegerField(default=0)
    lapses = models.PositiveIntegerField(default=0)
    due_at = models.DateTimeField(default=timezone.now, db_index=True)
    introduced_at = models.DateTimeField(default=timezone.now)
    last_reviewed_at = models.DateTimeField(null=True, blank=True)
    last_rating = models.CharField(max_length=10, blank=True)
    last_lapse_at = models.DateTimeField(null=True, blank=True)
    mistake_open = models.BooleanField(default=False, db_index=True)
    success_days = models.JSONField(default=list, blank=True, help_text="Distinct dates with a successful recall.")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["grammar_point"], condition=models.Q(kind="grammar"), name="one_grammar_card"),
            models.UniqueConstraint(fields=["vocabulary"], condition=models.Q(kind="vocab"), name="one_vocab_card"),
            models.UniqueConstraint(fields=["exercise"], condition=models.Q(kind="exercise"), name="one_exercise_card"),
        ]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.target}"

    @property
    def target(self):
        return self.grammar_point or self.vocabulary or self.exercise

    @property
    def topic(self):
        if self.kind == "exercise" and self.exercise:
            return self.exercise.topic
        return "grammar" if self.kind == "grammar" else "vocab"

    def label(self, now=None):
        """New / Learning / Review due / Stable — stability needs success on several different days."""
        now = now or timezone.now()
        if self.reps == 0 and self.lapses == 0 and not self.last_reviewed_at:
            return "New"
        if self.due_at <= now:
            return "Review due"
        if len(self.success_days) >= STABLE_DAYS and self.interval_days >= STABLE_INTERVAL:
            return "Stable"
        return "Learning"


class DaySession(models.Model):
    KIND_CHOICES = [("today", "Today"), ("topic", "Focused practice"), ("drill", "Timed drill")]
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default="today")
    title = models.CharField(max_length=200, default="Today")
    created_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    queue = models.JSONField(default=list, help_text='Items like {"t": "card", "id": 3}.')
    position = models.PositiveIntegerField(default=0)
    requeued = models.JSONField(default=list, blank=True, help_text="Card ids already re-inserted this session.")
    pending = models.JSONField(default=dict, blank=True, help_text="Answered question waiting for a self-rating.")
    plan_note = models.TextField(blank=True)
    budget_minutes = models.PositiveSmallIntegerField(default=45)
    deadline_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} {self.created_at:%Y-%m-%d %H:%M}"

    def get_absolute_url(self):
        return reverse("study:session", args=[self.pk])

    @property
    def is_timed(self):
        return self.deadline_at is not None

    def remaining_seconds(self, now=None):
        if not self.deadline_at:
            return None
        return max(0, int((self.deadline_at - (now or timezone.now())).total_seconds()))

    def is_expired(self, now=None):
        return bool(self.deadline_at) and (now or timezone.now()) >= self.deadline_at

    @staticmethod
    def deadline_for(start, minutes):
        return start + timedelta(minutes=minutes)


class ReviewEvent(models.Model):
    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name="events")
    session = models.ForeignKey(DaySession, null=True, blank=True, on_delete=models.SET_NULL, related_name="events")
    at = models.DateTimeField(default=timezone.now, db_index=True)
    rating = models.CharField(max_length=10)
    correct = models.BooleanField(null=True, help_text="Null for self-rated recall cards.")
    hinted = models.BooleanField(default=False, help_text="A hint or furigana/translation was revealed first.")
    timed = models.BooleanField(default=False)
    topic = models.CharField(max_length=10)
    qtype = models.CharField(max_length=20)
    choice = models.ForeignKey(ExerciseChoice, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-at"]
