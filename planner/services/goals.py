from datetime import timedelta

from django.db.models import Count, Q, Sum

from learning.services.progress import percent


def current_goal_q(today):
    """Woh goals jinka period aaj ko cover karta hai (period_start normalized hai, isliye seedha match)."""
    week_start = today - timedelta(days=today.weekday())
    return (
        Q(period="daily", period_start=today)
        | Q(period="weekly", period_start=week_start)
        | Q(period="monthly", period_start=today.replace(day=1))
    )


def scope_filter(scope, today):
    current = current_goal_q(today)
    if scope == "current":
        return current
    if scope == "upcoming":
        return Q(period_start__gt=today)
    if scope == "past":
        return Q(period_start__lte=today) & ~current
    return Q()  # "all"


def annotate_goal_progress(queryset):
    """Ek hi relation (tasks) join hota hai, isliye counts duplicate nahi hote."""
    return queryset.annotate(
        task_count=Count("tasks"),
        done_count=Count("tasks", filter=Q(tasks__status="done")),
        planned_minutes=Sum("tasks__estimated_minutes"),
        done_minutes=Sum("tasks__estimated_minutes", filter=Q(tasks__status="done")),
    )


def attach_progress(goals) -> list:
    items = list(goals)
    for goal in items:
        goal.progress_percent = percent(goal.done_count, goal.task_count)
        goal.planned_minutes = goal.planned_minutes or 0
        goal.done_minutes = goal.done_minutes or 0
        goal.time_percent = (
            min(100, percent(goal.done_minutes, goal.target_minutes)) if goal.target_minutes else None
        )
    return items