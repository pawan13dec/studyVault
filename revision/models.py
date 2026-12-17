from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from core.models import OwnedModel
from learning.models import Course, Subject, Topic
from resources.models import Tag
from resources.services.links import learning_link_errors

from .services.scheduler import get_config


def default_ease():
    return get_config().starting_ease


class Flashcard(OwnedModel):
    front = models.TextField()  # sawaal
    back = models.TextField()  # jawab

    subject = models.ForeignKey(Subject, null=True, blank=True, on_delete=models.SET_NULL, related_name="flashcards")
    course = models.ForeignKey(Course, null=True, blank=True, on_delete=models.SET_NULL, related_name="flashcards")
    topic = models.ForeignKey(Topic, null=True, blank=True, on_delete=models.SET_NULL, related_name="flashcards")
    tags = models.ManyToManyField(Tag, blank=True, related_name="flashcards")

    is_suspended = models.BooleanField(default=False)

    # Scheduling state: forms mein kabhi nahi aata (editable=False), sirf review service badalti hai.
    due_date = models.DateField(default=timezone.localdate, editable=False)
    interval_days = models.PositiveSmallIntegerField(default=0, editable=False)
    ease = models.DecimalField(max_digits=4, decimal_places=2, default=default_ease, editable=False)
    repetitions = models.PositiveSmallIntegerField(default=0, editable=False)
    lapses = models.PositiveSmallIntegerField(default=0, editable=False)
    review_count = models.PositiveIntegerField(default=0, editable=False)
    last_reviewed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "is_suspended", "due_date"], name="card_owner_due_idx"),
            models.Index(fields=["owner", "review_count"], name="card_owner_reviews_idx"),
        ]

    def clean(self):
        super().clean()
        errors = learning_link_errors(self)
        if errors:
            raise ValidationError(errors)

    @property
    def is_new(self) -> bool:
        return self.review_count == 0

    @property
    def state(self) -> str:
        """'new' / 'learning' / 'mastered' (suspended alag dekha jata hai)."""
        if self.review_count == 0:
            return "new"
        return "mastered" if self.interval_days >= get_config().mastery_interval_days else "learning"

    @property
    def state_color(self) -> str:
        return {"new": "secondary", "learning": "info", "mastered": "success"}[self.state]

    @property
    def due_in_days(self) -> int:
        return (self.due_date - timezone.localdate()).days

    def __str__(self):
        return self.front[:80]


class ReviewRecord(OwnedModel):
    """Har rating ke saath ek record: history, analytics aur (Phase 10) ML ke liye."""

    class Rating(models.TextChoices):
        DIFFICULT = "difficult", "Difficult"
        MEDIUM = "medium", "Medium"
        EASY = "easy", "Easy"

    card = models.ForeignKey(Flashcard, on_delete=models.CASCADE, related_name="reviews")
    rating = models.CharField(max_length=10, choices=Rating.choices)
    reviewed_at = models.DateTimeField(default=timezone.now)
    was_new = models.BooleanField(default=False)  # card pehli baar dekha gaya? (daily new limit ke liye)
    interval_before = models.PositiveSmallIntegerField()
    interval_after = models.PositiveSmallIntegerField()
    ease_after = models.DecimalField(max_digits=4, decimal_places=2)
    due_after = models.DateField()

    class Meta:
        ordering = ["-reviewed_at", "-pk"]
        indexes = [models.Index(fields=["owner", "-reviewed_at"], name="review_owner_time_idx")]

    @property
    def rating_color(self) -> str:
        return {"difficult": "danger", "medium": "warning", "easy": "success"}[self.rating]

    def __str__(self):
        return f"{self.card_id}: {self.rating}"