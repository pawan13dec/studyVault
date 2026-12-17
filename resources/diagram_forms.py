from pathlib import Path

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError

from core.forms import BootstrapFormMixin

from .form_mixins import LearningLinksFormMixin, TagsFormMixin, tags_field
from .models import Diagram, Note
from .services.diagrams import MAX_DIAGRAM_IMAGE_BYTES, clean_mermaid_code
from .services.file_validation import IMAGE_EXTENSIONS, validate_uploaded_file
from .services.materials import clean_display_name, total_storage_used

LINK_FIELDS = ("subject", "course", "topic", "notes", "is_bookmarked")


class DiagramBaseForm(LearningLinksFormMixin, TagsFormMixin, BootstrapFormMixin, forms.ModelForm):
    tags_text = tags_field()

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner
        self.setup_learning_links(owner)
        self.init_tags_initial()

        # Sirf user ke apne notes chune ja sakte hain. Dusre ka note ID bhejne par "invalid choice".
        notes_field = self.fields["notes"]
        notes_field.queryset = Note.objects.filter(owner=owner).defer("content").order_by("title")
        notes_field.label = "Linked notes"
        notes_field.help_text = "Hold Ctrl (or Cmd) to select more than one."
        notes_field.widget.attrs["size"] = 6
        self.fields["kind"].label = "Diagram type"

    def clean_title(self):
        return self.cleaned_data["title"].strip()

    def clean(self):
        return self.resolve_learning_links(super().clean())


class DiagramMermaidForm(DiagramBaseForm):
    """Mermaid text diagram (flowchart, mind map, architecture ...)."""

    field_order = ["title", "kind", "mermaid_code", "description", *LINK_FIELDS[:-1], "tags_text", "is_bookmarked"]

    class Meta:
        model = Diagram
        fields = ("title", "kind", "mermaid_code", "description", *LINK_FIELDS)
        widgets = {
            "mermaid_code": forms.Textarea(
                attrs={"rows": 16, "spellcheck": "false", "class": "mermaid-input", "autocomplete": "off"}
            ),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.source = Diagram.Source.MERMAID
        self.fields["mermaid_code"].required = True
        self.fields["mermaid_code"].label = "Mermaid code"

    def clean_mermaid_code(self):
        return clean_mermaid_code(self.cleaned_data.get("mermaid_code", ""))


class DiagramImageForm(DiagramBaseForm):
    """Image upload (hand-drawn mind map, screenshot, exported diagram ...)."""

    field_order = ["file", "title", "kind", "description", *LINK_FIELDS[:-1], "tags_text", "is_bookmarked"]

    class Meta:
        model = Diagram
        fields = ("file", "title", "kind", "description", *LINK_FIELDS)
        widgets = {
            "file": forms.FileInput(attrs={"accept": ",".join(sorted(IMAGE_EXTENSIONS))}),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.source = Diagram.Source.IMAGE
        self.fields["file"].required = True
        self.fields["file"].label = "Image"
        self.fields["file"].help_text = (
            f"PNG, JPG, WEBP or GIF, max {MAX_DIAGRAM_IMAGE_BYTES // (1024 * 1024)} MB. "
            "SVG is not accepted (use a Mermaid diagram instead)."
        )
        self.fields["title"].required = False
        self.fields["title"].help_text = "Leave blank to use the file name."

    def clean_file(self):
        upload = self.cleaned_data["file"]
        validated = validate_uploaded_file(
            upload, max_bytes=MAX_DIAGRAM_IMAGE_BYTES, allowed_extensions=IMAGE_EXTENSIONS
        )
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


class DiagramEditForm(DiagramBaseForm):
    """Existing diagram edit. Mermaid ho to code bhi, image ho to sirf details (image replace nahi hoti)."""

    field_order = ["title", "kind", "mermaid_code", "description", *LINK_FIELDS[:-1], "tags_text", "is_bookmarked"]

    class Meta:
        model = Diagram
        fields = ("title", "kind", "mermaid_code", "description", *LINK_FIELDS)
        widgets = {
            "mermaid_code": forms.Textarea(
                attrs={"rows": 16, "spellcheck": "false", "class": "mermaid-input", "autocomplete": "off"}
            ),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.is_mermaid:
            self.fields["mermaid_code"].required = True
            self.fields["mermaid_code"].label = "Mermaid code"
        else:
            del self.fields["mermaid_code"]

    def clean_mermaid_code(self):
        return clean_mermaid_code(self.cleaned_data.get("mermaid_code", ""))