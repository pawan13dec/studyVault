from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from core.models import OwnedModel
from learning.models import Course, Subject, Topic
from resources.services.links import learning_link_errors

from .services.periods import period_bounds

MAX_STEPS_PER_ROADMAP = 100


# --------------------------------------------------------------------------- Roadmaps
class Roadmap(OwnedModel):
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    subject = models.ForeignKey(Subject, null=True, blank=True, on_delete=models.SET_NULL, related_name="roadmaps")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["owner", "-created_at"], name="roadmap_owner_created_idx")]

    def clean(self):
        super().clean()
        if self.subject_id and self.owner_id and self.subject.owner_id != self.owner_id:
            raise ValidationError({"subject": "You can only link subjects that you own."})

    def __str__(self):
        return self.title


class RoadmapStep(OwnedModel):
    roadmap = models.ForeignKey(Roadmap, on_delete=models.CASCADE, related_name="steps")
    title = models.CharField(max_length=200)
    notes = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)
    target_date = models.DateField(null=True, blank=True)
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["order", "id"]
        indexes = [models.Index(fields=["roadmap", "order"], name="step_roadmap_order_idx")]

    def clean(self):
        super().clean()
        if self.roadmap_id and self.owner_id and self.roadmap.owner_id != self.owner_id:
            raise ValidationError({"roadmap": "You can only add steps to roadmaps that you own."})

    def __str__(self):
        return self.title


# --------------------------------------------------------------------------- Goals
class StudyGoal(OwnedModel):
    class Period(models.TextChoices):
        DAILY = "daily", "Daily goal"
        WEEKLY = "weekly", "Weekly goal"
        MONTHLY = "monthly", "Monthly goal"

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    period = models.CharField(max_length=10, choices=Period.choices, default=Period.WEEKLY)
    # Hamesha period ke pehle din par normalize hota hai (daily: wahi din, weekly: Monday, monthly: 1 tarikh).
    period_start = models.DateField(default=timezone.localdate)
    # Optional "time budget" (minutes). Progress completed tasks ke estimated minutes se ginte hain.
    target_minutes = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(100000)]
    )
    subject = models.ForeignKey(Subject, null=True, blank=True, on_delete=models.SET_NULL, related_name="study_goals")

    class Meta:
        ordering = ["-period_start", "title"]
        indexes = [models.Index(fields=["owner", "period_start"], name="goal_owner_start_idx")]

    def clean(self):
        super().clean()
        if self.subject_id and self.owner_id and self.subject.owner_id != self.owner_id:
            raise ValidationError({"subject": "You can only link subjects that you own."})

    def save(self, *args, **kwargs):
        if kwargs.get("update_fields") is None:
            self.period_start = period_bounds(self.period, self.period_start)[0]
        super().save(*args, **kwargs)

    @property
    def period_end(self):
        return period_bounds(self.period, self.period_start)[1]

    @property
    def period_label(self) -> str:
        start = self.period_start
        if self.period == self.Period.DAILY:
            return start.strftime("%d %b %Y")
        if self.period == self.Period.WEEKLY:
            return f"Week of {start.strftime('%d %b %Y')}"
        return start.strftime("%B %Y")

    @property
    def state(self) -> str:
        """'current' / 'upcoming' / 'past' (aaj ki date ke hisaab se)."""
        today = timezone.localdate()
        if self.period_start > today:
            return "upcoming"
        return "current" if self.period_end >= today else "past"

    def __str__(self):
        return self.title


# --------------------------------------------------------------------------- Tasks
class StudyTask(OwnedModel):
    class Status(models.TextChoices):
        TODO = "todo", "To do"
        IN_PROGRESS = "in_progress", "In progress"
        DONE = "done", "Done"

    class Priority(models.IntegerChoices):
        LOW = 1, "Low"
        MEDIUM = 2, "Medium"
        HIGH = 3, "High"

    title = models.CharField(max_length=200)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.TODO)
    priority = models.PositiveSmallIntegerField(choices=Priority.choices, default=Priority.MEDIUM)
    due_date = models.DateField(null=True, blank=True)
    estimated_minutes = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(1440)]
    )
    completed_at = models.DateTimeField(null=True, blank=True, editable=False)

    # In-app reminder: remind_at guzarne par banner dikhta hai jab tak dismiss na ho ya task done na ho.
    remind_at = models.DateTimeField(null=True, blank=True)
    reminder_dismissed = models.BooleanField(default=False, editable=False)

    goal = models.ForeignKey(StudyGoal, null=True, blank=True, on_delete=models.SET_NULL, related_name="tasks")
    subject = models.ForeignKey(Subject, null=True, blank=True, on_delete=models.SET_NULL, related_name="study_tasks")
    course = models.ForeignKey(Course, null=True, blank=True, on_delete=models.SET_NULL, related_name="study_tasks")
    topic = models.ForeignKey(Topic, null=True, blank=True, on_delete=models.SET_NULL, related_name="study_tasks")
    # Ek roadmap step ka ek hi task. Step/task delete hone par dusra bacha rehta hai.
    roadmap_step = models.OneToOneField(
        RoadmapStep, null=True, blank=True, on_delete=models.SET_NULL, related_name="task", editable=False
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "status", "due_date"], name="task_owner_status_due_idx"),
            models.Index(fields=["owner", "remind_at"], name="task_owner_remind_idx"),
        ]

    def clean(self):
        super().clean()
        errors = learning_link_errors(self)
        if self.goal_id and self.owner_id and self.goal.owner_id != self.owner_id:
            errors["goal"] = "You can only link goals that you own."
        if self.roadmap_step_id and self.owner_id and self.roadmap_step.owner_id != self.owner_id:
            errors["roadmap_step"] = "You can only link roadmap steps that you own."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        # completed_at hamesha status ke saath mel khata rahe (model level invariant).
        if update_fields is None or "status" in update_fields:
            if self.status == self.Status.DONE:
                if self.completed_at is None:
                    self.completed_at = timezone.now()
            else:
                self.completed_at = None
            if update_fields is not None:
                kwargs["update_fields"] = {*update_fields, "completed_at"}
        super().save(*args, **kwargs)

    @property
    def is_overdue(self) -> bool:
        return self.status != self.Status.DONE and self.due_date is not None and self.due_date < timezone.localdate()

    @property
    def is_due_today(self) -> bool:
        return self.status != self.Status.DONE and self.due_date == timezone.localdate()

    @property
    def reminder_active(self) -> bool:
        return (
            self.remind_at is not None
            and not self.reminder_dismissed
            and self.status != self.Status.DONE
            and self.remind_at <= timezone.now()
        )

    @property
    def priority_color(self) -> str:
        return {1: "secondary", 2: "info", 3: "danger"}.get(self.priority, "secondary")

    def __str__(self):
        return self.title