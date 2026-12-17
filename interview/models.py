from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from core.models import OwnedModel
from learning.models import Course, Subject, Topic
from resources.models import Tag
from resources.services.links import learning_link_errors


class InterviewQuestion(OwnedModel):
    class Category(models.TextChoices):
        PYTHON = "python", "Python"
        DJANGO = "django", "Django"
        SQL = "sql", "SQL"
        JAVA = "java", "Java"
        DSA = "dsa", "Data Structures & Algorithms"
        HTML = "html", "HTML"
        CSS = "css", "CSS"
        JAVASCRIPT = "javascript", "JavaScript"
        REACT = "react", "React"
        MACHINE_LEARNING = "machine_learning", "Machine Learning"
        HR = "hr", "HR Interview"
        OTHER = "other", "Other"

    class Difficulty(models.TextChoices):
        EASY = "easy", "Easy"
        MEDIUM = "medium", "Medium"
        HARD = "hard", "Hard"

    class Status(models.TextChoices):
        NEW = "new", "New"
        LEARNING = "learning", "Learning"
        NEEDS_REVISION = "needs_revision", "Needs revision"
        MASTERED = "mastered", "Mastered"

    class Origin(models.TextChoices):
        CUSTOM = "custom", "Added by me"
        STARTER = "starter", "Starter pack"

    text = models.TextField()
    category = models.CharField(max_length=20, choices=Category.choices, default=Category.PYTHON)
    difficulty = models.CharField(max_length=10, choices=Difficulty.choices, default=Difficulty.MEDIUM)
    # Reference answer / explanation (user ka apna likha ya starter pack ka)
    explanation = models.TextField(blank=True)

    # Optional links (baad mein ML weak-topic detection inhe use karegi)
    subject = models.ForeignKey(
        Subject, null=True, blank=True, on_delete=models.SET_NULL, related_name="interview_questions"
    )
    course = models.ForeignKey(
        Course, null=True, blank=True, on_delete=models.SET_NULL, related_name="interview_questions"
    )
    topic = models.ForeignKey(
        Topic, null=True, blank=True, on_delete=models.SET_NULL, related_name="interview_questions"
    )
    tags = models.ManyToManyField(Tag, blank=True, related_name="interview_questions")

    status = models.CharField(max_length=16, choices=Status.choices, default=Status.NEW)
    is_saved = models.BooleanField(default=False)
    origin = models.CharField(max_length=10, choices=Origin.choices, default=Origin.CUSTOM, editable=False)
    practice_count = models.PositiveIntegerField(default=0, editable=False)
    last_practiced_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "category", "status"], name="iq_owner_cat_status_idx"),
            models.Index(fields=["owner", "status", "last_practiced_at"], name="iq_owner_status_last_idx"),
        ]

    def clean(self):
        super().clean()
        errors = learning_link_errors(self)
        if errors:
            raise ValidationError(errors)

    @property
    def status_color(self) -> str:
        """Bootstrap colour naam (template mein `text-bg-<color>`)."""
        return {"new": "secondary", "learning": "info", "needs_revision": "warning", "mastered": "success"}.get(
            self.status, "secondary"
        )

    @property
    def difficulty_color(self) -> str:
        return {"easy": "success", "medium": "warning", "hard": "danger"}.get(self.difficulty, "secondary")

    def __str__(self):
        return self.text[:80]


class InterviewAnswer(OwnedModel):
    """User ka apna answer (ek question ka ek). Row tabhi banti hai jab answer likha ho."""

    question = models.OneToOneField(InterviewQuestion, on_delete=models.CASCADE, related_name="answer")
    text = models.TextField()

    def clean(self):
        super().clean()
        if self.question_id and self.owner_id and self.question.owner_id != self.owner_id:
            raise ValidationError({"question": "You can only answer your own questions."})

    def __str__(self):
        return f"Answer to: {self.question_id}"


class PracticeRecord(OwnedModel):
    """Practice mode mein har baar self-rate karne par ek record."""

    question = models.ForeignKey(InterviewQuestion, on_delete=models.CASCADE, related_name="practice_records")
    result = models.CharField(
        max_length=16,
        choices=[choice for choice in InterviewQuestion.Status.choices if choice[0] != InterviewQuestion.Status.NEW],
    )
    practiced_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-practiced_at", "-pk"]
        indexes = [models.Index(fields=["owner", "-practiced_at"], name="practice_owner_time_idx")]

    def clean(self):
        super().clean()
        if self.question_id and self.owner_id and self.question.owner_id != self.owner_id:
            raise ValidationError({"question": "You can only practice your own questions."})

    @property
    def result_color(self) -> str:
        return {"learning": "info", "needs_revision": "warning", "mastered": "success"}.get(self.result, "secondary")

    def __str__(self):
        return f"{self.question_id} -> {self.result}"