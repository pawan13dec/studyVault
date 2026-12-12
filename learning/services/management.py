import logging

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from learning.models import Topic

logger = logging.getLogger(__name__)


def next_topic_order(course) -> int:
    highest = Topic.objects.filter(course=course).aggregate(highest=Max("order"))["highest"]
    return (highest or 0) + 1


def toggle_topic_completion(topic: Topic) -> Topic:
    topic.is_completed = not topic.is_completed
    topic.completed_at = timezone.now() if topic.is_completed else None
    # auto_now field ko update karne ke liye "updated_at" update_fields mein dena padta hai.
    topic.save(update_fields=["is_completed", "completed_at", "updated_at"])
    return topic


@transaction.atomic
def move_topic(topic: Topic, direction: str) -> bool:
    """Topic ko ek position up/down karta hai. True = move hua, False = pehle se edge par.

    Poori list ko 1..N dobara number karte hain, isse purane gaps/duplicates bhi theek ho jate hain.
    """
    siblings = list(
        Topic.objects.select_for_update().filter(course=topic.course).order_by("order", "id")
    )
    index = next(i for i, item in enumerate(siblings) if item.pk == topic.pk)
    target = index - 1 if direction == "up" else index + 1
    if not 0 <= target < len(siblings):
        return False

    siblings[index], siblings[target] = siblings[target], siblings[index]
    changed = []
    for position, item in enumerate(siblings, start=1):
        if item.order != position:
            item.order = position
            changed.append(item)
    Topic.objects.bulk_update(changed, ["order"])
    return True


def _delete_files(field_files) -> None:
    """Database se delete hone ke baad disk se cover images bhi hatao (orphan files nahi)."""
    for field_file in field_files:
        if field_file:
            try:
                field_file.delete(save=False)
            except OSError:
                logger.warning("Could not delete file %s", field_file.name)


def delete_subject(subject) -> None:
    covers = [subject.cover_image] + [course.cover_image for course in subject.courses.all()]
    with transaction.atomic():
        subject.delete()  # CASCADE: courses aur topics bhi delete
    _delete_files(covers)


def delete_course(course) -> None:
    cover = course.cover_image
    with transaction.atomic():
        course.delete()
    _delete_files([cover])