import calendar
from datetime import date, timedelta


def period_bounds(period: str, day: date) -> tuple[date, date]:
    """Kisi bhi `day` ke liye us period (daily/weekly/monthly) ka (pehla din, aakhri din).
    Weekly = Monday se Sunday."""
    if period == "weekly":
        start = day - timedelta(days=day.weekday())
        return start, start + timedelta(days=6)
    if period == "monthly":
        last_day = calendar.monthrange(day.year, day.month)[1]
        return day.replace(day=1), day.replace(day=last_day)
    return day, day


def parse_iso_date(value):
    """'2026-12-31' -> date. Kuch bhi galat ho to None."""
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None