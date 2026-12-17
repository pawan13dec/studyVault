"""Chart.js ke liye JSON-safe data (sirf str/int/float/None/bool)."""
from django.utils import timezone

from assessments.models import QuizAttempt

from . import study_time


def build_charts(user, today, revision_counts: dict) -> dict:
    daily = study_time.daily_series(user, today)
    weekly = study_time.weekly_series(user, today)
    monthly = study_time.monthly_series(user, today)
    subjects = study_time.subject_minutes(user, today)

    attempts = list(
        QuizAttempt.objects.filter(owner=user, status=QuizAttempt.Status.SUBMITTED).order_by("-submitted_at", "-pk")[:10]
    )
    attempts.reverse()  # purane se naye

    flashcards = [revision_counts["new"], revision_counts["learning"], revision_counts["mastered"]]
    return {
        "daily": {
            "labels": [item["label"] for item in daily],
            "minutes": [item["minutes"] for item in daily],
            "has_data": any(item["minutes"] for item in daily),
        },
        "weekly": {
            "labels": [item["label"] for item in weekly],
            "hours": [round(item["minutes"] / 60, 1) for item in weekly],
            "has_data": any(item["minutes"] for item in weekly),
        },
        "monthly": {
            "labels": [item["label"] for item in monthly],
            "hours": [round(item["minutes"] / 60, 1) for item in monthly],
            "has_data": any(item["minutes"] for item in monthly),
        },
        "subjects": {
            "labels": [item["name"] for item in subjects],
            "minutes": [item["minutes"] for item in subjects],
            "has_data": bool(subjects),
        },
        "quiz": {
            "labels": [timezone.localtime(attempt.submitted_at).strftime("%d %b") for attempt in attempts],
            "score": [float(attempt.score_percent or 0) for attempt in attempts],
            "accuracy": [attempt.accuracy_percent for attempt in attempts],
            "has_data": bool(attempts),
        },
        "flashcards": {
            "labels": ["New", "Learning", "Mastered"],
            "values": flashcards,
            "has_data": any(flashcards),
        },
    }