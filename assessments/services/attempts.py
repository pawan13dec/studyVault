"""Quiz attempt ka poora business logic: start, save, submit, grade, timer."""
import random
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import AttemptAnswer, Question, QuizAttempt

GRACE_SECONDS = 10  # network delay ke liye: deadline ke itne second baad tak ke answers maan lete hain
Status = QuizAttempt.Status
QType = Question.Type


class QuizNotReady(Exception):
    """Quiz abhi start nahi ho sakta (jaise koi question nahi)."""


# --------------------------------------------------------------------------- Grading
def normalize_answer(text: str) -> str:
    """Short answer match: extra spaces hatao aur capital/small ignore karo."""
    return " ".join((text or "").split()).casefold()


def is_answer_correct(answer) -> bool:
    """All-or-nothing. Snapshot se check hota hai (live question se nahi)."""
    snapshot = answer.options_snapshot
    if answer.question_type == QType.SHORT:
        given = normalize_answer(answer.text_answer)
        accepted = {normalize_answer(option["text"]) for option in snapshot if option["is_correct"]}
        return bool(given) and given in accepted
    correct_ids = {option["id"] for option in snapshot if option["is_correct"]}
    selected = set(answer.selected_option_ids)
    return bool(selected) and selected == correct_ids


def grade_attempt(attempt, *, auto_submitted=False, now=None):
    now = now or timezone.now()
    answers = list(attempt.answers.all())
    correct = wrong = unanswered = earned = possible = 0
    for answer in answers:
        possible += answer.points
        if not answer.is_answered:
            answer.is_correct, answer.points_awarded = False, 0
            unanswered += 1
        elif is_answer_correct(answer):
            answer.is_correct, answer.points_awarded = True, answer.points
            correct += 1
            earned += answer.points
        else:
            answer.is_correct, answer.points_awarded = False, 0
            wrong += 1
    AttemptAnswer.objects.bulk_update(answers, ["is_correct", "points_awarded"])

    percent = (Decimal(earned) * 100 / Decimal(possible)).quantize(Decimal("0.01")) if possible else Decimal("0.00")
    attempt.status = Status.SUBMITTED
    attempt.submitted_at = now
    attempt.auto_submitted = auto_submitted
    attempt.total_questions = len(answers)
    attempt.correct_count, attempt.wrong_count, attempt.unanswered_count = correct, wrong, unanswered
    attempt.points_earned, attempt.points_possible = earned, possible
    attempt.score_percent = percent
    attempt.passed = percent >= attempt.passing_score_percent
    attempt.save()
    return attempt


# --------------------------------------------------------------------------- Saving answers
def apply_answers(attempt, data) -> None:
    """Browser se aaye answers save karo. Field naam `q_<answer id>` hai: answer id sirf isi attempt ki
    hoti hai, aur option ids snapshot ke against validate hote hain (kuch bhi bahar ka ignore)."""
    answers = list(attempt.answers.all())
    for answer in answers:
        key = f"q_{answer.pk}"
        if answer.question_type == QType.SHORT:
            answer.text_answer = (data.get(key) or "").strip()[:255]
            answer.selected_option_ids = []
        else:
            valid_ids = {option["id"] for option in answer.options_snapshot}
            selected: list[int] = []
            for raw in data.getlist(key):
                if raw.isdigit() and int(raw) in valid_ids and int(raw) not in selected:
                    selected.append(int(raw))
            if answer.question_type != QType.MULTIPLE:
                selected = selected[:1]
            answer.selected_option_ids = selected
        answer.marked_for_review = f"review_{answer.pk}" in data
    AttemptAnswer.objects.bulk_update(answers, ["text_answer", "selected_option_ids", "marked_for_review"])


def _finish(attempt, data, now):
    expired = attempt.is_expired(now)
    within_grace = attempt.expires_at is None or now <= attempt.expires_at + timedelta(seconds=GRACE_SECONDS)
    if data is not None and within_grace:
        apply_answers(attempt, data)
    return grade_attempt(attempt, auto_submitted=expired, now=now)


def submit_attempt(attempt, data=None):
    """Attempt submit + grade. Do baar call karne par dobara grade nahi hota."""
    with transaction.atomic():
        locked = QuizAttempt.objects.select_for_update().get(pk=attempt.pk)
        if locked.status == Status.SUBMITTED:
            return locked
        return _finish(locked, data, timezone.now())


def save_progress(attempt, data) -> bool:
    """True = save hua; False = attempt ab khatam hai (submitted ya time up)."""
    with transaction.atomic():
        locked = QuizAttempt.objects.select_for_update().get(pk=attempt.pk)
        if locked.status != Status.IN_PROGRESS:
            return False
        now = timezone.now()
        if locked.is_expired(now):
            _finish(locked, data, now)
            return False
        apply_answers(locked, data)
        return True


def finalize_if_expired(attempt) -> bool:
    if attempt.status != Status.IN_PROGRESS or not attempt.is_expired():
        return False
    submit_attempt(attempt, None)
    return True


# --------------------------------------------------------------------------- Starting
def _active_attempt(quiz, user):
    return QuizAttempt.objects.filter(owner=user, quiz=quiz, status=Status.IN_PROGRESS).first()


def _pick_questions(quiz, questions):
    limit = quiz.questions_per_attempt
    if limit and limit < len(questions):
        chosen = random.sample(questions, limit)
        if not quiz.shuffle_questions:
            chosen.sort(key=lambda question: (question.order, question.pk))
        return chosen
    chosen = list(questions)
    if quiz.shuffle_questions:
        random.shuffle(chosen)
    return chosen


def _snapshot_options(question, shuffle_options):
    options = [
        {"id": option.pk, "text": option.text, "is_correct": option.is_correct}
        for option in question.options.all()
    ]
    if shuffle_options and question.question_type in {QType.SINGLE, QType.MULTIPLE}:
        random.shuffle(options)
    return options


def start_attempt(quiz, user):
    """Naya attempt banao (ya chal rahe attempt par wapas bhejo)."""
    existing = _active_attempt(quiz, user)
    if existing:
        if not existing.is_expired():
            return existing
        submit_attempt(existing, None)  # purana time khatam: use grade karke naya shuru karo

    questions = list(quiz.questions.prefetch_related("options").order_by("order", "id"))
    if not questions:
        raise QuizNotReady("This quiz has no questions yet.")
    chosen = _pick_questions(quiz, questions)

    now = timezone.now()
    expires_at = now + timedelta(minutes=quiz.time_limit_minutes) if quiz.time_limit_minutes else None
    try:
        with transaction.atomic():
            attempt = QuizAttempt.objects.create(
                owner=user,
                quiz=quiz,
                quiz_title=quiz.title,
                subject=quiz.subject,
                topic=quiz.topic,
                passing_score_percent=quiz.passing_score_percent,
                started_at=now,
                expires_at=expires_at,
                total_questions=len(chosen),
            )
            AttemptAnswer.objects.bulk_create(
                [
                    AttemptAnswer(
                        owner=user,
                        attempt=attempt,
                        question=question,
                        position=position,
                        question_type=question.question_type,
                        question_text=question.text,
                        explanation=question.explanation,
                        points=question.points,
                        options_snapshot=_snapshot_options(question, quiz.shuffle_options),
                    )
                    for position, question in enumerate(chosen, start=1)
                ]
            )
    except IntegrityError:
        # Do tabs ek saath start dabayein to dusra wala yahan aata hai: chal rahe attempt par bhej do.
        existing = _active_attempt(quiz, user)
        if existing:
            return existing
        raise
    return attempt