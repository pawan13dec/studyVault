"""Quiz analytics (sirf user ka apna data). Charts aur ML-based weak topics Phase 10 mein."""
from django.db.models import Avg, Count, Max, Q

from ..models import QuizAttempt

WEAK_TOPIC_THRESHOLD = 60  # percent
WEAK_TOPIC_MIN_ATTEMPTS = 2


def _submitted(user):
    return QuizAttempt.objects.filter(owner=user, status=QuizAttempt.Status.SUBMITTED)


def _round(value, digits=1):
    return None if value is None else round(float(value), digits)


def overall_stats(user) -> dict:
    result = _submitted(user).aggregate(
        attempts=Count("pk"),
        average=Avg("score_percent"),
        best=Max("score_percent"),
        passed=Count("pk", filter=Q(passed=True)),
    )
    attempts = result["attempts"]
    return {
        "attempts": attempts,
        "average": _round(result["average"]),
        "best": _round(result["best"]),
        "pass_rate": round(result["passed"] * 100 / attempts) if attempts else None,
    }


def subject_breakdown(user) -> list[dict]:
    rows = (
        _submitted(user)
        .values("subject__name")
        .annotate(attempts=Count("pk"), average=Avg("score_percent"))
        .order_by("subject__name")
    )
    return [
        {"name": row["subject__name"] or "No subject", "attempts": row["attempts"], "average": round(float(row["average"]))}
        for row in rows
    ]


def topic_breakdown(user) -> list[dict]:
    rows = (
        _submitted(user)
        .filter(topic__isnull=False)
        .values("topic__title", "subject__name")
        .annotate(attempts=Count("pk"), average=Avg("score_percent"))
        .order_by("topic__title")
    )
    return [
        {
            "topic": row["topic__title"],
            "subject": row["subject__name"] or "",
            "attempts": row["attempts"],
            "average": round(float(row["average"])),
        }
        for row in rows
    ]


def weak_topics(user) -> list[dict]:
    """Rule-based: average threshold se kam AUR kam se kam 2 attempts."""
    weak = [
        row
        for row in topic_breakdown(user)
        if row["average"] < WEAK_TOPIC_THRESHOLD and row["attempts"] >= WEAK_TOPIC_MIN_ATTEMPTS
    ]
    return sorted(weak, key=lambda row: row["average"])


def recent_trend(user, limit: int = 10) -> list[dict]:
    """Pichhle `limit` attempts, purane se naye, har ek ka pichhle attempt se farak."""
    attempts = list(_submitted(user).order_by("-submitted_at", "-pk")[:limit])
    attempts.reverse()
    trend, previous = [], None
    for attempt in attempts:
        score = float(attempt.score_percent)
        trend.append(
            {
                "attempt": attempt,
                "title": attempt.quiz_title,
                "score": round(score),
                "delta": None if previous is None else round(score - previous),
            }
        )
        previous = score
    return trend


def improvement(user):
    """Latest 3 attempts ka average minus unse pehle ke 3 ka average. 6 se kam attempts par None."""
    scores = list(
        _submitted(user).order_by("-submitted_at", "-pk").values_list("score_percent", flat=True)[:6]
    )
    if len(scores) < 6:
        return None
    recent = sum(float(score) for score in scores[:3]) / 3
    earlier = sum(float(score) for score in scores[3:6]) / 3
    return round(recent - earlier, 1)