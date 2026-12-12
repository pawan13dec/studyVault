from pathlib import Path

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile

from core.forms import BootstrapFormMixin

from .models import Course, Subject, Topic

ALLOWED_COVER_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_COVER_BYTES = 2 * 1024 * 1024  # 2 MB


class OwnedModelFormMixin:
    """Form banate hi instance ka owner set kar deta hai.

    Owner form field nahi hai (user se kabhi nahi lete), isliye model.clean()
    ownership checks bhi sahi chalte hain.
    """

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner


class CoverImageMixin:
    def clean_cover_image(self):
        image = self.cleaned_data.get("cover_image")
        # Sirf naye upload ko check karo (existing file ya "clear" ko nahi).
        if isinstance(image, UploadedFile):
            if Path(image.name).suffix.lower() not in ALLOWED_COVER_EXTENSIONS:
                raise ValidationError("Only JPG, PNG or WEBP images are allowed.")
            if image.size > MAX_COVER_BYTES:
                raise ValidationError("Cover image must be 2 MB or smaller.")
        return image


class SubjectForm(OwnedModelFormMixin, CoverImageMixin, BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Subject
        fields = ("name", "description", "learning_goal", "cover_image")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        duplicates = Subject.objects.filter(owner=self.owner, name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise ValidationError("You already have a subject with this name.")
        return name


class CourseForm(OwnedModelFormMixin, CoverImageMixin, BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Course
        fields = ("subject", "title", "description", "cover_image")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Dropdown mein sirf user ke apne subjects. Dusre ka ID bhejne par "invalid choice".
        self.fields["subject"].queryset = Subject.objects.filter(owner=self.owner)
        self.fields["subject"].empty_label = "Select a subject"

    def clean(self):
        cleaned_data = super().clean()
        subject = cleaned_data.get("subject")
        title = (cleaned_data.get("title") or "").strip()
        if subject and title:
            duplicates = Course.objects.filter(subject=subject, title__iexact=title)
            if self.instance.pk:
                duplicates = duplicates.exclude(pk=self.instance.pk)
            if duplicates.exists():
                self.add_error("title", "This subject already has a course with this title.")
        return cleaned_data


class TopicForm(OwnedModelFormMixin, BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Topic
        fields = ("title",)

    def __init__(self, *args, course, **kwargs):
        super().__init__(*args, **kwargs)
        # Course view se aata hai (already ownership-checked); Topic.clean() dobara verify karta hai.
        self.instance.course = course