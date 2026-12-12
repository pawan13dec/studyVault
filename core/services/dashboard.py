from django.db.models import Count, Q

from learning.models import Course, Subject, Topic
from resources.models import Note


def get_dashboard_stats(user) -> dict:
    """Sirf `user` ke apne data ke stats. Business logic yahan, template mein nahi."""
    topic_totals = Topic.objects.filter(owner=user).aggregate(
        total=Count("pk"),
        completed=Count("pk", filter=Q(is_completed=True)),
    )
    total_topics = topic_totals["total"]
    completed_topics = topic_totals["completed"]
    return {
        "subjects": Subject.objects.filter(owner=user).count(),
        "courses": Course.objects.filter(owner=user).count(),
        "topics": total_topics,
        "completed_topics": completed_topics,
        "topic_completion_percent": (
            round(completed_topics * 100 / total_topics) if total_topics else 0
        ),
        "notes": Note.objects.filter(owner=user, is_archived=False).count(),
    }


def get_recent_subjects(user, limit: int = 5):
    # annotate se course count ek hi query mein aata hai (N+1 problem nahi).
    return (
        Subject.objects.filter(owner=user)
        .annotate(course_count=Count("courses"))
        .order_by("-created_at")[:limit]
    )


def get_recent_notes(user, limit: int = 5):
    return (
        Note.objects.filter(owner=user, is_archived=False)
        .defer("content")
        .select_related("subject")
        .order_by("-updated_at")[:limit]
    )