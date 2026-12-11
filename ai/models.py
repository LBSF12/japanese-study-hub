from django.db import models


class Explanation(models.Model):
    """A cached AI answer, so the same question never costs a second request."""

    cache_key = models.CharField(max_length=200, unique=True)
    kind = models.CharField(max_length=30, help_text="exercise, mock-question, free …")
    question = models.TextField(help_text="What was asked (shown in admin for checking).")
    answer = models.TextField()
    model = models.CharField(max_length=60, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.kind}: {self.cache_key}"
