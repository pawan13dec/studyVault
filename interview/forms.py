from django import forms
from django.core.exceptions import ValidationError

from core.forms import BootstrapFormMixin
from resources.form_mixins import LearningLinksFormMixin, TagsFormMixin, tags_field

from .models import InterviewQuestion

MAX_QUESTION_CHARS = 1000
MAX_TEXT_CHARS = 5000


class AnswerForm(forms.Form):
    """Sirf personal answer (detail page aur practice page par use hota hai)."""

    my_answer = forms.CharField(
        label="My answer",
        required=False,
        max_length=MAX_TEXT_CHARS,
        widget=forms.Textarea(attrs={"rows": 8, "class": "form-control", "placeholder": "Write your answer here..."}),
    )


class InterviewQuestionForm(LearningLinksFormMixin, TagsFormMixin, BootstrapFormMixin, forms.ModelForm):
    tags_text = tags_field()
    my_answer = forms.CharField(
        label="My answer",
        required=False,
        max_length=MAX_TEXT_CHARS,
        widget=forms.Textarea(attrs={"rows": 6}),
        help_text="Optional. Write the answer in your own words.",
    )

    field_order = [
        "text", "category", "difficulty", "explanation", "my_answer",
        "subject", "course", "topic", "tags_text", "is_saved",
    ]

    class Meta:
        model = InterviewQuestion
        fields = ("text", "category", "difficulty", "explanation", "subject", "course", "topic", "is_saved")
        widgets = {
            "text": forms.Textarea(attrs={"rows": 3}),
            "explanation": forms.Textarea(attrs={"rows": 5}),
        }
        labels = {
            "text": "Question",
            "explanation": "Reference answer / explanation",
            "is_saved": "Save this question",
        }
        help_texts = {"explanation": "Optional. Shown during practice when you reveal the reference answer."}

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner
        self.setup_learning_links(owner)
        self.init_tags_initial()
        if self.instance.pk:
            answer = getattr(self.instance, "answer", None)  # answer na ho to None
            if answer is not None:
                self.fields["my_answer"].initial = answer.text

    def clean_text(self):
        text = self.cleaned_data["text"].strip()
        if len(text) > MAX_QUESTION_CHARS:
            raise ValidationError(f"The question must be {MAX_QUESTION_CHARS} characters or fewer.")
        duplicates = InterviewQuestion.objects.filter(owner=self.owner, text__iexact=text)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise ValidationError("This question is already in your bank.")
        return text

    def clean_explanation(self):
        explanation = self.cleaned_data.get("explanation", "").strip()
        if len(explanation) > MAX_TEXT_CHARS:
            raise ValidationError(f"The explanation must be {MAX_TEXT_CHARS} characters or fewer.")
        return explanation

    def clean(self):
        return self.resolve_learning_links(super().clean())