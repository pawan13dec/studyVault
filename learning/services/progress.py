from django.db.models import Count, Q


def percent(done: int, total: int) -> int:
    """Completion percentage (0 agar total 0 ho)."""
    return round(done * 100 / total) if total else 0


def annotate_subject_progress(queryset):
    """Har subject ke saath course/topic counts ek hi query mein (N+1 nahi).

    distinct=True zaroori hai, warna JOIN ki wajah se counts duplicate ho jate hain.
    """
    return queryset.annotate(
        course_count=Count("courses", distinct=True),
        topic_count=Count("courses__topics", distinct=True),
        completed_topic_count=Count(
            "courses__topics",
            filter=Q(courses__topics__is_completed=True),
            distinct=True,
        ),
    )


def annotate_course_progress(queryset):
    return queryset.annotate(
        topic_count=Count("topics", distinct=True),
        completed_topic_count=Count(
            "topics", filter=Q(topics__is_completed=True), distinct=True
        ),
    )


def attach_percent(objects) -> list:
    """Annotated objects par `progress_percent` attribute lagata hai."""
    items = list(objects)
    for item in items:
        item.progress_percent = percent(item.completed_topic_count, item.topic_count)
    return items