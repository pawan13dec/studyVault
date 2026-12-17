"""Har learning area ke liye features (numbers) banana."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from .config import DEFAULT_CONFIG, GuidanceConfig


@dataclass
class AreaFeatures:
    key: tuple
    kind: str  # "topic" / "subject"
    id: int
    name: str
    subject_name: str = ""
    subject_id: int | None = None

    # quizzes
    quiz_attempts: int = 0
    quiz_fails: int = 0
    quiz_recent_avg: float | None = None
    quiz_wrong_answers: int = 0
    quiz_answered: int = 0
    # flashcards
    card_count: int = 0
    cards_reviewed: int = 0
    card_lapses: int = 0
    card_overdue: int = 0
    card_reviews_recent: int = 0
    card_difficult_recent: int = 0
    # interview
    iq_count: int = 0
    iq_needs_revision: int = 0
    iq_practices_recent: int = 0
    # notes
    note_count: int = 0
    note_needs_revision: int = 0
    # activity
    last_activity: date | None = None
    anchor_date: date | None = None  # kabhi activity na ho to topic/subject banne ki date
    is_completed: bool = False

    evidence_points: int = 0
    has_performance_evidence: bool = False

    @property
    def quiz_fail_rate(self) -> float | None:
        return self.quiz_fails / self.quiz_attempts if self.quiz_attempts else None

    @property
    def quiz_wrong_rate(self) -> float | None:
        return self.quiz_wrong_answers / self.quiz_answered if self.quiz_answered else None

    @property
    def card_difficult_share(self) -> float | None:
        return self.card_difficult_recent / self.card_reviews_recent if self.card_reviews_recent else None

    @property
    def card_lapses_per_card(self) -> float | None:
        return self.card_lapses / self.cards_reviewed if self.cards_reviewed else None

    @property
    def iq_needs_revision_share(self) -> float | None:
        return self.iq_needs_revision / self.iq_count if self.iq_count else None

    @property
    def note_needs_revision_share(self) -> float | None:
        return self.note_needs_revision / self.note_count if self.note_count else None


def build_features(data, config: GuidanceConfig = DEFAULT_CONFIG) -> dict:
    """{area_key: AreaFeatures}. Sirf wahi areas jinke saath kuch juda hai."""
    areas: dict = {}

    def get(key) -> AreaFeatures:
        if key not in areas:
            kind, identifier = key
            if kind == "topic":
                info = data.topics[identifier]
                areas[key] = AreaFeatures(
                    key=key, kind="topic", id=identifier, name=info.title, subject_name=info.subject_name,
                    subject_id=info.subject_id, anchor_date=info.created, last_activity=info.completed_on,
                    is_completed=info.completed_on is not None,
                )
            else:
                info = data.subjects[identifier]
                areas[key] = AreaFeatures(
                    key=key, kind="subject", id=identifier, name=info.name, subject_name=info.name,
                    subject_id=identifier, anchor_date=info.created,
                )
        return areas[key]

    def touch(features: AreaFeatures, day) -> None:
        if day is not None and (features.last_activity is None or day > features.last_activity):
            features.last_activity = day

    # --- Quizzes
    grouped = defaultdict(list)
    for row in data.quizzes:
        if row.area is not None:
            grouped[row.area].append(row)
    for key, rows in grouped.items():
        features = get(key)
        recent = [row.score for row in rows][-config.recent_quiz_count:]
        features.quiz_attempts = len(rows)
        features.quiz_fails = sum(1 for row in rows if not row.passed)
        features.quiz_recent_avg = sum(recent) / len(recent)
        features.quiz_wrong_answers = sum(row.wrong for row in rows)
        features.quiz_answered = sum(row.correct + row.wrong for row in rows)
        touch(features, max(row.day for row in rows))

    # --- Flashcards
    for card in data.cards:
        if card.area is None:
            continue
        features = get(card.area)
        features.card_count += 1
        if card.review_count > 0:
            features.cards_reviewed += 1
            features.card_lapses += card.lapses
            if card.due_date <= data.today:
                features.card_overdue += 1
            touch(features, card.last_reviewed)
    for review in data.reviews:
        if review.area is None:
            continue
        features = get(review.area)
        features.card_reviews_recent += 1
        if review.rating == "difficult":
            features.card_difficult_recent += 1

    # --- Interview
    for question in data.interview:
        if question.area is None:
            continue
        features = get(question.area)
        features.iq_count += 1
        if question.needs_revision:
            features.iq_needs_revision += 1
        touch(features, question.last_practiced)
    for practice in data.practices:
        if practice.area is not None:
            get(practice.area).iq_practices_recent += 1

    # --- Notes
    for note in data.notes:
        if note.area is None:
            continue
        features = get(note.area)
        features.note_count += 1
        if note.needs_revision:
            features.note_needs_revision += 1

    # --- Study sessions
    for session in data.sessions:
        if session.area is not None:
            touch(get(session.area), session.last_day)

    for features in areas.values():
        features.evidence_points = (
            2 * features.quiz_attempts
            + features.card_reviews_recent
            + features.iq_practices_recent
            + features.iq_needs_revision
            + features.note_needs_revision
        )
        features.has_performance_evidence = (
            features.quiz_attempts > 0
            or features.card_reviews_recent >= config.min_card_reviews
            or features.iq_practices_recent > 0
        )
    return areas