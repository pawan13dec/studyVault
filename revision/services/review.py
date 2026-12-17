from django.db import transaction
from django.utils import timezone

from ..models import Flashcard, ReviewRecord
from .scheduler import CardState, get_config, schedule


@transaction.atomic
def review_card(card, rating, *, today=None, now=None, expected_review_count=None, config=None):
    """Rating save karo: scheduler chalao, card update karo, ReviewRecord banao.

    expected_review_count: form khulte waqt card ka review_count. Agar tab se card dobara rate ho chuka
    (double click ya doosra tab) to None return hota hai aur kuch nahi badalta.
    """
    if rating not in ReviewRecord.Rating.values:
        raise ValueError(f"Invalid rating: {rating!r}")
    config = config or get_config()
    locked = Flashcard.objects.select_for_update().get(pk=card.pk)
    if expected_review_count is not None and locked.review_count != expected_review_count:
        return None

    now = now or timezone.now()
    today = today or timezone.localdate(now)
    before = CardState(locked.interval_days, locked.ease, locked.repetitions, locked.lapses)
    result = schedule(before, rating, today, config)
    was_new = locked.review_count == 0

    locked.interval_days = result.state.interval_days
    locked.ease = result.state.ease
    locked.repetitions = result.state.repetitions
    locked.lapses = result.state.lapses
    locked.due_date = result.due_date
    locked.review_count += 1
    locked.last_reviewed_at = now
    locked.save(
        update_fields=[
            "interval_days", "ease", "repetitions", "lapses", "due_date",
            "review_count", "last_reviewed_at", "updated_at",
        ]
    )
    return ReviewRecord.objects.create(
        owner_id=locked.owner_id,
        card=locked,
        rating=rating,
        reviewed_at=now,
        was_new=was_new,
        interval_before=before.interval_days,
        interval_after=result.state.interval_days,
        ease_after=result.state.ease,
        due_after=result.due_date,
    )


def preview_intervals(card, today=None, config=None) -> list[dict]:
    """Rating buttons ke liye: har rating par agla review kitne din baad aayega."""
    config = config or get_config()
    today = today or timezone.localdate()
    state = CardState(card.interval_days, card.ease, card.repetitions, card.lapses)
    colors = {"difficult": "danger", "medium": "warning", "easy": "success"}
    return [
        {
            "rating": rating,
            "label": label,
            "color": colors[rating],
            "days": schedule(state, rating, today, config).state.interval_days,
        }
        for rating, label in ReviewRecord.Rating.choices
    ]