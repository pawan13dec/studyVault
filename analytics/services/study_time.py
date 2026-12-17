"""Study time ke totals, series aur streak (sirf user ka apna data)."""
from collections import defaultdict
from datetime import date, timedelta

from django.db.models import Q, Sum
from django.db.models.functions import TruncDate

from assessments.models import QuizAttempt
from interview.models import PracticeRecord
from learning.models import Topic
from planner.models import StudyTask
from revision.models import ReviewRecord

from ..formatting import format_minutes
from ..models import StudySession


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())  # Monday


def finished_sessions(user):
    return StudySession.objects.filter(owner=user, minutes__isnull=False)


def minutes_by_day(user, start: date, end: date) -> dict:
    rows = (
        finished_sessions(user)
        .filter(studied_on__range=(start, end))
        .order_by("studied_on")
        .values("studied_on")
        .annotate(total=Sum("minutes"))
    )
    return {row["studied_on"]: row["total"] for row in rows}


def daily_series(user, today: date, days: int = 14) -> list[dict]:
    start = today - timedelta(days=days - 1)
    data = minutes_by_day(user, start, today)
    return [
        {"date": day, "label": day.strftime("%d %b"), "minutes": data.get(day, 0)}
        for day in (start + timedelta(days=offset) for offset in range(days))
    ]


def weekly_series(user, today: date, weeks: int = 8) -> list[dict]:
    first = week_start(today) - timedelta(weeks=weeks - 1)
    totals: dict = defaultdict(int)
    for day, minutes in minutes_by_day(user, first, today).items():
        totals[week_start(day)] += minutes
    return [
        {"start": start, "label": start.strftime("%d %b"), "minutes": totals.get(start, 0)}
        for start in (first + timedelta(weeks=offset) for offset in range(weeks))
    ]


def monthly_series(user, today: date, months: int = 6) -> list[dict]:
    first_index = today.year * 12 + (today.month - 1) - (months - 1)
    first = date(first_index // 12, first_index % 12 + 1, 1)
    totals: dict = defaultdict(int)
    for day, minutes in minutes_by_day(user, first, today).items():
        totals[(day.year, day.month)] += minutes
    series = []
    for offset in range(months):
        year, month = divmod(first_index + offset, 12)
        month += 1
        series.append({"label": date(year, month, 1).strftime("%b %Y"), "minutes": totals.get((year, month), 0)})
    return series


def study_totals(user, today: date) -> dict:
    result = finished_sessions(user).aggregate(
        all_time=Sum("minutes"),
        today=Sum("minutes", filter=Q(studied_on=today)),
        week=Sum("minutes", filter=Q(studied_on__gte=week_start(today), studied_on__lte=today)),
        month=Sum("minutes", filter=Q(studied_on__gte=today.replace(day=1), studied_on__lte=today)),
    )
    values = {key: value or 0 for key, value in result.items()}
    return {
        **values,
        "all_time_hours": round(values["all_time"] / 60, 1),
        "all_time_label": format_minutes(values["all_time"]),
        "today_label": format_minutes(values["today"]),
        "week_label": format_minutes(values["week"]),
        "month_label": format_minutes(values["month"]),
    }


def subject_minutes(user, today: date, days: int = 30) -> list[dict]:
    rows = (
        finished_sessions(user)
        .filter(studied_on__gte=today - timedelta(days=days - 1), studied_on__lte=today)
        .order_by("subject__name")
        .values("subject__name")
        .annotate(total=Sum("minutes"))
    )
    items = [{"name": row["subject__name"] or "No subject", "minutes": row["total"]} for row in rows]
    return sorted(items, key=lambda item: -item["minutes"])


# --------------------------------------------------------------------------- Streak
def _days(queryset, field: str):
    # order_by() zaroori hai: Meta.ordering SELECT DISTINCT ko bigaad deti hai.
    return queryset.order_by().annotate(activity_day=TruncDate(field)).values_list("activity_day", flat=True).distinct()


def activity_dates(user) -> set[date]:
    """Woh saare din jab user ne kuch seekha (study time, quiz, flashcards, interview practice, task ya topic)."""
    sources = [
        finished_sessions(user).order_by().values_list("studied_on", flat=True).distinct(),
        _days(QuizAttempt.objects.filter(owner=user, status=QuizAttempt.Status.SUBMITTED), "submitted_at"),
        _days(ReviewRecord.objects.filter(owner=user), "reviewed_at"),
        _days(PracticeRecord.objects.filter(owner=user), "practiced_at"),
        _days(StudyTask.objects.filter(owner=user, status=StudyTask.Status.DONE, completed_at__isnull=False), "completed_at"),
        _days(Topic.objects.filter(owner=user, is_completed=True, completed_at__isnull=False), "completed_at"),
    ]
    days: set[date] = set()
    for source in sources:
        days.update(day for day in source if day is not None)
    return days


def compute_streaks(days: set[date], today: date) -> tuple[int, int]:
    """(current, longest). Aaj kuch nahi kiya to streak kal tak ki ginti hai (din khatam hone tak bachi rehti hai)."""
    days = {day for day in days if day <= today}
    if not days:
        return 0, 0
    anchor = today if today in days else today - timedelta(days=1)
    current, cursor = 0, anchor
    while cursor in days:
        current += 1
        cursor -= timedelta(days=1)

    longest = run = 0
    previous = None
    for day in sorted(days):
        run = run + 1 if previous is not None and (day - previous).days == 1 else 1
        longest = max(longest, run)
        previous = day
    return current, longest


def streaks(user, today: date) -> tuple[int, int]:
    return compute_streaks(activity_dates(user), today)