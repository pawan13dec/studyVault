from django.db import transaction

from resources.services.notes import set_object_tags

from ..models import Flashcard


def normalize_text(text: str) -> str:
    return " ".join((text or "").split()).casefold()


@transaction.atomic
def create_cards(owner, pairs, *, subject=None, tag_names=()):
    """[(front, back), ...] se cards banao. Duplicate sawaal (already hai ya batch mein repeat) skip hote hain.
    (bani, skip) return karta hai."""
    if subject is not None and subject.owner_id != owner.pk:
        raise ValueError("Subject does not belong to this user.")
    existing = {normalize_text(front) for front in Flashcard.objects.filter(owner=owner).values_list("front", flat=True)}
    created = skipped = 0
    for front, back in pairs:
        key = normalize_text(front)
        if key in existing:
            skipped += 1
            continue
        existing.add(key)
        card = Flashcard.objects.create(owner=owner, front=front, back=back, subject=subject)
        if tag_names:
            set_object_tags(card, list(tag_names))
        created += 1
    return created, skipped