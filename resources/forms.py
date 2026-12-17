from django import forms
from django.core.exceptions import ValidationError

from core.forms import BootstrapFormMixin

from .form_mixins import LearningLinksFormMixin, TagsFormMixin, tags_field
from .models import Note

MAX_CONTENT_CHARS = 500_000
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
# Pillow format -> safe extension. Extension user ke filename se nahi, asli image format se aata hai.
IMAGE_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}


class NoteForm(LearningLinksFormMixin, TagsFormMixin, BootstrapFormMixin, forms.ModelForm):
    tags_text = tags_field()
    # Conflict detection: form khulte waqt ka version.
    loaded_version = forms.IntegerField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Note
        fields = (
            "title", "content", "category", "revision_status",
            "subject", "course", "topic", "is_important", "is_bookmarked",
        )
        widgets = {"content": forms.Textarea(attrs={"rows": 12})}

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner  # model.clean() ownership check ke liye
        self.setup_learning_links(owner)
        self.init_tags_initial()
        if self.instance.pk:
            self.fields["loaded_version"].initial = self.instance.version

    def clean_title(self):
        return self.cleaned_data["title"].strip()

    def clean_content(self):
        content = self.cleaned_data.get("content", "")
        if len(content) > MAX_CONTENT_CHARS:
            raise ValidationError("This note is too long. Please split it into smaller notes.")
        return content

    def clean(self):
        return self.resolve_learning_links(super().clean())


class NoteImageUploadForm(forms.Form):
    # CKEditor ka SimpleUploadAdapter file ko "upload" naam se bhejta hai.
    upload = forms.ImageField()

    def clean_upload(self):
        file = self.cleaned_data["upload"]
        if file.size > MAX_IMAGE_BYTES:
            raise ValidationError("Image must be 5 MB or smaller.")
        image_format = file.image.format  # Pillow ne file ka asli content padh ke bataya
        if image_format not in IMAGE_EXTENSIONS:
            raise ValidationError("Only JPG, PNG, WEBP or GIF images are allowed.")
        file.name = f"image{IMAGE_EXTENSIONS[image_format]}"
        return file