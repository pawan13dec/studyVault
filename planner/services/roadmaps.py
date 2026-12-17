import re

from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q
from django.utils import timezone

from learning.services.progress import percent

from ..models import RoadmapStep, StudyTask

Status = StudyTask.Status

# "1. Basics", "2) OOP", "- item", "* item" ke shuru ka number/bullet hatao.
# "2026 plan" ya "3D modelling" jaise titles ko nahi chhedta (number ke baad . ya ) aur space chahiye).
_STEP_PREFIX = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


def parse_step_lines(raw: str) -> list[str]:
    titles = []
    for line in (raw or "").splitlines():
        title = _STEP_PREFIX.sub("", line, count=1).strip()
        if title:
            titles.append(title)
    return titles


def annotate_roadmap_progress(queryset):
    return queryset.annotate(
        step_count=Count("steps"),
        done_step_count=Count("steps", filter=Q(steps__is_completed=True)),
    )


def attach_step_percent(roadmaps) -> list:
    items = list(roadmaps)
    for roadmap in items:
        roadmap.progress_percent = percent(roadmap.done_step_count, roadmap.step_count)
    return items


def add_steps(roadmap, titles: list[str]) -> int:
    """Steps list ke end mein jodo (order automatic)."""
    if not titles:
        return 0
    highest = RoadmapStep.objects.filter(roadmap=roadmap).aggregate(highest=Max("order"))["highest"] or 0
    RoadmapStep.objects.bulk_create(
        [
            RoadmapStep(owner_id=roadmap.owner_id, roadmap=roadmap, title=title, order=highest + position)
            for position, title in enumerate(titles, start=1)
        ]
    )
    return len(titles)


def toggle_step(step):
    step.is_completed = not step.is_completed
    step.completed_at = timezone.now() if step.is_completed else None
    step.save(update_fields=["is_completed", "completed_at", "updated_at"])
    return step


@transaction.atomic
def move_step(step, direction: str) -> bool:
    """Step ko ek position up/down. Poori list 1..N dobara number hoti hai (gaps/duplicates theek)."""
    siblings = list(
        RoadmapStep.objects.select_for_update().filter(roadmap_id=step.roadmap_id).order_by("order", "id")
    )
    index = next(i for i, item in enumerate(siblings) if item.pk == step.pk)
    target = index - 1 if direction == "up" else index + 1
    if not 0 <= target < len(siblings):
        return False
    siblings[index], siblings[target] = siblings[target], siblings[index]
    changed = []
    for position, item in enumerate(siblings, start=1):
        if item.order != position:
            item.order = position
            changed.append(item)
    RoadmapStep.objects.bulk_update(changed, ["order"])
    return True


def create_task_from_step(step):
    """Step ka task banao ((task, naya_bana?) return). Ek step ka ek hi task."""
    existing = getattr(step, "task", None)
    if existing is not None:
        return existing, False
    roadmap = step.roadmap
    try:
        with transaction.atomic():
            task = StudyTask.objects.create(
                owner_id=step.owner_id,
                title=step.title[:200],
                notes=step.notes,
                due_date=step.target_date,
                subject=roadmap.subject,
                roadmap_step=step,
                status=Status.DONE if step.is_completed else Status.TODO,
            )
    except IntegrityError:  # do tabs ek saath dabe: dusra wala bana chuka hai
        return StudyTask.objects.get(roadmap_step=step), False
    return task, True