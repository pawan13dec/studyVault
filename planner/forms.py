from django import forms
from django.core.exceptions import ValidationError

from core.forms import BootstrapFormMixin
from learning.models import Subject
from resources.form_mixins import LearningLinksFormMixin

from .models import MAX_STEPS_PER_ROADMAP, Roadmap, RoadmapStep, StudyGoal, StudyTask
from .services.roadmaps import parse_step_lines

MAX_NOTES_CHARS = 2000


def date_widget():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def datetime_widget():
    return forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")


def validate_step_titles(titles: list[str], existing: int = 0) -> list[str]:
    if existing + len(titles) > MAX_STEPS_PER_ROADMAP:
        raise ValidationError(f"A roadmap can have at most {MAX_STEPS_PER_ROADMAP} steps.")
    if any(len(title) > 200 for title in titles):
        raise ValidationError("Each step must be 200 characters or fewer.")
    return titles


# --------------------------------------------------------------------------- Tasks
class TaskForm(LearningLinksFormMixin, BootstrapFormMixin, forms.ModelForm):
    field_order = [
        "title", "notes", "priority", "status", "due_date", "estimated_minutes",
        "remind_at", "goal", "subject", "course", "topic",
    ]

    class Meta:
        model = StudyTask
        fields = (
            "title", "notes", "priority", "status", "due_date", "estimated_minutes",
            "remind_at", "goal", "subject", "course", "topic",
        )
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
            "due_date": date_widget(),
            "remind_at": datetime_widget(),
        }
        labels = {
            "estimated_minutes": "Estimated time (minutes)",
            "remind_at": "Remind me at",
            "goal": "Part of goal",
        }
        help_texts = {
            "remind_at": "In-app reminder: shows on your dashboard and planner after this time.",
        }

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner
        self.setup_learning_links(owner)
        self.fields["goal"].queryset = StudyGoal.objects.filter(owner=owner)
        self.fields["goal"].empty_label = "— None —"
        self.fields["goal"].label_from_instance = lambda goal: f"{goal.title} ({goal.period_label})"

    def clean_title(self):
        return self.cleaned_data["title"].strip()

    def clean_notes(self):
        notes = self.cleaned_data.get("notes", "").strip()
        if len(notes) > MAX_NOTES_CHARS:
            raise ValidationError(f"Notes must be {MAX_NOTES_CHARS} characters or fewer.")
        return notes

    def clean(self):
        cleaned = self.resolve_learning_links(super().clean())
        if "remind_at" in self.changed_data:
            self.instance.reminder_dismissed = False  # naya time = reminder dobara active
        return cleaned


class QuickTaskForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = StudyTask
        fields = ("title", "priority", "due_date")
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Add a task, e.g. Revise Django models"}),
            "due_date": date_widget(),
        }

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.owner = owner

    def clean_title(self):
        return self.cleaned_data["title"].strip()


# --------------------------------------------------------------------------- Goals
class GoalForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = StudyGoal
        fields = ("title", "description", "period", "period_start", "target_minutes", "subject")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "period_start": date_widget(),
        }
        labels = {
            "period": "Goal type",
            "period_start": "A date in the period",
            "target_minutes": "Time budget (minutes)",
        }
        help_texts = {
            "period_start": "Pick any day inside the day/week/month. Weeks run Monday to Sunday.",
            "target_minutes": "Optional. Progress counts the estimated time of your completed tasks.",
        }

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner
        self.fields["subject"].queryset = Subject.objects.filter(owner=owner)
        self.fields["subject"].empty_label = "— None —"

    def clean_title(self):
        return self.cleaned_data["title"].strip()


# --------------------------------------------------------------------------- Roadmaps
class RoadmapForm(BootstrapFormMixin, forms.ModelForm):
    steps_text = forms.CharField(
        label="Steps",
        required=False,
        widget=forms.Textarea(attrs={"rows": 8}),
        help_text="Optional. One step per line, in order. Numbers or dashes at the start of a line are removed.",
    )

    class Meta:
        model = Roadmap
        fields = ("title", "description", "subject")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner
        self.fields["subject"].queryset = Subject.objects.filter(owner=owner)
        self.fields["subject"].empty_label = "— None —"
        if self.instance.pk:
            del self.fields["steps_text"]  # edit par steps roadmap page se manage hote hain

    def clean_title(self):
        return self.cleaned_data["title"].strip()

    def clean_steps_text(self):
        return validate_step_titles(parse_step_lines(self.cleaned_data.get("steps_text", "")))


class RoadmapStepForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = RoadmapStep
        fields = ("title", "target_date", "notes")
        widgets = {
            "target_date": date_widget(),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {"target_date": "Target date"}

    def __init__(self, *args, owner=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner

    def clean_title(self):
        return self.cleaned_data["title"].strip()


class StepLinesForm(forms.Form):
    """Roadmap page ka 'Add steps' box: ek line = ek step."""

    steps_text = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 4, "class": "form-control", "placeholder": "One step per line"})
    )

    def __init__(self, *args, roadmap=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.roadmap = roadmap

    def clean_steps_text(self):
        titles = parse_step_lines(self.cleaned_data["steps_text"])
        if not titles:
            raise ValidationError("Enter at least one step.")
        existing = self.roadmap.steps.count() if self.roadmap else 0
        return validate_step_titles(titles, existing)