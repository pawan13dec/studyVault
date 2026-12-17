from datetime import date, timedelta

from django.test import SimpleTestCase, TestCase

from guidance.models import MLRecommendation
from guidance.services.study_plan import (
    GROUP_FLASH,
    GROUP_REVISE,
    GROUP_TASK,
    PlanItem,
    apply_plan,
    build_plan,
    schedule,
)
from guidance.tests.helpers import WorldMixin
from learning.models import Topic
from planner.models import StudyTask
from revision.models import Flashcard

TODAY = date(2026, 12, 14)


def item(title, minutes, group=GROUP_REVISE, **extra):
    return PlanItem(kind="revise", title=title, minutes=minutes, group=group, **extra)


def titles(day):
    return [entry.title for entry in day.items]


class SchedulerTests(SimpleTestCase):
    def run_schedule(self, items, capacity=60, days=7):
        return schedule(items, TODAY, capacity, days)

    def test_items_fill_days_in_order_up_to_capacity(self):
        days, unscheduled = self.run_schedule([item("C", 30), item("A", 30), item("B", 30)])
        self.assertEqual((titles(days[0]), titles(days[1]), unscheduled), (["A", "B"], ["C"], []))

    def test_higher_weight_goes_first(self):
        days, _ = self.run_schedule([item("X", 40, weight=40), item("Y", 40, weight=80)])
        self.assertEqual((titles(days[0]), titles(days[1])), (["Y"], ["X"]))

    def test_an_oversized_item_gets_a_day_to_itself(self):
        days, _ = self.run_schedule([item("Big", 90), item("Small", 30)])
        self.assertEqual((titles(days[0]), titles(days[1])), (["Big"], ["Small"]))
        self.assertTrue(days[0].over_capacity)

    def test_tasks_are_placed_before_their_deadline(self):
        t1 = item("T1", 40, GROUP_TASK, due=date(2026, 12, 14))
        t2 = item("T2", 40, GROUP_TASK, due=date(2026, 12, 16))
        days, _ = self.run_schedule([t2, t1])
        self.assertEqual((titles(days[0]), titles(days[1])), (["T1"], ["T2"]))

    def test_a_task_that_cannot_fit_before_its_deadline_overflows_its_due_day(self):
        days, _ = self.run_schedule(
            [item("T1", 40, GROUP_TASK, due=TODAY), item("T2", 40, GROUP_TASK, due=TODAY)]
        )
        self.assertEqual(titles(days[0]), ["T1", "T2"])
        self.assertTrue(days[0].over_capacity)

    def test_overdue_tasks_go_to_today(self):
        days, _ = self.run_schedule([item("Late", 20, GROUP_TASK, due=date(2026, 12, 10))])
        self.assertEqual(titles(days[0]), ["Late"])

    def test_deadline_tasks_are_scheduled_before_flexible_items(self):
        days, _ = self.run_schedule([item("Study", 60), item("Task", 30, GROUP_TASK, due=date(2026, 12, 16))])
        self.assertEqual((titles(days[0]), titles(days[1])), (["Task"], ["Study"]))

    def test_pinned_items_stay_on_their_day_and_reduce_room(self):
        flash = item("Cards", 10, GROUP_FLASH, pin=TODAY)
        days, _ = self.run_schedule([item("A", 30), item("B", 30), flash])
        self.assertEqual((titles(days[0]), titles(days[1])), (["Cards", "A"], ["B"]))

    def test_a_pin_outside_the_week_is_unscheduled(self):
        _, unscheduled = self.run_schedule([item("Late cards", 10, GROUP_FLASH, pin=date(2027, 1, 1))])
        self.assertEqual([entry.title for entry in unscheduled], ["Late cards"])

    def test_items_that_do_not_fit_the_week_are_reported(self):
        days, unscheduled = self.run_schedule([item("A", 30), item("B", 30)], capacity=30, days=1)
        self.assertEqual((titles(days[0]), [entry.title for entry in unscheduled]), (["A"], ["B"]))

    def test_scheduling_is_deterministic(self):
        items = [item("B", 20, weight=5), item("A", 20, weight=5), item("C", 50, weight=9)]
        first = [titles(day) for day in self.run_schedule(items)[0]]
        second = [titles(day) for day in self.run_schedule(list(reversed(items)))[0]]
        self.assertEqual(first, second)


class BuildPlanTests(WorldMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.profile = self.alice.profile
        self.profile.daily_study_goal_minutes = 60
        self.profile.save()

    def make_task(self, title, owner=None, **extra):
        return StudyTask.objects.create(owner=owner or self.alice, title=title, **extra)

    def make_weak_rec(self):
        return MLRecommendation.objects.create(
            owner=self.alice, kind="weak_topic", area_key=f"topic:{self.topic.pk}", area_kind="topic",
            area_name="Models", subject_name="Python", topic=self.topic, subject=self.python, score=70.0,
            confidence="high", reasons=["Recent quiz average is 40%"], algorithm_version="rules-1",
        )

    def seed(self):
        today = self.today
        self.make_task("Overdue task", due_date=today - timedelta(days=1), estimated_minutes=30)
        self.make_task("Soon task", due_date=today + timedelta(days=3), estimated_minutes=45)
        self.make_task("Far task", due_date=today + timedelta(days=20), estimated_minutes=10)
        self.make_task("No date task", estimated_minutes=10)
        self.make_task("Done task", due_date=today, status="done")
        self.make_task("Bob task", owner=self.bob, due_date=today)
        for index in range(10):
            Flashcard.objects.create(owner=self.alice, front=f"Card {index}", back="x", review_count=1,
                                     interval_days=3, due_date=today)
        self.make_weak_rec()

    def test_plan_combines_tasks_flashcards_and_weak_areas(self):
        self.seed()
        plan = build_plan(self.alice, self.today)
        self.assertEqual(plan.capacity, 60)
        self.assertEqual(titles(plan.days[0]), ["Overdue task", "Flashcard revision (10 cards)"])
        self.assertEqual(titles(plan.days[1]), ["Soon task"])
        self.assertEqual(titles(plan.days[2]), ["Review weak area: Models"])
        self.assertEqual(plan.total_minutes, 110)  # 30 + 5 (cards) + 45 + 30
        self.assertEqual(plan.unscheduled, [])
        every_title = [entry.title for day in plan.days for entry in day.items]
        for excluded in ("Far task", "No date task", "Done task", "Bob task"):
            self.assertNotIn(excluded, every_title)

    def test_plan_for_an_empty_account(self):
        plan = build_plan(self.bob, self.today)
        self.assertEqual((plan.total_minutes, plan.unscheduled, len(plan.days)), (0, [], 7))

    def test_capacity_comes_from_the_profile_and_is_clamped(self):
        for goal, expected in ((5, 15), (90, 90), (1000, 600)):
            self.profile.daily_study_goal_minutes = goal
            self.profile.save()
            self.assertEqual(build_plan(self.alice, self.today).capacity, expected)

    def test_next_topic_is_suggested_for_a_started_course(self):
        Topic.objects.filter(pk=self.topic.pk).update(is_completed=True, completed_at=self.now, order=1)
        second = Topic.objects.create(owner=self.alice, course=self.course, title="Views", order=2)
        plan = build_plan(self.alice, self.today)
        [entry] = [entry for day in plan.days for entry in day.items]
        self.assertEqual((entry.kind, entry.title, entry.topic_id), ("next_topic", "Learn next: Views", second.pk))

    def test_apply_creates_tasks_only_for_new_suggestions_and_never_duplicates(self):
        self.seed()
        plan = build_plan(self.alice, self.today)
        before = StudyTask.objects.filter(owner=self.alice).count()
        self.assertEqual(apply_plan(self.alice, plan), 1)  # sirf weak-area item (tasks/flashcards nahi)
        task = StudyTask.objects.get(owner=self.alice, title="Review weak area: Models")
        self.assertEqual(
            (task.due_date, task.estimated_minutes, task.priority, task.subject, task.topic),
            (self.today + timedelta(days=2), 30, StudyTask.Priority.HIGH, self.python, self.topic),
        )
        self.assertTrue(task.notes.startswith("Suggested plan: "))
        self.assertEqual(StudyTask.objects.filter(owner=self.alice).count(), before + 1)
        self.assertEqual(apply_plan(self.alice, build_plan(self.alice, self.today)), 0)  # dobara: kuch nahi
        self.assertFalse(StudyTask.objects.filter(owner=self.bob, title__startswith="Review").exists())

    def test_applied_next_topic_task_links_topic_course_and_subject(self):
        Topic.objects.filter(pk=self.topic.pk).update(is_completed=True, completed_at=self.now, order=1)
        second = Topic.objects.create(owner=self.alice, course=self.course, title="Views", order=2)
        apply_plan(self.alice, build_plan(self.alice, self.today))
        task = StudyTask.objects.get(owner=self.alice, title="Learn next: Views")
        self.assertEqual((task.topic, task.course, task.subject, task.priority), (second, self.course, self.python, 2))