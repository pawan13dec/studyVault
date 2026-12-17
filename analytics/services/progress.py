"""Learning progress ke numbers: subject/course/topic, quiz, goals, tasks."""
from datetime import timedelta

from django.db.models import Count, Q, Sum

from assessments.models import QuizAttempt
from assessments.services import analytics as quiz_analytics
from learning.models import Course, Subject, Topic
from learning.services.progress import annotate_course_progress, annotate_subject_progress, percent
from planner.models import StudyGoal, StudyTask
from planner.services.goals import annotate_goal_progress, attach_progress

from ..formatting import format_minutes
from ..models import StudySession


def subject_progress(user) -> list[dict]:
    subjects = list(annotate_subject_progress(Subject.objects.filter(owner=user)).order_by("name"))
    quiz_average = {row["name"]: row["average"] for row in quiz_analytics.subject_breakdown(user)}
    minutes = dict(
        StudySession.objects.filter(owner=user, minutes__isnull=False, subject__isnull=False)
        .order_by()
        .values_list("subject_id")
        .annotate(total=Sum("minutes"))
    )
    rows = []
    for subject in subjects:
        studied = minutes.get(subject.pk, 0)
        rows.append(
            {
                "id": subject.pk,
                "name": subject.name,
                "courses": subject.course_count,
                "topics_done": subject.completed_topic_count,
                "topics_total": subject.topic_count,
                "percent": percent(subject.completed_topic_count, subject.topic_count),
                "quiz_average": quiz_average.get(subject.name),
                "minutes": studied,
                "minutes_label": format_minutes(studied),
            }
        )
    return rows


def course_progress(user, limit: int = 12) -> dict:
    courses = annotate_course_progress(Course.objects.filter(owner=user).select_related("subject")).order_by(
        "subject__name", "title"
    )
    total = courses.count()
    rows = [
        {
            "id": course.pk,
            "title": course.title,
            "subject": course.subject.name,
            "topics_done": course.completed_topic_count,
            "topics_total": course.topic_count,
            "percent": percent(course.completed_topic_count, course.topic_count),
        }
        for course in courses[:limit]
    ]
    return {"rows": rows, "total": total, "limit": limit}


def topic_totals(user) -> dict:
    result = Topic.objects.filter(owner=user).aggregate(
        total=Count("pk"), completed=Count("pk", filter=Q(is_completed=True))
    )
    result["percent"] = percent(result["completed"], result["total"])
    return result


def quiz_summary(user) -> dict:
    overall = quiz_analytics.overall_stats(user)
    sums = QuizAttempt.objects.filter(owner=user, status=QuizAttempt.Status.SUBMITTED).aggregate(
        correct=Sum("correct_count"), wrong=Sum("wrong_count")
    )
    correct, wrong = sums["correct"] or 0, sums["wrong"] or 0
    overall["accuracy"] = percent(correct, correct + wrong) if correct + wrong else None
    return overall


def goal_completion(user, today) -> dict:
    """Jin goals ka period shuru ho chuka hai: kitne poore hue (sirf wo jinke tasks hain)."""
    goals = annotate_goal_progress(StudyGoal.objects.filter(owner=user, period_start__lte=today)).order_by("-period_start")
    items = attach_progress(goals[:500])
    with_tasks = [goal for goal in items if goal.task_count]
    achieved = [goal for goal in with_tasks if goal.done_count == goal.task_count]
    average = round(sum(goal.progress_percent for goal in with_tasks) / len(with_tasks)) if with_tasks else None
    return {
        "total": len(items),
        "with_tasks": len(with_tasks),
        "achieved": len(achieved),
        "average_progress": average,
    }


def task_totals(user, today) -> dict:
    week_first = today - timedelta(days=today.weekday())
    return StudyTask.objects.filter(owner=user).aggregate(
        total=Count("pk"),
        done=Count("pk", filter=Q(status=StudyTask.Status.DONE)),
        done_week=Count("pk", filter=Q(status=StudyTask.Status.DONE, completed_at__date__gte=week_first)),
        overdue=Count("pk", filter=~Q(status=StudyTask.Status.DONE) & Q(due_date__lt=today)),
    )