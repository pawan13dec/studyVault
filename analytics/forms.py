from django import forms
from django.db.models import Sum
from django.utils import timezone

from core.forms import BootstrapFormMixin
from learning.models import Subject
from resources.form_mixins import LearningLinksFormMixin

from .models import StudySession

MAX_MINUTES_PER_DAY = 24 * 60


def date_widget():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class SessionForm(LearningLinksFormMixin, BootstrapFormMixin, forms.ModelForm):
    """Manual entry / edit."""

    field_order = ["studied_on", "minutes", "subject", "course", "topic", "note"]

    class Meta:
        model = StudySession
        fields = ("studied_on", "minutes", "subject", "course", "topic", "note")
        widgets = {"studied_on": date_widget()}
        labels = {"studied_on": "Date", "minutes": "Minutes studied"}
        help_texts = {"minutes": "Between 1 and 720 (12 hours) per entry."}

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner
        self.setup_learning_links(owner)
        self.fields["minutes"].required = True

    def clean_studied_on(self):
        day = self.cleaned_data["studied_on"]
        if day > timezone.localdate():
            raise forms.ValidationError("You can't log study time for a future date.")
        return day

    def clean(self):
        cleaned = self.resolve_learning_links(super().clean())
        day, minutes = cleaned.get("studied_on"), cleaned.get("minutes")
        if day and minutes:
            others = StudySession.objects.filter(owner=self.owner, studied_on=day, minutes__isnull=False)
            if self.instance.pk:
                others = others.exclude(pk=self.instance.pk)
            logged = others.aggregate(total=Sum("minutes"))["total"] or 0
            if logged + minutes > MAX_MINUTES_PER_DAY:
                self.add_error("minutes", f"That would be more than 24 hours logged on {day:%d %b %Y}.")
        return cleaned


class TimerStartForm(BootstrapFormMixin, forms.Form):
    subject = forms.ModelChoiceField(queryset=Subject.objects.none(), required=False, empty_label="— No subject —")
    note = forms.CharField(
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "What are you studying? (optional)"}),
    )

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["subject"].queryset = Subject.objects.filter(owner=owner)