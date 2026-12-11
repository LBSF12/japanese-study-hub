"""Full mock exams built from past papers the learner owns.

Exam text lives in private JSON files (settings.MOCK_DIR) and is loaded into
these tables; PDFs and MP3s are read in place from settings.EXAMS_DIR.
Layout (like Bunpro's practice tests): every exam has four timed sections —
vocabulary, grammar, reading, listening — made of 問題 (mondai) blocks of questions.
"""
from django.db import models

from core.models import LEVEL_CHOICES

SECTION_KINDS = [("vocab", "Vocabulary"), ("grammar", "Grammar"), ("reading", "Reading"), ("listening", "Listening")]
SECTION_TITLES_JA = {"vocab": "言語知識（文字・語彙）", "grammar": "言語知識（文法）", "reading": "読解", "listening": "聴解"}
SECTION_SHORT_JA = {"vocab": "語彙", "grammar": "文法", "reading": "読解", "listening": "聴解"}
# Minutes per section: the official times, with the shared 文法・読解 (N3–N5) or
# 言語知識・読解 (N1/N2) time split between the parts.
SECTION_MINUTES = {
    "N5": {"vocab": 20, "grammar": 15, "reading": 25, "listening": 30},
    "N4": {"vocab": 25, "grammar": 20, "reading": 35, "listening": 35},
    "N3": {"vocab": 30, "grammar": 35, "reading": 35, "listening": 40},
    "N2": {"vocab": 25, "grammar": 25, "reading": 55, "listening": 50},
    "N1": {"vocab": 25, "grammar": 25, "reading": 60, "listening": 55},
}
MONDAI_TYPES = {
    "kanji_reading": "漢字読み (Kanji reading)", "orthography": "表記 (Writing in kanji)",
    "word_formation": "語形成 (Word formation)", "context": "文脈規定 (Fill in the word)",
    "paraphrase": "言い換え類義 (Closest meaning)", "usage": "用法 (Correct usage)",
    "grammar_form": "文法形式の判断 (Grammar form)", "sentence_order": "文の組み立て (Sentence order ★)",
    "text_grammar": "文章の文法 (Grammar in a passage)", "reading_short": "内容理解・短文 (Short passages)",
    "reading_medium": "内容理解・中文 (Medium passages)", "reading_long": "内容理解・長文 (Long passage)",
    "reading_integrated": "統合理解 (Comparing texts)", "reading_thematic": "主張理解 (Author's view)",
    "reading_info": "情報検索 (Finding information)", "listening": "聴解 (Listening)",
}
MODES = [("practice", "Practice"), ("test", "Test")]


class MockExam(models.Model):
    slug = models.SlugField(max_length=40, unique=True, help_text="e.g. n2-2023-12")
    level = models.CharField(max_length=2, choices=LEVEL_CHOICES, db_index=True)
    year = models.PositiveSmallIntegerField()
    month = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=120)
    paper_pdf = models.CharField(max_length=400, blank=True, help_text="Relative to EXAMS_DIR.")
    audio = models.CharField(max_length=400, blank=True, help_text="Relative to EXAMS_DIR.")
    script_pdf = models.CharField(max_length=400, blank=True)
    answers_pdf = models.CharField(max_length=400, blank=True)
    data_file = models.CharField(max_length=400, help_text="JSON file in MOCK_DIR this exam was loaded from.")
    warnings = models.JSONField(default=list, blank=True)
    loaded_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["level", "-year", "-month"]

    def __str__(self):
        return self.title

    @property
    def total_questions(self):
        return sum(s.question_count for s in self.sections.all())


class MockSection(models.Model):
    exam = models.ForeignKey(MockExam, on_delete=models.CASCADE, related_name="sections")
    kind = models.CharField(max_length=20, choices=SECTION_KINDS)
    order = models.PositiveSmallIntegerField()
    minutes = models.PositiveSmallIntegerField()
    question_count = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["exam", "order"]
        constraints = [models.UniqueConstraint(fields=["exam", "kind"], name="mock_section_unique_kind")]

    def __str__(self):
        return f"{self.exam} · {self.get_kind_display()}"

    @property
    def title_ja(self):
        return SECTION_TITLES_JA.get(self.kind, self.kind)

    @property
    def short_ja(self):
        return SECTION_SHORT_JA.get(self.kind, self.kind)


class MockMondai(models.Model):
    section = models.ForeignKey(MockSection, on_delete=models.CASCADE, related_name="mondai")
    number = models.PositiveSmallIntegerField()
    order = models.PositiveSmallIntegerField()
    type = models.CharField(max_length=30, blank=True, help_text="問題 type, e.g. kanji_reading, reading_short.")
    instruction = models.TextField(blank=True)
    passages = models.JSONField(default=list, blank=True, help_text='[{"id": "A", "title": "", "text": "…"}]')
    page = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Page of the paper PDF (1-based).")
    audio_start = models.FloatField(null=True, blank=True, help_text="Listening: seconds where the instructions start.")

    class Meta:
        ordering = ["section", "order"]

    def __str__(self):
        return f"問題{self.number}"

    @property
    def type_label(self):
        return MONDAI_TYPES.get(self.type, "")

    def passage(self, pid):
        return next((p for p in self.passages if str(p.get("id")) == str(pid)), None)


class MockQuestion(models.Model):
    mondai = models.ForeignKey(MockMondai, on_delete=models.CASCADE, related_name="questions")
    number = models.PositiveSmallIntegerField(help_text="Number printed on the paper.")
    order = models.PositiveSmallIntegerField()
    prompt = models.TextField(blank=True, help_text="Markup: [[underlined]], （　） gap, ★ slot.")
    choices = models.JSONField(default=list)
    answer = models.PositiveSmallIntegerField(null=True, blank=True, help_text="1-based; empty if the key was not found.")
    passage_id = models.CharField(max_length=10, blank=True)
    explanation = models.TextField(blank=True, help_text="From the answer book (often Chinese).")
    script = models.TextField(blank=True, help_text="Listening: the transcript for this question.")
    image_choices = models.BooleanField(default=False, help_text="Choices are pictures: show the paper page.")
    page = models.PositiveSmallIntegerField(null=True, blank=True)
    audio_start = models.FloatField(null=True, blank=True, help_text="Listening: seconds where 〜番 is announced.")
    audio_end = models.FloatField(null=True, blank=True)
    audio_checked = models.BooleanField(default=False, help_text="The start was confirmed by listening to a clip.")

    class Meta:
        ordering = ["mondai", "order"]

    def __str__(self):
        return f"{self.mondai} Q{self.number}"


class MockAttempt(models.Model):
    section = models.ForeignKey(MockSection, on_delete=models.CASCADE, related_name="attempts")
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    mode = models.CharField(max_length=10, choices=MODES, default="test")
    answers = models.JSONField(default=dict, blank=True, help_text='{"<question id>": choice number}')
    seconds_used = models.PositiveIntegerField(default=0)
    score = models.PositiveSmallIntegerField(default=0)
    total = models.PositiveSmallIntegerField(default=0)
    points = models.PositiveSmallIntegerField(default=0, help_text="Weighted score (see mock.scoring).")
    max_points = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.section} · {self.started_at:%Y-%m-%d %H:%M}"

    @property
    def percent(self):
        return round(100 * self.score / self.total) if self.total else 0
