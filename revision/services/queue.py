"""Aaj ki revision queue: due cards pehle, phir roz ke limit tak naye cards."""
from django.db.models import Q

from ..models import Flashcard, ReviewRecord


def state_q(state: str, today, config) -> Q:
    """Card ke state ke hisaab se filter (list, counts aur stats sab yahi use karte hain)."""
    active = Q(is_suspended=False)
    if state == "due":
        return active & Q(review_count__gt=0, due_date__lte=today)
    if state == "new":
        return active & Q(review_count=0)
    if state == "learning":
        return active & Q(review_count__gt=0, interval_days__lt=config.mastery_interval_days)
    if state == "mastered":
        return active & Q(review_count__gt=0, interval_days__gte=config.mastery_interval_days)
    if state == "suspended":
        return Q(is_suspended=True)
    return Q()  # "all"


def introduced_today(user, today) -> int:
    return ReviewRecord.objects.filter(owner=user, was_new=True, reviewed_at__date=today).count()


def new_cards_left(user, today, config) -> int:
    return max(0, config.new_cards_per_day - introduced_today(user, today))


def _scoped(user, subject_id):
    queryset = Flashcard.objects.filter(owner=user)
    return queryset.filter(subject_id=subject_id) if subject_id else queryset


def due_qs(user, today, config, subject_id=None):
    return _scoped(user, subject_id).filter(state_q("due", today, config))


def new_qs(user, today, config, subject_id=None):
    return _scoped(user, subject_id).filter(state_q("new", today, config))


def next_card(user, *, today, config, subject_id=None):
    """Sabse purana due card; agar koi nahi to naya card (agar aaj ka limit baaki ho)."""
    card = due_qs(user, today, config, subject_id).order_by("due_date", "pk").first()
    if card is not None:
        return card
    if new_cards_left(user, today, config) > 0:
        return new_qs(user, today, config, subject_id).order_by("created_at", "pk").first()
    return None


def queue_counts(user, *, today, config, subject_id=None) -> dict:
    due = due_qs(user, today, config, subject_id).count()
    new_available = min(new_qs(user, today, config, subject_id).count(), new_cards_left(user, today, config))
    return {"due": due, "new_available": new_available, "total": due + new_available}