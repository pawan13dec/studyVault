"""Revision stats (sirf user ka apna data)."""
from datetime import timedelta

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from learning.services.progress import percent

from ..models import Flashcard, ReviewRecord
from .queue import new_cards_left, state_q
from .scheduler import get_config


def overview(user, today=None, config=None) -> dict:
    today = today or timezone.localdate()
    config = config or get_config()
    counts = Flashcard.objects.filter(owner=user).aggregate(
        total=Count("pk"),
        new=Count("pk", filter=state_q("new", today, config)),
        learning=Count("pk", filter=state_q("learning", today, config)),
        mastered=Count("pk", filter=state_q("mastered", today, config)),
        suspended=Count("pk", filter=state_q("suspended", today, config)),
        due=Count("pk", filter=state_q("due", today, config)),
    )
    active = counts["new"] + counts["learning"] + counts["mastered"]
    counts["active"] = active
    counts["mastery_percent"] = percent(counts["mastered"], active)
    counts["new_available"] = min(counts["new"], new_cards_left(user, today, config))
    counts["queue_total"] = counts["due"] + counts["new_available"]
    counts["reviewed_today"] = ReviewRecord.objects.filter(owner=user, reviewed_at__date=today).count()
    return counts


def recall_rate(user, today=None, days: int = 30):
    """Pichhle `days` din mein kitne reviews 'difficult' nahi the (self-rated). Koi review nahi to None."""
    today = today or timezone.localdate()
    since = today - timedelta(days=days - 1)
    result = ReviewRecord.objects.filter(owner=user, reviewed_at__date__gte=since).aggregate(
        total=Count("pk"), recalled=Count("pk", filter=~Q(rating=ReviewRecord.Rating.DIFFICULT))
    )
    return percent(result["recalled"], result["total"]) if result["total"] else None


def forecast(user, today=None, days: int = 7) -> list[dict]:
    """Agle `days` din mein roz kitne cards due hain. Overdue cards 'aaj' mein ginte hain."""
    today = today or timezone.localdate()
    rows = (
        Flashcard.objects.filter(
            owner=user, is_suspended=False, review_count__gt=0, due_date__lte=today + timedelta(days=days - 1)
        )
        .order_by("due_date")
        .values("due_date")
        .annotate(count=Count("pk"))
    )
    counts: dict = {}
    for row in rows:
        day = max(row["due_date"], today)
        counts[day] = counts.get(day, 0) + row["count"]
    peak = max(counts.values(), default=0)
    return [
        {"date": day, "count": counts.get(day, 0), "width": percent(counts.get(day, 0), peak), "is_today": day == today}
        for day in (today + timedelta(days=offset) for offset in range(days))
    ]


def recent_activity(user, today=None, days: int = 7) -> list[dict]:
    today = today or timezone.localdate()
    first_day = today - timedelta(days=days - 1)
    rows = (
        ReviewRecord.objects.filter(owner=user, reviewed_at__date__gte=first_day)
        .annotate(day=TruncDate("reviewed_at"))
        .order_by("day")
        .values("day")
        .annotate(count=Count("pk"))
    )
    counts = {row["day"]: row["count"] for row in rows}
    peak = max(counts.values(), default=0)
    return [
        {"date": day, "count": counts.get(day, 0), "width": percent(counts.get(day, 0), peak)}
        for day in (first_day + timedelta(days=offset) for offset in range(days))
    ]


def by_subject(user, today=None, config=None) -> list[dict]:
    today = today or timezone.localdate()
    config = config or get_config()
    rows = (
        Flashcard.objects.filter(owner=user, is_suspended=False)
        .order_by("subject__name")
        .values("subject__name")
        .annotate(
            total=Count("pk"),
            mastered=Count("pk", filter=state_q("mastered", today, config)),
            due=Count("pk", filter=state_q("due", today, config)),
        )
    )
    return [
        {
            "name": row["subject__name"] or "No subject",
            "total": row["total"],
            "mastered": row["mastered"],
            "due": row["due"],
            "percent": percent(row["mastered"], row["total"]),
        }
        for row in rows
    ]


def dashboard_widget(user, today=None, config=None) -> dict:
    data = overview(user, today, config)
    return {key: data[key] for key in ("total", "due", "new_available", "queue_total", "mastered", "reviewed_today")}