from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from learning.models import Subject
from planner.models import StudyGoal
from planner.services.goals import annotate_goal_progress, attach_progress
from planner.tests.test_tasks import make_task

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


def goal_data(**overrides):
    data = {
        "title": "Finish Django", "description": "", "period": "weekly",
        "period_start": "2026-12-12", "target_minutes": "",
    }
    data.update(overrides)
    return data


class GoalTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.today = timezone.localdate()
        self.week_start = self.today - timedelta(days=self.today.weekday())
        self.bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        self.bob_goal = StudyGoal.objects.create(owner=self.bob, title="Bob goal", period="weekly", period_start=self.today)
        self.client.force_login(self.alice)

    def make_goal(self, title="Goal", period="weekly", start=None, **extra):
        return StudyGoal.objects.create(owner=self.alice, title=title, period=period, period_start=start or self.today, **extra)


class GoalModelTests(GoalTestCase):
    def test_period_start_is_normalized_on_save(self):
        saturday = self.make_goal(period="weekly", start=self.week_start + timedelta(days=5))
        self.assertEqual(saturday.period_start, self.week_start)
        monthly = self.make_goal(period="monthly", start=self.today)
        self.assertEqual(monthly.period_start, self.today.replace(day=1))
        daily = self.make_goal(period="daily", start=self.today)
        self.assertEqual(daily.period_start, self.today)

    def test_labels_and_state(self):
        from datetime import date

        weekly = self.make_goal(period="weekly", start=date(2026, 12, 12))
        self.assertEqual(weekly.period_label, "Week of 07 Dec 2026")
        self.assertEqual(weekly.period_end, date(2026, 12, 13))
        self.assertEqual(self.make_goal(period="monthly", start=date(2026, 12, 20)).period_label, "December 2026")
        self.assertEqual(self.make_goal(period="daily", start=date(2026, 12, 12)).period_label, "12 Dec 2026")
        self.assertEqual(self.make_goal(period="daily", start=self.today).state, "current")
        self.assertEqual(self.make_goal(period="daily", start=self.today + timedelta(days=3)).state, "upcoming")
        self.assertEqual(self.make_goal(period="daily", start=self.today - timedelta(days=3)).state, "past")


class GoalProgressTests(GoalTestCase):
    def test_progress_counts_tasks_and_minutes(self):
        goal = self.make_goal(target_minutes=200)
        make_task(self.alice, "d1", goal=goal, status="done", estimated_minutes=30)
        make_task(self.alice, "d2", goal=goal, status="done", estimated_minutes=20)
        make_task(self.alice, "t1", goal=goal, estimated_minutes=50)
        make_task(self.alice, "t2", goal=goal)
        make_task(self.alice, "other goal's task")
        item = attach_progress(annotate_goal_progress(StudyGoal.objects.filter(pk=goal.pk)))[0]
        self.assertEqual((item.task_count, item.done_count, item.progress_percent), (4, 2, 50))
        self.assertEqual((item.planned_minutes, item.done_minutes, item.time_percent), (100, 50, 25))

    def test_goal_without_tasks_or_budget(self):
        goal = self.make_goal()
        item = attach_progress(annotate_goal_progress(StudyGoal.objects.filter(pk=goal.pk)))[0]
        self.assertEqual((item.task_count, item.progress_percent, item.planned_minutes), (0, 0, 0))
        self.assertIsNone(item.time_percent)


class GoalViewTests(GoalTestCase):
    def test_create_goal_normalizes_the_date_and_links_subject(self):
        subject = Subject.objects.create(owner=self.alice, name="Python")
        response = self.client.post(
            reverse("planner:goal_create"), goal_data(subject=subject.pk, target_minutes=300)
        )
        goal = StudyGoal.objects.get(owner=self.alice)
        self.assertRedirects(response, reverse("planner:goal_detail", args=[goal.pk]))
        self.assertEqual((goal.period_start.isoformat(), goal.subject, goal.target_minutes), ("2026-12-07", subject, 300))

    def test_invalid_goals_are_rejected(self):
        url = reverse("planner:goal_create")
        cases = [
            goal_data(title="  "), goal_data(period="yearly"), goal_data(period_start="not-a-date"),
            goal_data(target_minutes=0), goal_data(subject=self.bob_subject.pk),
        ]
        for data in cases:
            self.assertEqual(self.client.post(url, data).status_code, 200, data)
        self.assertFalse(StudyGoal.objects.filter(owner=self.alice).exists())

    def test_list_tabs_split_current_upcoming_and_past(self):
        current = [
            self.make_goal("daily today", "daily", self.today),
            self.make_goal("weekly this", "weekly", self.today),
            self.make_goal("monthly this", "monthly", self.today),
        ]
        past = [
            self.make_goal("daily yesterday", "daily", self.today - timedelta(days=1)),
            self.make_goal("weekly last", "weekly", self.week_start - timedelta(days=7)),
        ]
        upcoming = [
            self.make_goal("weekly next", "weekly", self.week_start + timedelta(days=7)),
            self.make_goal("monthly next", "monthly", (self.today.replace(day=28) + timedelta(days=5)).replace(day=1)),
        ]
        url = reverse("planner:goal_list")

        def titles(scope):
            return sorted(goal.title for goal in self.client.get(url, {"view": scope}).context["goals"])

        self.assertEqual(titles("current"), sorted(goal.title for goal in current))
        self.assertEqual(titles("past"), sorted(goal.title for goal in past))
        self.assertEqual(titles("upcoming"), sorted(goal.title for goal in upcoming))
        self.assertEqual(len(titles("all")), 7)
        counts = self.client.get(url).context["counts"]
        self.assertEqual((counts["current"], counts["upcoming"], counts["past"], counts["all"]), (3, 2, 2, 7))

    def test_list_shows_only_own_goals(self):
        self.make_goal("Mine")
        titles = [goal.title for goal in self.client.get(reverse("planner:goal_list"), {"view": "all"}).context["goals"]]
        self.assertEqual(titles, ["Mine"])

    def test_detail_splits_open_and_done_tasks(self):
        goal = self.make_goal()
        make_task(self.alice, "open", goal=goal)
        make_task(self.alice, "finished", goal=goal, status="done")
        response = self.client.get(reverse("planner:goal_detail", args=[goal.pk]))
        self.assertEqual([task.title for task in response.context["open_tasks"]], ["open"])
        self.assertEqual([task.title for task in response.context["done_tasks"]], ["finished"])
        self.assertEqual(response.context["goal"].progress_percent, 50)

    def test_deleting_a_goal_keeps_its_tasks(self):
        goal = self.make_goal()
        task = make_task(self.alice, goal=goal)
        self.client.post(reverse("planner:goal_delete", args=[goal.pk]))
        task.refresh_from_db()
        self.assertIsNone(task.goal)

    def test_edit_goal(self):
        goal = self.make_goal("Old")
        url = reverse("planner:goal_update", args=[goal.pk])
        self.client.post(url, goal_data(title="New", period="monthly"))
        goal.refresh_from_db()
        self.assertEqual((goal.title, goal.period), ("New", "monthly"))

    def test_other_users_goal_is_never_accessible(self):
        pk = self.bob_goal.pk
        for name in ("goal_detail", "goal_update", "goal_delete"):
            self.assertEqual(self.client.get(reverse(f"planner:{name}", args=[pk])).status_code, 404, name)
        self.assertEqual(self.client.post(reverse("planner:goal_delete", args=[pk])).status_code, 404)
        self.assertTrue(StudyGoal.objects.filter(pk=pk).exists())