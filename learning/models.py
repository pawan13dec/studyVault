import uuid
from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import models

from core.models import OwnedModel


def cover_upload_to(instance, filename):
    extension = Path(filename).suffix.lower()
    return f"covers/user_{instance.owner_id}/{uuid.uuid4().hex}{extension}"


class Subject(OwnedModel):
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    learning_goal = models.CharField(max_length=255, blank=True)
    cover_image = models.ImageField(upload_to=cover_upload_to, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "name"], name="unique_subject_name_per_owner"),
        ]

    def __str__(self):
        return self.name


class Course(OwnedModel):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="courses")
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    cover_image = models.ImageField(upload_to=cover_upload_to, blank=True)

    class Meta:
        ordering = ["title"]
        constraints = [
            models.UniqueConstraint(fields=["subject", "title"], name="unique_course_title_per_subject"),
        ]

    def clean(self):
        super().clean()
        # Dusre user ke subject mein course attach karna block karo.
        if self.subject_id and self.owner_id and self.subject.owner_id != self.owner_id:
            raise ValidationError({"subject": "You can only use subjects that you own."})

    def __str__(self):
        return self.title


class Topic(OwnedModel):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="topics")
    title = models.CharField(max_length=200)
    order = models.PositiveIntegerField(default=0)
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["course", "order", "id"]
        indexes = [models.Index(fields=["course", "order"], name="topic_course_order_idx")]

    def clean(self):
        super().clean()
        if self.course_id and self.owner_id and self.course.owner_id != self.owner_id:
            raise ValidationError({"course": "You can only use courses that you own."})

    def __str__(self):
        return self.title