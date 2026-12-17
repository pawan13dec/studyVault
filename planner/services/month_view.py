import calendar
from datetime import date

from django.utils import timezone

from ..models import StudyTask

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MAX_VISIBLE_PER_DAY = 3


def parse_month(raw, today) -> tuple[int, int]:
    """'2026-12' -> (2026, 12). Galat ya bahar ki value par aaj ka mahina."""
    try:
        year_text, month_text = (raw or "").split("-")
        year, month = int(year_text), int(month_text)
        if not (2000 <= year <= 2100 and 1 <= month <= 12):
            raise ValueError
    except ValueError:
        return today.year, today.month
    return year, month


def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def month_key(year: int, month: int) -> str:
    return f"{year:04d}-{month:02d}"


def build_month(user, year, month, today=None) -> dict:
    """Mahine ka grid (Monday se shuru). Har din ke sirf pehle 3 tasks, baaki ka count."""
    today = today or timezone.localdate()
    weeks = calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)
    first_day, last_day = weeks[0][0], weeks[-1][-1]

    by_day: dict = {}
    for task in StudyTask.objects.filter(owner=user, due_date__range=(first_day, last_day)):
        by_day.setdefault(task.due_date, []).append(task)

    rows = []
    for week in weeks:
        row = []
        for day in week:
            items = sorted(by_day.get(day, []), key=lambda task: (task.status == "done", -task.priority, task.pk))
            row.append(
                {
                    "date": day,
                    "in_month": day.month == month,
                    "is_today": day == today,
                    "tasks": items[:MAX_VISIBLE_PER_DAY],
                    "more": max(0, len(items) - MAX_VISIBLE_PER_DAY),
                    "total": len(items),
                }
            )
        rows.append(row)

    prev_year, prev_month = shift_month(year, month, -1)
    next_year, next_month = shift_month(year, month, 1)
    return {
        "title": date(year, month, 1).strftime("%B %Y"),
        "weeks": rows,
        "weekdays": WEEKDAY_NAMES,
        "prev": month_key(prev_year, prev_month),
        "next": month_key(next_year, next_month),
        "is_current_month": (year, month) == (today.year, today.month),
    }