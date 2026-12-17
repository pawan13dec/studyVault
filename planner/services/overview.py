from datetime import timedelta

from django.utils import timezone

from ..models import StudyTask
from .tasks import open_tasks, ordered


def get_plan(user, *, overdue_limit=5, today_limit=10, upcoming_limit=10, today=None) -> dict:
    """Planner home aur dashboard ke liye: overdue / aaj / agle 7 din ke tasks (sirf user ke apne)."""
    today = today or timezone.localdate()
    open_qs = open_tasks(user).select_related("goal", "subject")
    overdue_qs = open_qs.filter(due_date__lt=today)
    today_qs = open_qs.filter(due_date=today)
    upcoming_qs = open_qs.filter(due_date__gt=today, due_date__lte=today + timedelta(days=7))
    week_start = today - timedelta(days=today.weekday())
    return {
        "today": today,
        "overdue": list(ordered(overdue_qs)[:overdue_limit]),
        "overdue_count": overdue_qs.count(),
        "due_today": list(ordered(today_qs)[:today_limit]),
        "due_today_count": today_qs.count(),
        "upcoming": list(ordered(upcoming_qs)[:upcoming_limit]),
        "upcoming_count": upcoming_qs.count(),
        "unscheduled_count": open_qs.filter(due_date__isnull=True).count(),
        "completed_this_week": StudyTask.objects.filter(
            owner=user, status=StudyTask.Status.DONE, completed_at__date__gte=week_start
        ).count(),
    }