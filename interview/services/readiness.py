"""Readiness numbers (sirf user ka apna data). Readiness = mastered / total. ML-based version Phase 10 mein."""
from datetime import timedelta

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from ..models import InterviewQuestion, PracticeRecord

Status = InterviewQuestion.Status


def percent(part: int, whole: int) -> int:
    return round(part * 100 / whole) if whole else 0


def overall(user) -> dict:
    counts = InterviewQuestion.objects.filter(owner=user).aggregate(
        total=Count("pk"),
        new=Count("pk", filter=Q(status=Status.NEW)),
        learning=Count("pk", filter=Q(status=Status.LEARNING)),
        needs_revision=Count("pk", filter=Q(status=Status.NEEDS_REVISION)),
        mastered=Count("pk", filter=Q(status=Status.MASTERED)),
    )
    counts["practiced"] = counts["total"] - counts["new"]  # "completed" = kam se kam ek baar practice/mark hua
    counts["readiness"] = percent(counts["mastered"], counts["total"])
    counts["practiced_percent"] = percent(counts["practiced"], counts["total"])
    return counts


def by_category(user) -> list[dict]:
    rows = (
        InterviewQuestion.objects.filter(owner=user)
        .order_by("category")
        .values("category")
        .annotate(
            total=Count("pk"),
            practiced=Count("pk", filter=~Q(status=Status.NEW)),
            needs_revision=Count("pk", filter=Q(status=Status.NEEDS_REVISION)),
            mastered=Count("pk", filter=Q(status=Status.MASTERED)),
        )
    )
    labels = dict(InterviewQuestion.Category.choices)
    order = {value: index for index, value in enumerate(InterviewQuestion.Category.values)}
    result = [
        {
            "category": row["category"],
            "label": labels.get(row["category"], row["category"]),
            "total": row["total"],
            "practiced": row["practiced"],
            "needs_revision": row["needs_revision"],
            "mastered": row["mastered"],
            "readiness": percent(row["mastered"], row["total"]),
        }
        for row in rows
    ]
    return sorted(result, key=lambda row: order.get(row["category"], 99))


def focus_categories(rows: list[dict], limit: int = 3) -> list[dict]:
    """Jahan sabse zyada kaam baaki hai: kam readiness, phir zyada 'needs revision'."""
    open_rows = [row for row in rows if row["total"] > 0 and row["readiness"] < 100]
    return sorted(open_rows, key=lambda row: (row["readiness"], -row["needs_revision"]))[:limit]


def recent_activity(user, days: int = 7) -> list[dict]:
    """Pichhle `days` din (aaj tak) mein roz kitne questions practice hue. Khaali din 0."""
    today = timezone.localdate()
    first_day = today - timedelta(days=days - 1)
    rows = (
        PracticeRecord.objects.filter(owner=user, practiced_at__date__gte=first_day)
        .annotate(day=TruncDate("practiced_at"))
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