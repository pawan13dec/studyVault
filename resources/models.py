from pathlib import Path
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import models

from core.models import OwnedModel
from learning.models import Course, Subject, Topic

from .services.sanitizer import html_to_text, sanitize_html


class Tag(OwnedModel):
    """User ka apna tag. Naam hamesha lowercase mein save hota hai (django == Django)."""

    name = models.CharField(max_length=40)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "name"], name="unique_tag_name_per_owner"),
        ]

    def save(self, *args, **kwargs):
        self.name = self.name.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Note(OwnedModel):
    class Category(models.TextChoices):
        GENERAL = "general", "General"
        CONCEPT = "concept", "Concept"
        SUMMARY = "summary", "Summary"
        CODE = "code", "Code snippet"
        FORMULA = "formula", "Formula / Cheat sheet"
        INTERVIEW = "interview", "Interview"
        REFERENCE = "reference", "Reference"

    class RevisionStatus(models.TextChoices):
        NOT_REVIEWED = "not_reviewed", "Not reviewed"
        NEEDS_REVISION = "needs_revision", "Needs revision"
        REVISED = "revised", "Revised"

    title = models.CharField(max_length=200)
    # Sanitized HTML (CKEditor ka output). save() mein hamesha saaf hota hai.
    content = models.TextField(blank=True)
    # Sirf text version: search aur list excerpt ke liye (HTML tags search mein match na hon).
    plain_text = models.TextField(blank=True, editable=False)

    category = models.CharField(max_length=20, choices=Category.choices, default=Category.GENERAL)
    revision_status = models.CharField(
        max_length=20, choices=RevisionStatus.choices, default=RevisionStatus.NOT_REVIEWED
    )

    # Subject/course/topic delete ho jaye to note bacha rahe (SET_NULL), note delete na ho.
    subject = models.ForeignKey(
        Subject, null=True, blank=True, on_delete=models.SET_NULL, related_name="notes"
    )
    course = models.ForeignKey(
        Course, null=True, blank=True, on_delete=models.SET_NULL, related_name="notes"
    )
    topic = models.ForeignKey(
        Topic, null=True, blank=True, on_delete=models.SET_NULL, related_name="notes"
    )
    tags = models.ManyToManyField(Tag, blank=True, related_name="notes")

    is_important = models.BooleanField(default=False)
    is_bookmarked = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)

    # Conflict detection: har successful edit par +1.
    version = models.PositiveIntegerField(default=1, editable=False)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["owner", "is_archived", "-updated_at"], name="note_owner_archived_idx"),
            models.Index(fields=["owner", "subject"], name="note_owner_subject_idx"),
        ]

    def clean(self):
        super().clean()
        errors = {}
        # 1) Teeno links user ke apne hone chahiye.
        for field_name in ("subject", "course", "topic"):
            related = getattr(self, field_name)
            if related is not None and related.owner_id != self.owner_id:
                errors[field_name] = "You can only link items that you own."
        # 2) Links aapas mein consistent hone chahiye.
        if not errors:
            if self.course_id and self.subject_id and self.course.subject_id != self.subject_id:
                errors["course"] = "This course does not belong to the selected subject."
            if self.topic_id and self.course_id and self.topic.course_id != self.course_id:
                errors["topic"] = "This topic does not belong to the selected course."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        # Content change ho sakta hai to hi sanitize + plain_text dobara banao.
        # (Toggle jaise chhote updates mein yeh kaam skip ho jata hai.)
        if update_fields is None or "content" in update_fields:
            self.content = sanitize_html(self.content)
            self.plain_text = html_to_text(self.content)
            if update_fields is not None:
                kwargs["update_fields"] = [*update_fields, "plain_text"]
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


def note_image_upload_to(instance, filename):
    """User-wise folder + random naam. Extension upload view mein Pillow format se set hota hai."""
    return f"note_images/user_{instance.owner_id}/{instance.uuid.hex}{Path(filename).suffix.lower()}"


class NoteImage(OwnedModel):
    """Rich-text editor se upload hui image. Sirf owner dekh sakta hai (authorized view se)."""

    uuid = models.UUIDField(default=uuid4, unique=True, editable=False)
    image = models.ImageField(upload_to=note_image_upload_to)

    def __str__(self):
        return f"NoteImage {self.uuid}"