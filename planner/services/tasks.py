from django.db import transaction
from django.db.models import F
from django.utils import timezone

from ..models import StudyTask

Status = StudyTask.Status


def open_tasks(user):
    return StudyTask.objects.filter(owner=user).exclude(status=Status.DONE)


def ordered(queryset):
    """Due date pehle (bina due date wale aakhir mein), phir high priority pehle."""
    return queryset.order_by(F("due_date").asc(nulls_last=True), "-priority", "pk")


@transaction.atomic
def set_task_status(task, status):
    """Status badlo. Agar task kisi roadmap step se bana hai to step bhi saath chalta hai."""
    if status not in Status.values:
        raise ValueError(f"Invalid task status: {status!r}")
    task.status = status
    task.save(update_fields=["status", "updated_at"])  # save() completed_at khud sambhalta hai
    step = task.roadmap_step if task.roadmap_step_id else None
    if step is not None:
        done = status == Status.DONE
        if step.is_completed != done:
            step.is_completed = done
            step.completed_at = timezone.now() if done else None
            step.save(update_fields=["is_completed", "completed_at", "updated_at"])
    return task


def active_reminders(user, now=None):
    now = now or timezone.now()
    return (
        StudyTask.objects.filter(owner=user, remind_at__lte=now, reminder_dismissed=False)
        .exclude(status=Status.DONE)
        .order_by("remind_at")
    )


def dismiss_reminder(task):
    task.reminder_dismissed = True
    task.save(update_fields=["reminder_dismissed"])