"""CSV / Excel reports. Har report sirf user ka apna data deti hai."""
from dataclasses import dataclass
from typing import Callable, Iterable

from django.utils import timezone

from assessments.models import QuizAttempt
from interview.models import PracticeRecord
from planner.models import StudyTask
from revision.models import ReviewRecord

from ..models import StudySession
from . import progress

MAX_EXPORT_ROWS = 20_000
# Excel/Sheets in se shuru hone wale text ko formula samajh sakte hain (CSV/formula injection).
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value):
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def _dt(value) -> str:
    return "" if value is None else timezone.localtime(value).strftime("%Y-%m-%d %H:%M")


def _date(value) -> str:
    return "" if value is None else value.isoformat()


def _text(obj, attribute: str) -> str:
    return "" if obj is None else getattr(obj, attribute)


def _sessions(user) -> Iterable[list]:
    queryset = (
        StudySession.objects.filter(owner=user, minutes__isnull=False)
        .select_related("subject", "course", "topic")
        .order_by("-studied_on", "-pk")[:MAX_EXPORT_ROWS]
    )
    for session in queryset:
        yield [
            _date(session.studied_on), session.minutes, session.get_source_display(),
            _text(session.subject, "name"), _text(session.course, "title"), _text(session.topic, "title"), session.note,
        ]


def _quizzes(user) -> Iterable[list]:
    queryset = (
        QuizAttempt.objects.filter(owner=user, status=QuizAttempt.Status.SUBMITTED)
        .select_related("subject", "topic")
        .order_by("-submitted_at", "-pk")[:MAX_EXPORT_ROWS]
    )
    for attempt in queryset:
        yield [
            _dt(attempt.submitted_at), attempt.quiz_title, _text(attempt.subject, "name"), _text(attempt.topic, "title"),
            float(attempt.score_percent or 0), "Yes" if attempt.passed else "No",
            attempt.correct_count, attempt.wrong_count, attempt.unanswered_count, attempt.total_questions,
        ]


def _reviews(user) -> Iterable[list]:
    queryset = ReviewRecord.objects.filter(owner=user).select_related("card").order_by("-reviewed_at", "-pk")[:MAX_EXPORT_ROWS]
    for record in queryset:
        yield [_dt(record.reviewed_at), record.card.front, record.get_rating_display(), record.interval_after, _date(record.due_after)]


def _tasks(user) -> Iterable[list]:
    queryset = StudyTask.objects.filter(owner=user).select_related("goal", "subject").order_by("-created_at", "-pk")[:MAX_EXPORT_ROWS]
    for task in queryset:
        yield [
            task.title, task.get_status_display(), task.get_priority_display(), _date(task.due_date),
            _dt(task.completed_at), _text(task.goal, "title"), _text(task.subject, "name"), task.estimated_minutes or "",
        ]


def _practice(user) -> Iterable[list]:
    queryset = PracticeRecord.objects.filter(owner=user).select_related("question").order_by("-practiced_at", "-pk")[:MAX_EXPORT_ROWS]
    for record in queryset:
        yield [_dt(record.practiced_at), record.question.text, record.question.get_category_display(), record.get_result_display()]


def _subject_progress(user) -> Iterable[list]:
    for row in progress.subject_progress(user):
        yield [
            row["name"], row["courses"], row["topics_done"], row["topics_total"], row["percent"],
            "" if row["quiz_average"] is None else row["quiz_average"], row["minutes"],
        ]


@dataclass(frozen=True)
class Report:
    slug: str
    title: str
    sheet: str
    headers: list
    rows: Callable


REPORTS = {
    report.slug: report
    for report in [
        Report("study-sessions", "Study sessions", "Study sessions",
               ["Date", "Minutes", "Source", "Subject", "Course", "Topic", "Note"], _sessions),
        Report("quiz-attempts", "Quiz attempts", "Quiz attempts",
               ["Submitted", "Quiz", "Subject", "Topic", "Score %", "Passed", "Correct", "Wrong", "Unanswered", "Questions"], _quizzes),
        Report("flashcard-reviews", "Flashcard reviews", "Flashcard reviews",
               ["Reviewed", "Question", "Rating", "Next interval (days)", "Next review"], _reviews),
        Report("tasks", "Study tasks", "Tasks",
               ["Task", "Status", "Priority", "Due date", "Completed", "Goal", "Subject", "Estimated minutes"], _tasks),
        Report("interview-practice", "Interview practice", "Interview practice",
               ["Practiced", "Question", "Category", "Result"], _practice),
        Report("subject-progress", "Subject progress", "Subject progress",
               ["Subject", "Courses", "Topics done", "Topics total", "Completion %", "Avg quiz score %", "Study minutes"], _subject_progress),
    ]
}