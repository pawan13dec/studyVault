"""Practice mode ka logic: agla question chunna aur self-rating record karna."""
from django.db import transaction
from django.db.models import Case, F, IntegerField, Value, When
from django.db.models.functions import Random
from django.utils import timezone

from ..models import InterviewQuestion, PracticeRecord
from .answers import set_answer

Status = InterviewQuestion.Status
PRACTICE_RESULTS = {"mastered", "learning", "needs_revision"}


def candidates(user, *, category="", difficulty="", include_mastered=False):
    queryset = InterviewQuestion.objects.filter(owner=user)
    if category:
        queryset = queryset.filter(category=category)
    if difficulty:
        queryset = queryset.filter(difficulty=difficulty)
    if not include_mastered:
        queryset = queryset.exclude(status=Status.MASTERED)
    return queryset


def pick_next_question(
    user, *, category="", difficulty="", include_mastered=False, question_pk=None, exclude_pk=None
):
    """Agla question chuno.

    Order: Needs revision -> New -> Learning -> Mastered (agar include kiya).
    Har group mein sabse pehle jo sabse purane time par practice hua (ya kabhi nahi hua), baaki random.
    `exclude_pk`: abhi practice kiya hua question turant wapas na aaye (agar koi aur option hai).
    """
    if question_pk is not None:
        chosen = InterviewQuestion.objects.filter(owner=user, pk=question_pk).first()
        if chosen:
            return chosen

    ordered = (
        candidates(user, category=category, difficulty=difficulty, include_mastered=include_mastered)
        .annotate(
            priority=Case(
                When(status=Status.NEEDS_REVISION, then=Value(0)),
                When(status=Status.NEW, then=Value(1)),
                When(status=Status.LEARNING, then=Value(2)),
                default=Value(3),
                output_field=IntegerField(),
            )
        )
        .order_by("priority", F("last_practiced_at").asc(nulls_first=True), Random())
    )
    if exclude_pk is not None:
        picked = ordered.exclude(pk=exclude_pk).first()
        if picked:
            return picked
    return ordered.first()


@transaction.atomic
def record_practice(question, result, answer_text=None, now=None):
    """Self-rating save karo, question ka status badlo, aur (agar diya ho) answer save karo.

    answer_text=None -> answer ko chhedo mat. answer_text="" -> answer hata do.
    """
    if result not in PRACTICE_RESULTS:
        raise ValueError(f"Invalid practice result: {result!r}")
    now = now or timezone.now()
    record = PracticeRecord.objects.create(
        owner_id=question.owner_id, question=question, result=result, practiced_at=now
    )
    InterviewQuestion.objects.filter(pk=question.pk).update(
        status=result,
        practice_count=F("practice_count") + 1,
        last_practiced_at=now,
        updated_at=now,  # update() mein auto_now khud nahi chalta
    )
    if answer_text is not None:
        set_answer(question, answer_text)
    return record


def practiced_today_count(user) -> int:
    return PracticeRecord.objects.filter(owner=user, practiced_at__date=timezone.localdate()).count()