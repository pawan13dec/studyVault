from django import forms
from django.core.exceptions import ValidationError

from core.forms import BootstrapFormMixin
from learning.models import Course, Subject, Topic

from .models import Note
from .services.notes import MAX_TAG_LENGTH, MAX_TAGS_PER_NOTE, parse_tag_names

MAX_CONTENT_CHARS = 500_000
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
# Pillow format -> safe extension. Extension user ke filename se nahi, asli image format se aata hai.
IMAGE_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}


class NoteForm(BootstrapFormMixin, forms.ModelForm):
    tags_text = forms.CharField(
        label="Tags",
        required=False,
        max_length=500,
        help_text="Comma separated, e.g. django, orm, interview",
    )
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

        # Dropdowns mein sirf user ke apne objects.
        self.fields["subject"].queryset = Subject.objects.filter(owner=owner)
        self.fields["course"].queryset = Course.objects.filter(owner=owner).select_related("subject")
        self.fields["topic"].queryset = Topic.objects.filter(owner=owner).select_related("course")
        self.fields["course"].label_from_instance = lambda course: f"{course.subject.name} › {course.title}"
        self.fields["topic"].label_from_instance = lambda topic: f"{topic.course.title} › {topic.title}"
        for name in ("subject", "course", "topic"):
            self.fields[name].empty_label = "— None —"

        if self.instance.pk:
            self.fields["tags_text"].initial = ", ".join(tag.name for tag in self.instance.tags.all())
            self.fields["loaded_version"].initial = self.instance.version

    def clean_title(self):
        return self.cleaned_data["title"].strip()

    def clean_content(self):
        content = self.cleaned_data.get("content", "")
        if len(content) > MAX_CONTENT_CHARS:
            raise ValidationError("This note is too long. Please split it into smaller notes.")
        return content

    def clean_tags_text(self):
        names = parse_tag_names(self.cleaned_data.get("tags_text", ""))
        if len(names) > MAX_TAGS_PER_NOTE:
            raise ValidationError(f"Use at most {MAX_TAGS_PER_NOTE} tags per note.")
        if any(len(name) > MAX_TAG_LENGTH for name in names):
            raise ValidationError(f"Each tag must be {MAX_TAG_LENGTH} characters or fewer.")
        return names  # list return hoti hai (string nahi)

    def clean(self):
        """Topic -> course -> subject chain consistent rakho.

        User sabse specific cheez chune (topic), upar ke levels khud bhar jate hain.
        Conflicting selection par error.
        """
        cleaned = super().clean()
        subject = cleaned.get("subject")
        course = cleaned.get("course")
        topic = cleaned.get("topic")

        if topic is not None:
            if course is not None and course.pk != topic.course_id:
                self.add_error("topic", "This topic does not belong to the selected course.")
                return cleaned
            course = topic.course
        if course is not None:
            if subject is not None and subject.pk != course.subject_id:
                self.add_error("course", "This course does not belong to the selected subject.")
                return cleaned
            subject = course.subject
        cleaned["subject"] = subject
        cleaned["course"] = course
        return cleaned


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