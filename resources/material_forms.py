from pathlib import Path

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from core.forms import BootstrapFormMixin

from .form_mixins import LearningLinksFormMixin, TagsFormMixin, tags_field
from .models import StudyMaterial
from .services.file_validation import ALLOWED_FILE_TYPES, validate_uploaded_file
from .services.materials import clean_display_name, total_storage_used
from .services.web_links import extract_youtube_id

Kind = StudyMaterial.Kind


def apply_link_rules(form, cleaned):
    """Link-type materials ke liye: YouTube auto-detect, aur kind/URL ka mel."""
    url = cleaned.get("source_url")
    if not url:
        return cleaned
    kind = cleaned.get("kind", form.instance.kind)
    video_id = extract_youtube_id(url)
    if video_id:
        kind, youtube_id = Kind.YOUTUBE, video_id
    elif kind == Kind.YOUTUBE:
        form.add_error("source_url", "This does not look like a valid YouTube video link.")
        return cleaned
    else:
        youtube_id = ""
    cleaned["kind"] = kind
    form.instance.kind = kind
    form.instance.youtube_id = youtube_id
    return cleaned


class MaterialBaseForm(LearningLinksFormMixin, TagsFormMixin, BootstrapFormMixin, forms.ModelForm):
    tags_text = tags_field()

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner
        self.setup_learning_links(owner)
        self.init_tags_initial()

    def clean_title(self):
        return self.cleaned_data["title"].strip()

    def clean(self):
        return self.resolve_learning_links(super().clean())


class MaterialFileForm(MaterialBaseForm):
    """Nayi file upload."""

    field_order = [
        "file", "title", "description", "author", "source_url",
        "subject", "course", "topic", "tags_text", "is_bookmarked",
    ]

    class Meta:
        model = StudyMaterial
        fields = (
            "file", "title", "description", "author", "source_url",
            "subject", "course", "topic", "is_bookmarked",
        )
        widgets = {
            "file": forms.FileInput(attrs={"accept": ",".join(sorted(ALLOWED_FILE_TYPES))}),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.kind = Kind.FILE
        self.fields["file"].required = True
        self.fields["file"].help_text = (
            f"Max {settings.MATERIAL_MAX_UPLOAD_BYTES // (1024 * 1024)} MB. "
            "PDF, DOCX, PPTX, XLSX, DOC, PPT, XLS, TXT or images."
        )
        self.fields["title"].required = False
        self.fields["title"].help_text = "Leave blank to use the file name."
        self.fields["source_url"].help_text = "Optional: where this file came from."

    def clean_file(self):
        upload = self.cleaned_data["file"]
        validated = validate_uploaded_file(upload, max_bytes=settings.MATERIAL_MAX_UPLOAD_BYTES)
        if total_storage_used(self.owner) + upload.size > settings.MATERIAL_USER_QUOTA_BYTES:
            quota_mb = settings.MATERIAL_USER_QUOTA_BYTES // (1024 * 1024)
            raise ValidationError(f"Your storage limit ({quota_mb} MB) would be exceeded. Delete some files first.")
        # Metadata server ki taraf se set hota hai (user se kabhi nahi liya jata).
        self.instance.original_name = clean_display_name(upload.name)
        self.instance.file_ext = validated.extension
        self.instance.file_size = upload.size
        self.instance.content_type = validated.content_type
        return upload

    def clean(self):
        cleaned = super().clean()
        upload = cleaned.get("file")
        if upload and not cleaned.get("title"):
            cleaned["title"] = (Path(upload.name).stem[:200]) or "Untitled"
        return cleaned


class MaterialLinkForm(MaterialBaseForm):
    """Article / website / YouTube link."""

    field_order = [
        "kind", "title", "source_url", "author", "description",
        "subject", "course", "topic", "tags_text", "is_bookmarked",
    ]

    class Meta:
        model = StudyMaterial
        fields = (
            "kind", "title", "source_url", "author", "description",
            "subject", "course", "topic", "is_bookmarked",
        )
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].choices = [(v, label) for v, label in Kind.choices if v != Kind.FILE]
        self.initial["kind"] = Kind.ARTICLE
        self.fields["kind"].label = "Type"
        self.fields["source_url"].required = True
        self.fields["source_url"].label = "URL"
        self.fields["source_url"].help_text = "YouTube links are detected automatically."

    def clean(self):
        return apply_link_rules(self, super().clean())


class MaterialEditForm(MaterialBaseForm):
    """Existing material edit (file badalne ke liye nayi upload + purani delete)."""

    field_order = [
        "title", "description", "author", "source_url",
        "subject", "course", "topic", "tags_text", "is_bookmarked",
    ]

    class Meta:
        model = StudyMaterial
        fields = (
            "title", "description", "author", "source_url",
            "subject", "course", "topic", "is_bookmarked",
        )
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.is_file:
            self.fields["source_url"].required = True
            self.fields["source_url"].label = "URL"

    def clean(self):
        cleaned = super().clean()
        if not self.instance.is_file:
            cleaned = apply_link_rules(self, cleaned)
        return cleaned