from django.utils import timezone

from interview.services import readiness
from revision.services import stats as revision_stats

from . import progress, study_time
from .charts import build_charts
from .sessions import running_session


def build_overview(user, today=None) -> dict:
    """My Progress page ka saara data ek jagah."""
    today = today or timezone.localdate()
    current_streak, longest_streak = study_time.streaks(user, today)
    revision = revision_stats.overview(user, today)
    return {
        "today": today,
        "study": study_time.study_totals(user, today),
        "streak": {"current": current_streak, "longest": longest_streak},
        "charts": build_charts(user, today, revision),
        "subjects": progress.subject_progress(user),
        "courses": progress.course_progress(user),
        "topics": progress.topic_totals(user),
        "quiz": progress.quiz_summary(user),
        "revision": {**revision, "recall_rate": revision_stats.recall_rate(user, today)},
        "interview": {"overall": readiness.overall(user), "categories": readiness.by_category(user)},
        "goals": progress.goal_completion(user, today),
        "tasks": progress.task_totals(user, today),
        "running": running_session(user),
    }