import uuid

from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.models import LEVEL_CHOICES, StudySession


class Tag(models.Model):
    name = models.CharField(max_length=50, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class ImportBatch(models.Model):
    """An uploaded vocabulary file, kept as text so it can be previewed then applied.

    The upload is never written to disk, so the original filename is only a
    display label and cannot influence a file path.
    """

    STATUS_UPLOADED = "uploaded"
    STATUS_MAPPED = "mapped"
    STATUS_APPLIED = "applied"
    STATUS_CHOICES = [
        (STATUS_UPLOADED, "Uploaded"),
        (STATUS_MAPPED, "Columns mapped"),
        (STATUS_APPLIED, "Applied"),
    ]

    original_filename = models.CharField(max_length=255)
    raw_text = models.TextField()
    delimiter = models.CharField(max_length=1, default=",")
    has_header = models.BooleanField(default=True)
    default_level = models.CharField(max_length=2, choices=LEVEL_CHOICES, blank=True)
    mapping = models.JSONField(default=dict, blank=True)
    source_note = models.CharField(
        max_length=255, blank=True, help_text="Where this list came from and any licensing notes."
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_UPLOADED)
    created_at = models.DateTimeField(auto_now_add=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    created_count = models.PositiveIntegerField(default=0)
    updated_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "import batches"

    def __str__(self):
        return f"{self.original_filename} ({self.get_status_display()})"

    @property
    def delimiter_label(self):
        return "Tab (TSV)" if self.delimiter == "\t" else f"'{self.delimiter}' (CSV)"


class Vocabulary(models.Model):
    """Replaceable learning content. Learner progress lives in separate tables."""

    uid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False,
                           help_text="Stable identifier used in exports (e.g. Anki).")
    level = models.CharField(max_length=2, choices=LEVEL_CHOICES, db_index=True)
    word = models.CharField(max_length=100)
    reading = models.CharField(max_length=100, blank=True)
    meaning_en = models.CharField("meaning (English)", max_length=500)
    example_ja = models.TextField("example (Japanese)", blank=True)
    example_en = models.TextField("example (English)", blank=True)
    notes = models.TextField(blank=True, help_text="Your own original notes.")
    kanji_note = models.CharField(max_length=300, blank=True,
                                  help_text="Kanji meaning or a visual distinction worth remembering.")
    tags = models.ManyToManyField(Tag, blank=True, related_name="vocabulary")
    bunpro_url = models.URLField("Bunpro URL", blank=True)
    bunpro_verified = models.BooleanField(
        "Bunpro link verified", default=False,
        help_text="Tick only after opening the link and confirming it is the right entry.",
    )
    source_note = models.CharField(max_length=255, blank=True)
    import_batch = models.ForeignKey(ImportBatch, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="vocabulary")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["level", "word"]
        verbose_name_plural = "vocabulary"
        constraints = [
            models.UniqueConstraint(fields=["level", "word", "reading"], name="unique_vocab_key"),
        ]

    def __str__(self):
        return f"{self.word} ({self.reading})" if self.reading else self.word

    def get_absolute_url(self):
        return reverse("vocab:detail", args=[self.pk])

    @property
    def stable_id(self):
        return f"jsh-vocab-{self.uid}"

    @property
    def show_ruby(self):
        return bool(self.reading) and self.reading != self.word


class ReviewState(models.Model):
    """Learner progress for one word. Survives content re-imports."""

    vocabulary = models.OneToOneField(Vocabulary, on_delete=models.CASCADE, related_name="review_state")
    ease = models.FloatField(default=2.5)
    interval_days = models.PositiveIntegerField(default=0)
    repetitions = models.PositiveIntegerField(default=0)
    lapses = models.PositiveIntegerField(default=0)
    due_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_reviewed_at = models.DateTimeField(null=True, blank=True)
    last_rating = models.CharField(max_length=10, blank=True)
    last_lapse_at = models.DateTimeField(null=True, blank=True)
    mistake_resolved_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Review state for {self.vocabulary}"

    @property
    def in_mistake_notebook(self):
        if not self.last_lapse_at:
            return False
        return not self.mistake_resolved_at or self.last_lapse_at > self.mistake_resolved_at


class ReviewLog(models.Model):
    RATING_CHOICES = [("again", "Again"), ("hard", "Hard"), ("good", "Good"), ("easy", "Easy")]

    vocabulary = models.ForeignKey(Vocabulary, on_delete=models.CASCADE, related_name="review_logs")
    session = models.ForeignKey(StudySession, null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="review_logs")
    rating = models.CharField(max_length=10, choices=RATING_CHOICES)
    reviewed_at = models.DateTimeField(default=timezone.now, db_index=True)
    was_new = models.BooleanField(default=False)
    interval_before = models.PositiveIntegerField(default=0)
    interval_after = models.PositiveIntegerField(default=0)
    ease_after = models.FloatField(default=2.5)

    class Meta:
        ordering = ["-reviewed_at"]

    def __str__(self):
        return f"{self.vocabulary} → {self.rating}"


class SavedWord(models.Model):
    vocabulary = models.OneToOneField(Vocabulary, on_delete=models.CASCADE, related_name="saved")
    saved_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-saved_at"]

    def __str__(self):
        return f"Saved: {self.vocabulary}"


class WordMark(models.Model):
    """The learner's own "I know this word" / "I don't know it yet" mark from the word grid.

    Separate from spaced review: known words are skipped as new words in Today,
    words marked "don't know" are introduced first. Deleting a mark resets the word."""

    vocabulary = models.OneToOneField(Vocabulary, on_delete=models.CASCADE, related_name="mark")
    known = models.BooleanField()
    marked_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.vocabulary}: {'known' if self.known else "don't know"}"
