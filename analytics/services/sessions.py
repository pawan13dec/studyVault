from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import MAX_SESSION_MINUTES, StudySession

Source = StudySession.Source


def running_session(user):
    return StudySession.objects.filter(owner=user, minutes__isnull=True).select_related("subject").first()


def start_timer(user, *, subject=None, note="", now=None):
    """Timer shuru karo. (session, naya_bana?) return karta hai; chal raha ho to wahi wapas."""
    if subject is not None and subject.owner_id != user.pk:
        raise ValueError("Subject does not belong to this user.")
    existing = running_session(user)
    if existing is not None:
        return existing, False
    now = now or timezone.now()
    try:
        with transaction.atomic():
            session = StudySession.objects.create(
                owner=user,
                source=Source.TIMER,
                started_at=now,
                studied_on=timezone.localdate(now),
                subject=subject,
                note=(note or "")[:200],
            )
    except IntegrityError:  # do tabs ek saath start dabe: dusra wala bana chuka hai
        return running_session(user), False
    return session, True


@transaction.atomic
def stop_timer(session, now=None):
    """Timer roko aur minutes save karo. (session, capped?) return karta hai.
    Kam se kam 1 minute; 12 ghante se zyada chala ho to 12 ghante (capped=True)."""
    locked = StudySession.objects.select_for_update().get(pk=session.pk)
    if locked.minutes is not None:  # pehle hi ruk chuka
        return locked, False
    now = now or timezone.now()
    elapsed_minutes = max(1, round((now - locked.started_at).total_seconds() / 60))
    capped = elapsed_minutes > MAX_SESSION_MINUTES
    locked.minutes = min(elapsed_minutes, MAX_SESSION_MINUTES)
    locked.studied_on = timezone.localdate(locked.started_at)  # start wali date par
    locked.save(update_fields=["minutes", "studied_on", "updated_at"])
    return locked, capped