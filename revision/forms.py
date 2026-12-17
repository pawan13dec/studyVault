from django import forms
from django.core.exceptions import ValidationError

from core.forms import BootstrapFormMixin
from learning.models import Subject
from resources.form_mixins import LearningLinksFormMixin, TagsFormMixin, tags_field

from .models import Flashcard

MAX_CARD_CHARS = 2000
MAX_BULK_CARDS = 100


class FlashcardForm(LearningLinksFormMixin, TagsFormMixin, BootstrapFormMixin, forms.ModelForm):
    tags_text = tags_field()
    field_order = ["front", "back", "subject", "course", "topic", "tags_text"]

    class Meta:
        model = Flashcard
        fields = ("front", "back", "subject", "course", "topic")
        widgets = {
            "front": forms.Textarea(attrs={"rows": 3}),
            "back": forms.Textarea(attrs={"rows": 4}),
        }
        labels = {"front": "Question (front)", "back": "Answer (back)"}

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner
        self.setup_learning_links(owner)
        self.init_tags_initial()

    def clean_front(self):
        front = self.cleaned_data["front"].strip()
        if len(front) > MAX_CARD_CHARS:
            raise ValidationError(f"The question must be {MAX_CARD_CHARS} characters or fewer.")
        duplicates = Flashcard.objects.filter(owner=self.owner, front__iexact=front)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise ValidationError("You already have a card with this question.")
        return front

    def clean_back(self):
        back = self.cleaned_data["back"].strip()
        if len(back) > MAX_CARD_CHARS:
            raise ValidationError(f"The answer must be {MAX_CARD_CHARS} characters or fewer.")
        return back

    def clean(self):
        return self.resolve_learning_links(super().clean())


class BulkCardsForm(TagsFormMixin, BootstrapFormMixin, forms.Form):
    lines = forms.CharField(
        label="Cards",
        widget=forms.Textarea(attrs={"rows": 10, "placeholder": "What is an ORM? :: Object Relational Mapper"}),
        help_text=f"One card per line: question :: answer (up to {MAX_BULK_CARDS} lines). "
        "Questions you already have are skipped.",
    )
    subject = forms.ModelChoiceField(queryset=Subject.objects.none(), required=False, empty_label="— None —")
    tags_text = tags_field()

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.fields["subject"].queryset = Subject.objects.filter(owner=owner)

    def clean_lines(self):
        pairs, bad = [], []
        for number, line in enumerate(self.cleaned_data["lines"].splitlines(), start=1):
            if not line.strip():
                continue
            front, separator, back = line.partition("::")  # pehle "::" par split: answer mein "::" ho sakta hai
            front, back = front.strip(), back.strip()
            if not separator or not front or not back or len(front) > MAX_CARD_CHARS or len(back) > MAX_CARD_CHARS:
                bad.append(number)
                continue
            pairs.append((front, back))
        if bad:
            shown = ", ".join(str(number) for number in bad[:10])
            raise ValidationError(
                f"These lines need the format 'question :: answer' (max {MAX_CARD_CHARS} characters each): {shown}"
            )
        if not pairs:
            raise ValidationError("Enter at least one card.")
        if len(pairs) > MAX_BULK_CARDS:
            raise ValidationError(f"You can add at most {MAX_BULK_CARDS} cards at once.")
        return pairs