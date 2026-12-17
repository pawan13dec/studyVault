"""Study pattern analysis: describe karta hai ki aap kaise padhte ho (prediction nahi)."""
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from analytics.services.study_time import minutes_by_day, subject_minutes
from assessments.services.analytics import improvement
from planner.models import StudyTask

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MIN_ACTIVE_DAYS_FOR_WEEKDAY = 4
MIN_TASKS_FOR_RATE = 3


def study_patterns(user, today=None, days: int = 28) -> dict:
    today = today or timezone.localdate()
    start = today - timedelta(days=days - 1)
    per_day = minutes_by_day(user, start, today)

    active_days = len(per_day)
    total = sum(per_day.values())
    weekday_totals = [0] * 7
    for day, minutes in per_day.items():
        weekday_totals[day.weekday()] += minutes
    peak = max(weekday_totals)
    weekday_minutes = [
        {"name": name[:3], "minutes": minutes, "width": round(minutes * 100 / peak) if peak else 0}
        for name, minutes in zip(WEEKDAYS, weekday_totals)
    ]
    best_weekday = (
        WEEKDAYS[weekday_totals.index(peak)] if peak and active_days >= MIN_ACTIVE_DAYS_FOR_WEEKDAY else None
    )

    subjects = [item for item in subject_minutes(user, today, 30) if item["name"] != "No subject"]

    tasks = StudyTask.objects.filter(owner=user, due_date__range=(today - timedelta(days=29), today)).aggregate(
        total=Count("pk"), done=Count("pk", filter=Q(status=StudyTask.Status.DONE))
    )
    task_rate = None
    if tasks["total"] >= MIN_TASKS_FOR_RATE:
        task_rate = {**tasks, "percent": round(tasks["done"] * 100 / tasks["total"])}

    return {
        "days": days,
        "has_data": active_days > 0,
        "active_days": active_days,
        "total_minutes": total,
        "avg_per_active_day": round(total / active_days) if active_days else 0,
        "consistency_percent": round(active_days * 100 / days),
        "weekday_minutes": weekday_minutes,
        "best_weekday": best_weekday,
        "top_subject": subjects[0]["name"] if subjects else None,
        "task_rate": task_rate,
        "quiz_improvement": improvement(user),
    }