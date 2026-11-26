"""LEGACY (kept for its data): earlier exam-style content, attempts and audio references.

The N3 revision app (study) replaces this app's screens. These tables are kept so earlier
attempts, the 2024-12 drafts and registered audio stay in the database.

Exam-style content (replaceable) and learner attempts (progress).

Content: ExamSession → Section → Passage / Question → Choice.
Progress: Attempt → Answer. Answers PROTECT the questions they reference, so
content edits can't silently delete a learner's history.
"""

import uuid
from datetime import timedelta

from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.models import LEVEL_CHOICES

EXPLANATION_SOURCE_CHOICES = [
    ("original", "Original (written for this app or by you)"),
    ("source", "From the supplied source document"),
]


class AudioAsset(models.Model):
    """A local MP3 referenced in place (root key + relative path) or uploaded to private storage."""

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    title = models.CharField(max_length=200)
    root_key = models.CharField(max_length=30, editable=False)
    relative_path = models.CharField(max_length=500, editable=False)
    original_filename = models.CharField(max_length=255, editable=False)
    size_bytes = models.PositiveBigIntegerField(default=0, editable=False)
    level = models.CharField(max_length=2, choices=LEVEL_CHOICES, blank=True)
    year = models.PositiveSmallIntegerField(null=True, blank=True)
    month = models.PositiveSmallIntegerField(null=True, blank=True)
    exam = models.ForeignKey("ExamSession", null=True, blank=True, on_delete=models.SET_NULL, related_name="audio")
    source_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["level", "-year", "-month", "title"]
        constraints = [models.UniqueConstraint(fields=["root_key", "relative_path"], name="unique_audio_path")]

    def __str__(self):
        return self.title



class ExamSession(models.Model):
    SOURCE_DEMO = "demo"
    SOURCE_CHOICES = [
        (SOURCE_DEMO, "Original demo content"),
        ("past_exam", "Supplied past exam"),
        ("own", "My own questions"),
        ("other", "Other"),
    ]

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    title = models.CharField(max_length=200)
    level = models.CharField(max_length=2, choices=LEVEL_CHOICES, db_index=True)
    year = models.PositiveSmallIntegerField(null=True, blank=True)
    month = models.PositiveSmallIntegerField(null=True, blank=True)
    source_kind = models.CharField(max_length=20, choices=SOURCE_CHOICES, default="own")
    source_note = models.TextField(blank=True, help_text="Where this came from and any licensing notes.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["level", "-year", "-month", "title"]

    def __str__(self):
        return self.title

    @property
    def is_demo(self):
        return self.source_kind == self.SOURCE_DEMO


class Section(models.Model):
    KIND_CHOICES = [
        ("vocabulary", "Vocabulary (文字・語彙)"),
        ("grammar", "Grammar (文法)"),
        ("reading", "Reading (読解)"),
        ("listening", "Listening (聴解)"),
    ]

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    exam = models.ForeignKey(ExamSession, on_delete=models.CASCADE, related_name="sections")
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    title = models.CharField(max_length=200)
    instructions = models.TextField(blank=True)
    order = models.PositiveSmallIntegerField(default=0)
    default_time_limit_minutes = models.PositiveSmallIntegerField(default=10)
    audio = models.ForeignKey(AudioAsset, null=True, blank=True, on_delete=models.SET_NULL, related_name="sections",
                              help_text="Full listening track for this section.")

    class Meta:
        ordering = ["exam", "order", "pk"]

    def __str__(self):
        return f"{self.exam} · {self.title}"


    def reviewed_questions(self):
        return self.questions.filter(status=Question.STATUS_REVIEWED).order_by("order", "pk")


class Passage(models.Model):
    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="passages")
    order = models.PositiveSmallIntegerField(default=0)
    title = models.CharField(max_length=200, blank=True)
    text_ja = models.TextField(
        "text (Japanese)",
        help_text="Furigana: {漢字|かんじ}. Underline a target: [[word]]. Blank line = new paragraph.",
    )
    translation_en = models.TextField("translation (English)", blank=True)
    translation_source = models.CharField(max_length=20, choices=EXPLANATION_SOURCE_CHOICES, default="original")
    source_file = models.CharField(max_length=255, blank=True)
    source_page = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["section", "order", "pk"]

    def __str__(self):
        return self.title or f"Passage {self.pk}"


class Question(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_REVIEWED = "reviewed"
    STATUS_CHOICES = [(STATUS_DRAFT, "Draft"), (STATUS_REVIEWED, "Reviewed")]

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name="questions")
    passage = models.ForeignKey(Passage, null=True, blank=True, on_delete=models.SET_NULL, related_name="questions")
    group_label = models.CharField(max_length=40, blank=True, help_text="Question group as printed, e.g. 問題5.")
    number = models.CharField(max_length=10, help_text="Question number as printed, e.g. 28.")
    order = models.PositiveIntegerField(default=0)
    stem = models.TextField(help_text="Same markup as passages: {漢字|かんじ} and [[target]].")
    explanation = models.TextField(blank=True)
    explanation_source = models.CharField(max_length=20, choices=EXPLANATION_SOURCE_CHOICES, default="original")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_DRAFT, db_index=True)
    source_file = models.CharField(max_length=255, blank=True)
    source_page = models.PositiveIntegerField(null=True, blank=True)
    # Draft import
    answer_key_label = models.CharField(max_length=5, blank=True,
                                        help_text="Correct choice label as given in the answer key.")
    answer_key_source = models.CharField(max_length=255, blank=True, help_text="Where the key came from (file, page).")
    extraction_note = models.TextField(blank=True, help_text="What could not be extracted automatically.")
    # Listening
    audio = models.ForeignKey(AudioAsset, null=True, blank=True, on_delete=models.SET_NULL, related_name="questions",
                              help_text="Leave blank to use the section's track.")
    audio_start = models.DecimalField("clip start (s)", max_digits=8, decimal_places=2, null=True, blank=True)
    audio_end = models.DecimalField("clip end (s)", max_digits=8, decimal_places=2, null=True, blank=True)
    timestamps_verified = models.BooleanField(
        default=False, help_text="Tick only after listening to the clip and confirming it matches the question.")
    transcript = models.TextField(blank=True, help_text="Listening script for this question, if available.")
    transcript_source = models.CharField(max_length=20, choices=EXPLANATION_SOURCE_CHOICES, default="source")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["section", "order", "pk"]

    def __str__(self):
        return f"Q{self.number} ({self.get_status_display()})"

    @property
    def effective_audio(self):
        return self.audio or self.section.audio

    @property
    def has_clip(self):
        """A clip is offered only with verified, sensible timestamps."""
        return (self.timestamps_verified and self.audio_start is not None and self.audio_end is not None
                and self.audio_end > self.audio_start)

    def correct_choice(self):
        return next((c for c in self.choices.all() if c.is_correct), None)

    def review_problems(self):
        """Reasons this question can't be marked reviewed (empty list = OK)."""
        problems = []
        choices = list(self.choices.all())
        if not self.stem.strip():
            problems.append("The question text is empty.")
        if len(choices) < 2:
            problems.append("At least two choices are needed.")
        correct = sum(1 for c in choices if c.is_correct)
        if correct != 1:
            problems.append(f"Exactly one choice must be marked correct (found {correct}).")
        if any(not c.text.strip() for c in choices):
            problems.append("Every choice needs text.")
        marked = next((c for c in choices if c.is_correct), None)
        if self.answer_key_label and marked and marked.label != self.answer_key_label:
            problems.append(f"The correct choice ({marked.label}) differs from the answer key "
                            f"({self.answer_key_label}). Fix one of them.")
        if self.section.kind == "listening" and not self.effective_audio:
            problems.append("Listening questions need an audio track (on the question or its section).")
        return problems


class Choice(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="choices")
    label = models.CharField(max_length=5, help_text="As printed, e.g. 1.")
    text = models.TextField()
    is_correct = models.BooleanField(default=False)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["question", "order", "pk"]

    def __str__(self):
        return f"{self.label}. {self.text[:40]}"


class Attempt(models.Model):
    MODE_LEARN = "learn"
    MODE_PRACTICE = "practice"
    MODE_CHOICES = [(MODE_LEARN, "Learning"), (MODE_PRACTICE, "Timed practice")]
    REASON_CHOICES = [("submitted", "Submitted"), ("expired", "Time expired")]

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    section = models.ForeignKey(Section, null=True, blank=True, on_delete=models.PROTECT, related_name="attempts")
    title = models.CharField(max_length=200)
    mode = models.CharField(max_length=10, choices=MODE_CHOICES)
    question_ids = models.JSONField(default=list, help_text="Ordered question ids, fixed at start.")
    started_at = models.DateTimeField(default=timezone.now)
    time_limit_seconds = models.PositiveIntegerField(null=True, blank=True)
    deadline_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    finish_reason = models.CharField(max_length=10, choices=REASON_CHOICES, blank=True)
    correct_count = models.PositiveIntegerField(default=0)
    total_count = models.PositiveIntegerField(default=0)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="retries")

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.title} ({self.get_mode_display()})"


    @property
    def is_timed(self):
        return self.mode == self.MODE_PRACTICE and self.deadline_at is not None

    def remaining_seconds(self, now=None):
        if not self.is_timed:
            return None
        now = now or timezone.now()
        return max(0, int((self.deadline_at - now).total_seconds()))

    def is_expired(self, now=None):
        return self.is_timed and (now or timezone.now()) >= self.deadline_at

    @property
    def accuracy_percent(self):
        if not self.total_count or not self.finished_at:
            return None
        return round(100 * self.correct_count / self.total_count)

    @property
    def duration(self):
        if not self.finished_at:
            return None
        return self.finished_at - self.started_at

    @staticmethod
    def deadline_for(start, minutes):
        return start + timedelta(minutes=minutes)


class Answer(models.Model):
    attempt = models.ForeignKey(Attempt, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name="answers")
    choice = models.ForeignKey(Choice, null=True, blank=True, on_delete=models.PROTECT, related_name="answers")
    answered_at = models.DateTimeField(default=timezone.now)
    is_correct = models.BooleanField(null=True, help_text="Set when checked (learning) or at finalization.")
    checked = models.BooleanField(default=False, help_text="Learning mode: feedback shown.")
    explanation_viewed = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["attempt", "question"], name="one_answer_per_question")]

    def __str__(self):
        return f"{self.attempt} · Q{self.question.number}"
