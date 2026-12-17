from pathlib import Path
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.files.storage import storages
from django.core.validators import URLValidator
from django.db import models

from core.models import OwnedModel
from learning.models import Course, Subject, Topic

from .services.file_validation import IMAGE_EXTENSIONS
from .services.links import learning_link_errors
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
        errors = learning_link_errors(self)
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


# --------------------------------------------------------------------------- Study materials
def material_storage():
    """Private storage ("materials" alias, settings.STORAGES mein). Callable isliye hai ki
    migration mein koi path hardcode na ho; backend badalne par migration nahi chahiye."""
    return storages["materials"]


def material_upload_to(instance, filename):
    """Random naam + user folder. User ka original file name disk par kabhi nahi jata."""
    return f"materials/user_{instance.owner_id}/{uuid4().hex}{instance.file_ext}"


class StudyMaterial(OwnedModel):
    class Kind(models.TextChoices):
        FILE = "file", "File"
        ARTICLE = "article", "Article"
        WEBSITE = "website", "Website"
        YOUTUBE = "youtube", "YouTube video"

    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.FILE)
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    author = models.CharField("Author / publisher", max_length=160, blank=True)
    source_url = models.URLField(
        "Source URL",
        max_length=500,
        blank=True,
        # URLField ka default ftp bhi allow karta hai; hum sirf http/https chahte hain.
        validators=[URLValidator(schemes=["http", "https"])],
    )
    youtube_id = models.CharField(max_length=11, blank=True, editable=False)

    file = models.FileField(upload_to=material_upload_to, storage=material_storage, max_length=255, blank=True)
    original_name = models.CharField(max_length=255, blank=True, editable=False)
    file_ext = models.CharField(max_length=10, blank=True, editable=False)
    file_size = models.PositiveBigIntegerField(default=0, editable=False)
    content_type = models.CharField(max_length=100, blank=True, editable=False)

    subject = models.ForeignKey(
        Subject, null=True, blank=True, on_delete=models.SET_NULL, related_name="materials"
    )
    course = models.ForeignKey(
        Course, null=True, blank=True, on_delete=models.SET_NULL, related_name="materials"
    )
    topic = models.ForeignKey(
        Topic, null=True, blank=True, on_delete=models.SET_NULL, related_name="materials"
    )
    tags = models.ManyToManyField(Tag, blank=True, related_name="materials")

    is_bookmarked = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "is_archived", "-created_at"], name="material_owner_arch_idx"),
            models.Index(fields=["owner", "kind"], name="material_owner_kind_idx"),
        ]

    def clean(self):
        super().clean()
        errors = learning_link_errors(self)
        if self.kind == self.Kind.FILE:
            if not self.file:
                errors["file"] = "A file is required."
        elif not self.source_url:
            errors["source_url"] = "A URL is required."
        if errors:
            raise ValidationError(errors)

    @property
    def is_file(self) -> bool:
        return self.kind == self.Kind.FILE

    @property
    def preview_kind(self):
        """'pdf' / 'image' / 'text' ya None (None = sirf download)."""
        if not self.is_file or not self.file:
            return None
        if self.file_ext == ".pdf":
            return "pdf"
        if self.file_ext in IMAGE_EXTENSIONS:
            return "image"
        if self.file_ext == ".txt":
            return "text"
        return None

    @property
    def icon_class(self) -> str:
        if self.kind == self.Kind.ARTICLE:
            return "bi-newspaper"
        if self.kind == self.Kind.WEBSITE:
            return "bi-globe"
        if self.kind == self.Kind.YOUTUBE:
            return "bi-youtube"
        if self.file_ext == ".pdf":
            return "bi-file-earmark-pdf"
        if self.file_ext in {".doc", ".docx"}:
            return "bi-file-earmark-word"
        if self.file_ext in {".ppt", ".pptx"}:
            return "bi-file-earmark-slides"
        if self.file_ext in {".xls", ".xlsx"}:
            return "bi-file-earmark-excel"
        if self.file_ext in IMAGE_EXTENSIONS:
            return "bi-file-earmark-image"
        return "bi-file-earmark-text"

    @property
    def youtube_embed_url(self) -> str:
        return f"https://www.youtube-nocookie.com/embed/{self.youtube_id}" if self.youtube_id else ""

    def __str__(self):
        return self.title

    

# --------------------------------------------------------------------------- Diagrams
def diagram_upload_to(instance, filename):
    """Random naam + user folder. Extension upload form se aata hai (validated), filename se nahi."""
    return f"diagrams/user_{instance.owner_id}/{uuid4().hex}{instance.file_ext}"


class Diagram(OwnedModel):
    class Kind(models.TextChoices):
        FLOWCHART = "flowchart", "Flowchart"
        MIND_MAP = "mind_map", "Mind map"
        ARCHITECTURE = "architecture", "Architecture diagram"
        OTHER = "other", "Other diagram"

    class Source(models.TextChoices):
        MERMAID = "mermaid", "Mermaid (text)"
        IMAGE = "image", "Uploaded image"

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.OTHER)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.MERMAID)

    # Mermaid diagrams: sirf text. Browser mein render hota hai, server execute nahi karta.
    mermaid_code = models.TextField(blank=True)

    # Image diagrams: private storage (Phase 4 wali "materials" storage).
    file = models.FileField(upload_to=diagram_upload_to, storage=material_storage, max_length=255, blank=True)
    original_name = models.CharField(max_length=255, blank=True, editable=False)
    file_ext = models.CharField(max_length=10, blank=True, editable=False)
    file_size = models.PositiveBigIntegerField(default=0, editable=False)
    content_type = models.CharField(max_length=100, blank=True, editable=False)

    subject = models.ForeignKey(
        Subject, null=True, blank=True, on_delete=models.SET_NULL, related_name="diagrams"
    )
    course = models.ForeignKey(
        Course, null=True, blank=True, on_delete=models.SET_NULL, related_name="diagrams"
    )
    topic = models.ForeignKey(
        Topic, null=True, blank=True, on_delete=models.SET_NULL, related_name="diagrams"
    )
    tags = models.ManyToManyField(Tag, blank=True, related_name="diagrams")
    # Note delete ho to sirf link hatta hai, diagram nahi.
    notes = models.ManyToManyField(Note, blank=True, related_name="diagrams")

    is_bookmarked = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "is_archived", "-created_at"], name="diagram_owner_arch_idx"),
            models.Index(fields=["owner", "source"], name="diagram_owner_source_idx"),
        ]

    def clean(self):
        super().clean()
        errors = learning_link_errors(self)
        if self.source == self.Source.IMAGE:
            if not self.file:
                errors["file"] = "An image file is required."
        elif not (self.mermaid_code or "").strip():
            errors["mermaid_code"] = "Diagram code is required."
        if errors:
            raise ValidationError(errors)

    @property
    def is_mermaid(self) -> bool:
        return self.source == self.Source.MERMAID

    @property
    def is_image(self) -> bool:
        return self.source == self.Source.IMAGE

    @property
    def icon_class(self) -> str:
        return {
            self.Kind.FLOWCHART: "bi-diagram-3",
            self.Kind.MIND_MAP: "bi-share",
            self.Kind.ARCHITECTURE: "bi-hdd-network",
        }.get(self.kind, "bi-image")

    def __str__(self):
        return self.title