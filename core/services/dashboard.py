from django.db.models import Avg, Count, Q
from django.utils import timezone

from analytics.services.study_time import streaks, study_totals
from assessments.models import QuizAttempt
from interview.models import InterviewQuestion
from learning.models import Course, Subject, Topic
from planner.models import StudyGoal, StudyTask
from planner.services.goals import annotate_goal_progress, attach_progress, current_goal_q
from planner.services.overview import get_plan
from resources.models import Diagram, Note, StudyMaterial


def get_dashboard_stats(user) -> dict:
    """Sirf `user` ke apne data ke stats. Business logic yahan, template mein nahi."""
    today = timezone.localdate()

    topic_totals = Topic.objects.filter(owner=user).aggregate(
        total=Count("pk"),
        completed=Count("pk", filter=Q(is_completed=True)),
    )
    total_topics = topic_totals["total"]
    completed_topics = topic_totals["completed"]

    quiz_totals = QuizAttempt.objects.filter(owner=user, status=QuizAttempt.Status.SUBMITTED).aggregate(
        count=Count("pk"), average=Avg("score_percent")
    )
    average_score = quiz_totals["average"]

    interview = InterviewQuestion.objects.filter(owner=user).aggregate(
        total=Count("pk"),
        mastered=Count("pk", filter=Q(status=InterviewQuestion.Status.MASTERED)),
    )

    study = study_totals(user, today)
    current_streak, _ = streaks(user, today)

    return {
        "subjects": Subject.objects.filter(owner=user).count(),
        "courses": Course.objects.filter(owner=user).count(),
        "topics": total_topics,
        "completed_topics": completed_topics,
        "topic_completion_percent": (
            round(completed_topics * 100 / total_topics) if total_topics else 0
        ),
        "notes": Note.objects.filter(owner=user, is_archived=False).count(),
        "materials": StudyMaterial.objects.filter(owner=user, is_archived=False).count(),
        "diagrams": Diagram.objects.filter(owner=user, is_archived=False).count(),
        "quizzes_attempted": quiz_totals["count"],
        "avg_quiz_score": f"{round(float(average_score))}%" if average_score is not None else "—",
        "interview_progress": f"{interview['mastered']}/{interview['total']}" if interview["total"] else "—",
        "study_hours": f"{study['all_time'] / 60:.1f}",
        "study_week_label": study["week_label"],
        "streak_days": current_streak,
        "tasks_completed": StudyTask.objects.filter(owner=user, status=StudyTask.Status.DONE).count(),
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


def get_plan_widget(user) -> dict:
    return get_plan(user, overdue_limit=3, today_limit=5, upcoming_limit=5)


def get_current_goals(user, limit: int = 3):
    goals = annotate_goal_progress(
        StudyGoal.objects.filter(owner=user).filter(current_goal_q(timezone.localdate()))
    ).order_by("title")
    return attach_progress(goals[:limit])


def get_revision_widget(user) -> dict:
    from revision.services.stats import dashboard_widget

    return dashboard_widget(user)


def get_guidance_widget(user) -> dict:
    from guidance.models import GuidanceRun, MLRecommendation

    items = list(MLRecommendation.objects.filter(owner=user, status=MLRecommendation.Status.ACTIVE).order_by("-score")[:3])
    return {"items": items, "has_run": GuidanceRun.objects.filter(owner=user).exists()}