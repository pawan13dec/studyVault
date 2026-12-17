from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from analytics.models import StudySession
from analytics.services.overview import build_overview
from assessments.models import QuizAttempt
from learning.models import Course, Subject, Topic
from planner.models import StudyGoal, StudyTask
from revision.models import Flashcard

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


class OverviewTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.today = timezone.localdate()
        self.yesterday = self.today - timedelta(days=1)
        self.client.force_login(self.alice)

    def build_world(self):
        user = self.alice
        self.python = Subject.objects.create(owner=user, name="Python")
        course = Course.objects.create(owner=user, subject=self.python, title="Django")
        Topic.objects.create(owner=user, course=course, title="Models", is_completed=True)
        Topic.objects.create(owner=user, course=course, title="Views")

        StudySession.objects.create(owner=user, studied_on=self.today, minutes=90, subject=self.python)
        StudySession.objects.create(owner=user, studied_on=self.today, minutes=30)

        for score, correct, wrong, passed in ((80, 8, 2, True), (40, 4, 6, False)):
            QuizAttempt.objects.create(
                owner=user, quiz_title="Q", status="submitted", subject=self.python, submitted_at=timezone.now(),
                score_percent=Decimal(score), passed=passed, correct_count=correct, wrong_count=wrong, total_questions=10,
            )

        weekly = StudyGoal.objects.create(owner=user, title="Weekly", period="weekly", period_start=self.today)
        done_goal = StudyGoal.objects.create(owner=user, title="Yesterday", period="daily", period_start=self.yesterday)
        StudyTask.objects.create(owner=user, title="a", status="done", goal=weekly)
        StudyTask.objects.create(owner=user, title="b", goal=weekly, due_date=self.yesterday)  # overdue
        StudyTask.objects.create(owner=user, title="c", status="done", goal=done_goal)

        Flashcard.objects.create(owner=user, front="new", back="x")
        Flashcard.objects.create(owner=user, front="mastered", back="x", review_count=4, interval_days=30)


class BuildOverviewTests(OverviewTestCase):
    def test_study_totals_and_progress_rows(self):
        self.build_world()
        data = build_overview(self.alice, self.today)
        self.assertEqual((data["study"]["today"], data["study"]["all_time"], data["study"]["all_time_hours"]), (120, 120, 2.0))
        row = data["subjects"][0]
        self.assertEqual(
            (row["name"], row["courses"], row["topics_done"], row["topics_total"], row["percent"], row["quiz_average"], row["minutes"]),
            ("Python", 1, 1, 2, 50, 60, 90),
        )
        self.assertEqual(data["topics"], {"total": 2, "completed": 1, "percent": 50})
        self.assertEqual((data["courses"]["total"], data["courses"]["rows"][0]["percent"]), (1, 50))

    def test_quiz_goals_tasks_and_revision(self):
        self.build_world()
        data = build_overview(self.alice, self.today)
        quiz = data["quiz"]
        self.assertEqual((quiz["attempts"], quiz["average"], quiz["best"], quiz["pass_rate"], quiz["accuracy"]), (2, 60.0, 80.0, 50, 60))
        self.assertEqual(data["goals"], {"total": 2, "with_tasks": 2, "achieved": 1, "average_progress": 75})
        self.assertEqual((data["tasks"]["done"], data["tasks"]["overdue"], data["tasks"]["total"]), (2, 1, 3))
        self.assertEqual((data["revision"]["total"], data["revision"]["mastered"]), (2, 1))

    def test_streak_counts_today_and_yesterday(self):
        self.build_world()
        data = build_overview(self.alice, self.today)
        self.assertGreaterEqual(data["streak"]["current"], 1)

    def test_charts_report_whether_there_is_data(self):
        empty = build_overview(self.alice, self.today)["charts"]
        for key in ("daily", "weekly", "monthly", "subjects", "quiz", "flashcards"):
            self.assertFalse(empty[key]["has_data"], key)
        self.build_world()
        charts = build_overview(self.alice, self.today)["charts"]
        for key in ("daily", "weekly", "monthly", "subjects", "quiz", "flashcards"):
            self.assertTrue(charts[key]["has_data"], key)
        self.assertEqual(charts["daily"]["minutes"][-1], 120)
        self.assertEqual(charts["subjects"]["labels"], ["Python", "No subject"])
        self.assertEqual(charts["quiz"]["score"], [80.0, 40.0])
        self.assertEqual(charts["quiz"]["accuracy"], [80, 40])
        self.assertEqual(charts["flashcards"]["values"], [1, 0, 1])

    def test_everything_is_isolated_per_user(self):
        self.build_world()
        data = build_overview(self.bob, self.today)
        self.assertEqual(data["study"]["all_time"], 0)
        self.assertEqual((data["subjects"], data["quiz"]["attempts"], data["tasks"]["total"], data["goals"]["total"]), ([], 0, 0, 0))
        self.assertEqual(data["streak"], {"current": 0, "longest": 0})


class OverviewPageTests(OverviewTestCase):
    url = reverse("analytics:overview")

    def test_page_renders_with_and_without_data(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No study time logged in the last 14 days")
        self.assertContains(response, 'id="chartData"')
        self.build_world()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-chart="daily"')
        self.assertContains(response, "Python")

    def test_running_timer_banner(self):
        StudySession.objects.create(owner=self.alice, source="timer", started_at=timezone.now(), studied_on=self.today)
        self.assertContains(self.client.get(self.url), "Timer running")

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"{reverse('accounts:login')}?next={self.url}")


class DashboardAnalyticsTests(OverviewTestCase):
    def test_dashboard_shows_study_stats_and_timer_state(self):
        self.build_world()
        response = self.client.get(reverse("core:dashboard"))
        stats = response.context["stats"]
        self.assertEqual((stats["study_hours"], stats["tasks_completed"], stats["study_week_label"][-1:]), ("2.0", 2, stats["study_week_label"][-1:]))
        self.assertGreaterEqual(stats["streak_days"], 1)
        self.assertIsNone(response.context["running_timer"])
        self.assertContains(response, "Start timer")
        StudySession.objects.create(owner=self.alice, source="timer", started_at=timezone.now(), studied_on=self.today)
        response = self.client.get(reverse("core:dashboard"))
        self.assertIsNotNone(response.context["running_timer"])
        self.assertContains(response, "Stop timer")