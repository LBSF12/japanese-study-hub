from django.db import models

LEVEL_CHOICES = [("N5", "N5"), ("N4", "N4"), ("N3", "N3"), ("N2", "N2"), ("N1", "N1")]
LEVEL_CODES = [code for code, _ in LEVEL_CHOICES]
DEFAULT_LEVEL = "N3"


class LearnerPreference(models.Model):
    """Single-row table holding the learner's settings (single-user app)."""

    current_level = models.CharField(
        max_length=3, choices=LEVEL_CHOICES + [("ALL", "All levels")], default=DEFAULT_LEVEL
    )
    new_cards_per_session = models.PositiveSmallIntegerField(default=10)

    class Meta:
        verbose_name = "learner preference"

    def __str__(self):
        return f"Preferences (level {self.current_level})"

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class StudySession(models.Model):
    """One sitting of study. Phase 1 records vocabulary reviews."""

    KIND_VOCAB_REVIEW = "vocab_review"
    KIND_CHOICES = [(KIND_VOCAB_REVIEW, "Vocabulary review")]

    kind = models.CharField(max_length=30, choices=KIND_CHOICES, default=KIND_VOCAB_REVIEW)
    level = models.CharField(max_length=3, blank=True, help_text="Blank means all levels.")
    filters = models.JSONField(default=dict, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    last_activity_at = models.DateTimeField(auto_now=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    items_count = models.PositiveIntegerField(default=0)
    correct_count = models.PositiveIntegerField(default=0)
    new_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.get_kind_display()} #{self.pk}"

    @property
    def accuracy_percent(self):
        if not self.items_count:
            return None
        return round(100 * self.correct_count / self.items_count)

    @property
    def duration(self):
        end = self.ended_at or self.last_activity_at
        return end - self.started_at if end else None
