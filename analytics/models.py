from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from core.models import OwnedModel
from learning.models import Course, Subject, Topic
from resources.services.links import learning_link_errors

from .formatting import format_minutes

MAX_SESSION_MINUTES = 720  # ek session max 12 ghante


class StudySession(OwnedModel):
    """Padhai ka waqt. Timer se (minutes=None jab tak chal raha hai) ya manual entry se."""

    class Source(models.TextChoices):
        TIMER = "timer", "Timer"
        MANUAL = "manual", "Manual entry"

    source = models.CharField(max_length=10, choices=Source.choices, default=Source.MANUAL, editable=False)
    studied_on = models.DateField(default=timezone.localdate)
    # null = timer abhi chal raha hai
    minutes = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(MAX_SESSION_MINUTES)]
    )
    started_at = models.DateTimeField(null=True, blank=True, editable=False)  # sirf timer ke liye
    note = models.CharField(max_length=200, blank=True)

    subject = models.ForeignKey(Subject, null=True, blank=True, on_delete=models.SET_NULL, related_name="study_sessions")
    course = models.ForeignKey(Course, null=True, blank=True, on_delete=models.SET_NULL, related_name="study_sessions")
    topic = models.ForeignKey(Topic, null=True, blank=True, on_delete=models.SET_NULL, related_name="study_sessions")

    class Meta:
        ordering = ["-studied_on", "-pk"]
        indexes = [models.Index(fields=["owner", "studied_on"], name="session_owner_day_idx")]
        constraints = [
            # Ek user ka ek hi timer ek waqt mein chal sakta hai.
            models.UniqueConstraint(
                fields=["owner"], condition=Q(minutes__isnull=True), name="one_running_timer_per_user"
            ),
        ]

    def clean(self):
        super().clean()
        errors = learning_link_errors(self)
        if self.minutes is None and self.source == self.Source.MANUAL:
            errors["minutes"] = "Enter how many minutes you studied."
        if errors:
            raise ValidationError(errors)

    @property
    def is_running(self) -> bool:
        return self.minutes is None

    def elapsed_seconds(self, now=None) -> int:
        if self.started_at is None:
            return 0
        return max(0, int(((now or timezone.now()) - self.started_at).total_seconds()))

    @property
    def duration_label(self) -> str:
        return "running" if self.minutes is None else format_minutes(self.minutes)

    def __str__(self):
        return f"{self.studied_on} · {self.duration_label}"