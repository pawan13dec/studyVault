"""Personalized 'agla kadam': next topic, aur weak/revise areas ke liye quiz, materials, interview questions.
Sab kuch on-demand aur sirf user ke apne data se."""
from django.db.models import Count, F, Max, Q

from assessments.models import Quiz
from interview.models import InterviewQuestion
from learning.models import Course, Topic
from resources.models import StudyMaterial


def next_topics(user, limit: int = 3) -> list[dict]:
    """Jin courses mein aapne kaam shuru kiya hai unka agla incomplete topic (sabse haal ki progress wala pehle).
    Koi course shuru nahi kiya to sabse purane course ka pehla topic."""
    courses = list(
        Course.objects.filter(owner=user)
        .select_related("subject")
        .annotate(
            total=Count("topics"),
            done=Count("topics", filter=Q(topics__is_completed=True)),
            last_done=Max("topics__completed_at"),
        )
        .filter(total__gt=F("done"))
    )
    started = [course for course in courses if course.done > 0]
    if started:
        started.sort(
            key=lambda course: (course.last_done.timestamp() if course.last_done else 0.0, course.done / course.total),
            reverse=True,
        )
        chosen = started[:limit]
    else:
        chosen = sorted(courses, key=lambda course: (course.created_at, course.pk))[:1]

    entries = []
    for course in chosen:
        topic = Topic.objects.filter(owner=user, course=course, is_completed=False).order_by("order", "id").first()
        if topic is None:
            continue
        reason = (
            f"Next in {course.title} ({course.done} of {course.total} topics done)"
            if course.done
            else f"Start with the first topic of {course.title}"
        )
        entries.append(
            {"topic": topic, "course": course, "subject": course.subject.name, "done": course.done,
             "total": course.total, "reason": reason}
        )
    return entries


def _area_q(rec):
    if rec.area_kind == "topic" and rec.topic_id:
        return Q(topic_id=rec.topic_id)
    if rec.area_kind == "subject" and rec.subject_id:
        return Q(subject_id=rec.subject_id)
    return None


def area_suggestions(user, rec) -> dict:
    """Ek weak/revise area ke liye: practice quiz (sabse kam haal mein diya hua), materials, interview questions."""
    area = _area_q(rec)
    if area is None:
        return {"quiz": None, "materials": [], "interview": None}

    quiz = (
        Quiz.objects.filter(owner=user, is_archived=False)
        .filter(area)
        .annotate(
            question_count=Count("questions", distinct=True),
            last_attempt=Max("attempts__submitted_at", filter=Q(attempts__status="submitted")),
        )
        .filter(question_count__gt=0)
        .order_by(F("last_attempt").asc(nulls_first=True), "pk")
        .first()
    )
    materials = list(StudyMaterial.objects.filter(owner=user, is_archived=False).filter(area).order_by("-created_at")[:2])
    interview = InterviewQuestion.objects.filter(owner=user).filter(area).aggregate(
        total=Count("pk"),
        needs_revision=Count("pk", filter=Q(status="needs_revision")),
        new=Count("pk", filter=Q(status="new")),
    )
    return {"quiz": quiz, "materials": materials, "interview": interview if interview["total"] else None}


def area_steps(user, recommendations, limit: int = 5) -> list[dict]:
    """Recommendations (weak pehle) ke liye suggestions; ek area ek hi baar; khaali wale hata do."""
    steps, seen = [], set()
    for rec in recommendations:
        if rec.area_key in seen:
            continue
        seen.add(rec.area_key)
        suggestions = area_suggestions(user, rec)
        if suggestions["quiz"] or suggestions["materials"] or suggestions["interview"]:
            steps.append({"rec": rec, **suggestions})
        if len(steps) >= limit:
            break
    return steps