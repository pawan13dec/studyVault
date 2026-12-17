"""User ka raw data ek jagah load karke validate karna. Sirf `user` ka apna data (har query owner=user se bandhi)."""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from django.db.models import Max
from django.utils import timezone

from analytics.models import StudySession
from assessments.models import QuizAttempt
from interview.models import InterviewQuestion, PracticeRecord
from learning.models import Subject, Topic
from resources.models import Note
from revision.models import Flashcard, ReviewRecord

from .config import GuidanceConfig

Area = tuple[str, int] | None  # ("topic", id) / ("subject", id) / None (kahin linked nahi)
VALID_RATINGS = {"difficult", "medium", "easy"}


def local_date(value: datetime | None) -> date | None:
    return None if value is None else timezone.localtime(value).date()


@dataclass(frozen=True)
class SubjectInfo:
    id: int
    name: str
    created: date


@dataclass(frozen=True)
class TopicInfo:
    id: int
    title: str
    subject_id: int
    subject_name: str
    created: date
    completed_on: date | None


@dataclass(frozen=True)
class QuizRow:
    area: Area
    score: float
    passed: bool
    correct: int
    wrong: int
    day: date


@dataclass(frozen=True)
class CardRow:
    id: int
    area: Area
    lapses: int
    review_count: int
    due_date: date
    last_reviewed: date | None


@dataclass(frozen=True)
class ReviewRow:
    area: Area
    rating: str


@dataclass(frozen=True)
class InterviewRow:
    id: int
    area: Area
    needs_revision: bool
    last_practiced: date | None


@dataclass(frozen=True)
class PracticeRow:
    area: Area


@dataclass(frozen=True)
class NoteRow:
    area: Area
    needs_revision: bool


@dataclass(frozen=True)
class SessionRow:
    area: Area
    last_day: date


@dataclass
class PreparedData:
    now: datetime
    today: date
    subjects: dict
    topics: dict
    quizzes: list = field(default_factory=list)
    cards: list = field(default_factory=list)
    reviews: list = field(default_factory=list)
    interview: list = field(default_factory=list)
    practices: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    sessions: list = field(default_factory=list)
    coverage: dict = field(default_factory=dict)


def resolve_area(topics: dict, subjects: dict, topic_id, subject_id) -> Area:
    """Area = topic (agar link hai), warna subject, warna None."""
    if topic_id is not None and topic_id in topics:
        return ("topic", topic_id)
    if subject_id is not None and subject_id in subjects:
        return ("subject", subject_id)
    return None


def load_user_data(user, now: datetime, config: GuidanceConfig) -> PreparedData:
    today = timezone.localdate(now)
    window_start = now - timedelta(days=config.review_window_days)
    invalid = 0

    subjects = {
        row["id"]: SubjectInfo(row["id"], row["name"], local_date(row["created_at"]))
        for row in Subject.objects.filter(owner=user).values("id", "name", "created_at")
    }
    topics = {
        row["id"]: TopicInfo(
            id=row["id"],
            title=row["title"],
            subject_id=row["course__subject_id"],
            subject_name=row["course__subject__name"],
            created=local_date(row["created_at"]),
            completed_on=local_date(row["completed_at"]) if row["is_completed"] else None,
        )
        for row in Topic.objects.filter(owner=user).values(
            "id", "title", "is_completed", "completed_at", "created_at", "course__subject_id", "course__subject__name"
        )
    }

    def area(topic_id, subject_id) -> Area:
        return resolve_area(topics, subjects, topic_id, subject_id)

    # --- Quizzes (sabse naye max_quiz_rows; ascending order mein)
    quiz_rows = list(
        QuizAttempt.objects.filter(owner=user, status=QuizAttempt.Status.SUBMITTED)
        .order_by("-submitted_at", "-pk")
        .values(
            "topic_id", "subject_id", "score_percent", "passing_score_percent",
            "correct_count", "wrong_count", "submitted_at",
        )[: config.max_quiz_rows]
    )
    quiz_rows.reverse()
    quizzes = []
    for row in quiz_rows:
        if row["score_percent"] is None or row["submitted_at"] is None:
            invalid += 1
            continue
        score = min(100.0, max(0.0, float(row["score_percent"])))
        passing = float(row["passing_score_percent"] or 60)
        quizzes.append(
            QuizRow(
                area=area(row["topic_id"], row["subject_id"]),
                score=score,
                passed=score >= passing,
                correct=row["correct_count"] or 0,
                wrong=row["wrong_count"] or 0,
                day=local_date(row["submitted_at"]),
            )
        )

    # --- Flashcards (suspended cards guidance mein nahi aate)
    cards = [
        CardRow(
            id=row["id"],
            area=area(row["topic_id"], row["subject_id"]),
            lapses=row["lapses"] or 0,
            review_count=row["review_count"] or 0,
            due_date=row["due_date"],
            last_reviewed=local_date(row["last_reviewed_at"]),
        )
        for row in Flashcard.objects.filter(owner=user, is_suspended=False).values(
            "id", "topic_id", "subject_id", "lapses", "review_count", "due_date", "last_reviewed_at"
        )
    ]
    card_area = {card.id: card.area for card in cards}
    reviews = []
    for row in ReviewRecord.objects.filter(
        owner=user, reviewed_at__gte=window_start, card__is_suspended=False
    ).values("card_id", "rating"):
        if row["rating"] not in VALID_RATINGS:
            invalid += 1
            continue
        if row["card_id"] in card_area:
            reviews.append(ReviewRow(area=card_area[row["card_id"]], rating=row["rating"]))

    # --- Interview
    interview = [
        InterviewRow(
            id=row["id"],
            area=area(row["topic_id"], row["subject_id"]),
            needs_revision=row["status"] == InterviewQuestion.Status.NEEDS_REVISION,
            last_practiced=local_date(row["last_practiced_at"]),
        )
        for row in InterviewQuestion.objects.filter(owner=user).values(
            "id", "topic_id", "subject_id", "status", "last_practiced_at"
        )
    ]
    question_area = {item.id: item.area for item in interview}
    practices = [
        PracticeRow(area=question_area[row["question_id"]])
        for row in PracticeRecord.objects.filter(owner=user, practiced_at__gte=window_start).values("question_id")
        if row["question_id"] in question_area
    ]

    # --- Notes
    notes = [
        NoteRow(
            area=area(row["topic_id"], row["subject_id"]),
            needs_revision=row["revision_status"] == Note.RevisionStatus.NEEDS_REVISION,
        )
        for row in Note.objects.filter(owner=user, is_archived=False).values("topic_id", "subject_id", "revision_status")
    ]

    # --- Study sessions (sirf "last activity" ke liye: grouped, isliye halka)
    sessions = [
        SessionRow(area=area(row["topic_id"], row["subject_id"]), last_day=row["last_day"])
        for row in StudySession.objects.filter(owner=user, minutes__isnull=False)
        .order_by()
        .values("topic_id", "subject_id")
        .annotate(last_day=Max("studied_on"))
    ]

    def unlinked(rows) -> int:
        return sum(1 for row in rows if row.area is None)

    coverage = {
        "quiz_attempts": len(quizzes),
        "quiz_unlinked": unlinked(quizzes),
        "flashcards": len(cards),
        "flashcards_unlinked": unlinked(cards),
        "card_reviews": len(reviews),
        "interview_questions": len(interview),
        "interview_unlinked": unlinked(interview),
        "notes": len(notes),
        "notes_unlinked": unlinked(notes),
        "invalid_rows": invalid,
    }
    return PreparedData(
        now=now, today=today, subjects=subjects, topics=topics, quizzes=quizzes, cards=cards, reviews=reviews,
        interview=interview, practices=practices, notes=notes, sessions=sessions, coverage=coverage,
    )