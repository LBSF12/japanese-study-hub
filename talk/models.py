"""Speaking practice: a conversation with an AI partner, then feedback."""
from django.db import models

LEVELS = [("N5", "N5 · beginner"), ("N4", "N4"), ("N3", "N3 · intermediate"), ("N2", "N2"), ("N1", "N1 · advanced")]
MODES = [("ai", "AI chooses and leads"), ("topic", "I choose the topic"), ("random", "Random topic"),
         ("assess", "Level check (placement interview)")]
STYLES = [("polite", "Polite (です・ます)"), ("casual", "Casual (friends)")]


class Conversation(models.Model):
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    mode = models.CharField(max_length=10, choices=MODES, default="ai")
    level = models.CharField(max_length=2, choices=LEVELS, default="N3")
    style = models.CharField(max_length=10, choices=STYLES, default="polite")
    topic = models.CharField(max_length=200, blank=True)
    feedback = models.JSONField(default=dict, blank=True)
    estimated_level = models.CharField(max_length=2, blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.started_at:%Y-%m-%d} · {self.topic or self.get_mode_display()}"

    @property
    def my_turns(self):
        return self.turns.filter(role="me").count()


class Turn(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="turns")
    role = models.CharField(max_length=3, choices=[("ai", "AI"), ("me", "Me")])
    text = models.TextField(help_text="What was said (plain Japanese).")
    ruby = models.TextField(blank=True, help_text="AI turns: the same text with {漢字|かな} readings.")
    english = models.TextField(blank=True)
    via = models.CharField(max_length=5, blank=True, help_text="voice or text (learner turns)")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["conversation", "id"]

    def __str__(self):
        return f"{self.role}: {self.text[:40]}"
