"""Agle 7 din ka suggested study plan. Rules (neeche scheduler mein) simple aur deterministic hain."""
import math
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from learning.models import Subject, Topic
from planner.models import StudyTask
from revision.services import stats as revision_stats

from ..models import MLRecommendation
from .ml_config import DEFAULT_ML, MLConfig
from .next_steps import next_topics

GROUP_TASK, GROUP_FLASH, GROUP_WEAK, GROUP_REVISE, GROUP_NEXT = range(5)


@dataclass
class PlanItem:
    kind: str  # task / flashcards / weak / revise / next_topic
    title: str
    minutes: int
    group: int
    due: date | None = None
    pin: date | None = None       # is din par hi rakhna hai
    weight: float = 0.0           # zyada weight pehle
    reason: str = ""
    link: str = ""
    task_id: int | None = None
    subject_id: int | None = None
    topic_id: int | None = None
    high_priority: bool = False
    creates_task: bool = True     # "Add to planner" par task banega?


@dataclass
class PlannedDay:
    date: date
    capacity: int
    items: list = field(default_factory=list)

    @property
    def used(self) -> int:
        return sum(item.minutes for item in self.items)

    @property
    def over_capacity(self) -> bool:
        return self.used > self.capacity


@dataclass
class Plan:
    today: date
    capacity: int
    days: list
    unscheduled: list

    @property
    def total_minutes(self) -> int:
        return sum(day.used for day in self.days)

    @property
    def creatable_count(self) -> int:
        return sum(1 for day in self.days for item in day.items if item.creates_task)


def _fits(day: PlannedDay, minutes: int) -> bool:
    # Khaali din par bada item bhi rakh sakte hain (warna kabhi schedule hi na ho).
    return day.used + minutes <= day.capacity or day.used == 0


def schedule(items: list, today: date, capacity: int, days: int = 7) -> tuple[list, list]:
    """Rules:
    1. Pinned items (flashcards) apne din par, sabse pehle.
    2. Baaki items order: group, due date, zyada weight, title.
    3. Due date wale: deadline tak ka sabse pehla din jisme jagah ho; na ho to due din par (din over-capacity dikhega).
       Overdue items aaj ke din.
    4. Bina deadline wale: poore hafte ka sabse pehla din jisme jagah ho; na ho to unscheduled.
    """
    planned = [PlannedDay(today + timedelta(days=offset), capacity) for offset in range(days)]
    by_date = {day.date: index for index, day in enumerate(planned)}
    unscheduled = []

    pinned = sorted((item for item in items if item.pin is not None), key=lambda item: (item.pin, item.group, item.title))
    rest = sorted(
        (item for item in items if item.pin is None),
        key=lambda item: (item.group, item.due or date.max, -item.weight, item.title),
    )

    for item in pinned:
        index = by_date.get(item.pin)
        if index is None:
            unscheduled.append(item)
        else:
            planned[index].items.append(item)

    for item in rest:
        if item.due is not None:
            limit = min(max(0, (item.due - today).days), days - 1)
            target = next((i for i in range(limit + 1) if _fits(planned[i], item.minutes)), None)
            planned[limit if target is None else target].items.append(item)
        else:
            target = next((i for i in range(days) if _fits(planned[i], item.minutes)), None)
            if target is None:
                unscheduled.append(item)
            else:
                planned[target].items.append(item)

    for day in planned:
        day.items.sort(key=lambda item: (item.group, item.title))  # dikhane ka order
    return planned, unscheduled


# --------------------------------------------------------------------------- Items ikattha karna (sirf user ka data)
def _capacity(user, config: MLConfig) -> int:
    profile = getattr(user, "profile", None)
    goal = getattr(profile, "daily_study_goal_minutes", 60) or 60
    return max(config.min_capacity, min(config.max_capacity, int(goal)))


def _collect(user, today: date, config: MLConfig) -> list:
    items = []
    horizon_end = today + timedelta(days=config.plan_days - 1)

    tasks = (
        StudyTask.objects.filter(owner=user, due_date__isnull=False, due_date__lte=horizon_end)
        .exclude(status=StudyTask.Status.DONE)
        .order_by("due_date", "pk")
    )
    for task in tasks:
        overdue = task.due_date < today
        items.append(
            PlanItem(
                kind="task", title=task.title, minutes=task.estimated_minutes or config.default_task_minutes,
                group=GROUP_TASK, due=task.due_date,
                reason="Overdue" if overdue else f"Due {task.due_date:%d %b}",
                link=reverse("planner:task_update", args=[task.pk]), task_id=task.pk,
                high_priority=overdue or task.priority == StudyTask.Priority.HIGH, creates_task=False,
            )
        )

    forecast = revision_stats.forecast(user, today, config.plan_days)
    new_available = revision_stats.overview(user, today)["new_available"]
    for index, day in enumerate(forecast):
        count = day["count"] + (new_available if index == 0 else 0)
        if count <= 0:
            continue
        minutes = max(config.min_card_block, min(config.max_card_block, math.ceil(count * config.minutes_per_card)))
        items.append(
            PlanItem(
                kind="flashcards", title=f"Flashcard revision ({count} card{'s' if count != 1 else ''})",
                minutes=minutes, group=GROUP_FLASH, pin=day["date"], reason="Cards due for review",
                link=reverse("revision:study"), creates_task=False,
            )
        )

    recommendations = MLRecommendation.objects.filter(owner=user, status=MLRecommendation.Status.ACTIVE).select_related("topic")
    ordered = sorted(recommendations, key=lambda rec: (rec.kind != MLRecommendation.Kind.WEAK_TOPIC, -rec.score))
    seen, taken = set(), 0
    for rec in ordered:
        if rec.area_key in seen or taken >= config.max_area_items:
            continue
        seen.add(rec.area_key)
        taken += 1
        weak = rec.kind == MLRecommendation.Kind.WEAK_TOPIC
        links = rec.action_links()
        items.append(
            PlanItem(
                kind="weak" if weak else "revise",
                title=("Review weak area: " if weak else "Revise: ") + rec.area_name,
                minutes=config.weak_minutes if weak else config.revise_minutes,
                group=GROUP_WEAK if weak else GROUP_REVISE, weight=rec.score,
                reason=rec.reasons[0] if rec.reasons else "", link=links[0][1] if links else "",
                subject_id=rec.subject_id, topic_id=rec.topic_id, high_priority=weak,
            )
        )

    for entry in next_topics(user, limit=config.next_topic_items):
        items.append(
            PlanItem(
                kind="next_topic", title=f"Learn next: {entry['topic'].title}", minutes=config.next_topic_minutes,
                group=GROUP_NEXT, reason=entry["reason"],
                link=reverse("learning:course_detail", args=[entry["course"].pk]),
                subject_id=entry["course"].subject_id, topic_id=entry["topic"].pk,
            )
        )
    return items


def build_plan(user, today: date | None = None, config: MLConfig = DEFAULT_ML) -> Plan:
    today = today or timezone.localdate()
    capacity = _capacity(user, config)
    days, unscheduled = schedule(_collect(user, today, config), today, capacity, config.plan_days)
    return Plan(today=today, capacity=capacity, days=days, unscheduled=unscheduled)


@transaction.atomic
def apply_plan(user, plan: Plan) -> int:
    """Plan ke nayi cheezon ko StudyTask bana do (tasks aur flashcards ke liye nahi). Duplicate nahi banta."""
    created = 0
    for day in plan.days:
        for item in day.items:
            if not item.creates_task:
                continue
            title = item.title[:200]
            if (
                StudyTask.objects.filter(owner=user, title=title, due_date=day.date)
                .exclude(status=StudyTask.Status.DONE)
                .exists()
            ):
                continue
            links = {}
            if item.topic_id:
                info = Topic.objects.filter(owner=user, pk=item.topic_id).values("course_id", "course__subject_id").first()
                if info:
                    links = {"topic_id": item.topic_id, "course_id": info["course_id"], "subject_id": info["course__subject_id"]}
            if not links and item.subject_id and Subject.objects.filter(owner=user, pk=item.subject_id).exists():
                links = {"subject_id": item.subject_id}
            StudyTask.objects.create(
                owner=user,
                title=title,
                notes=f"Suggested plan: {item.reason}"[:2000],
                due_date=day.date,
                estimated_minutes=item.minutes,
                priority=StudyTask.Priority.HIGH if item.high_priority else StudyTask.Priority.MEDIUM,
                **links,
            )
            created += 1
    return created