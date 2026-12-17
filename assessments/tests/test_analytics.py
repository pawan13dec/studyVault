from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assessments.models import Quiz, QuizAttempt
from assessments.services import analytics
from learning.models import Course, Subject, Topic

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


class AnalyticsTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.subject = Subject.objects.create(owner=self.alice, name="Python")
        self.course = Course.objects.create(owner=self.alice, subject=self.subject, title="Django")
        self.topic_a = Topic.objects.create(owner=self.alice, course=self.course, title="Models")
        self.topic_b = Topic.objects.create(owner=self.alice, course=self.course, title="Views")
        self.quiz = Quiz.objects.create(owner=self.alice, title="Q")
        self.counter = 0
        self.client.force_login(self.alice)

    def attempt(self, score, *, owner=None, subject=None, topic=None, status="submitted"):
        self.counter += 1
        owner = owner or self.alice
        return QuizAttempt.objects.create(
            owner=owner, quiz=self.quiz if owner == self.alice else None, quiz_title="Q",
            subject=subject, topic=topic, status=status, passing_score_percent=60,
            score_percent=Decimal(score), passed=score >= 60, total_questions=1,
            submitted_at=timezone.now() - timedelta(days=100 - self.counter),
        )


class OverallStatsTests(AnalyticsTestCase):
    def test_overall_stats(self):
        for score in (40, 60, 80):
            self.attempt(score)
        stats = analytics.overall_stats(self.alice)
        self.assertEqual(stats, {"attempts": 3, "average": 60.0, "best": 80.0, "pass_rate": 67})

    def test_other_users_and_unsubmitted_attempts_are_excluded(self):
        self.attempt(50)
        self.attempt(100, owner=self.bob)
        self.attempt(100, status="in_progress")
        self.assertEqual(analytics.overall_stats(self.alice)["attempts"], 1)

    def test_no_attempts(self):
        stats = analytics.overall_stats(self.alice)
        self.assertEqual((stats["attempts"], stats["average"], stats["pass_rate"]), (0, None, None))


class BreakdownTests(AnalyticsTestCase):
    def test_subject_and_topic_breakdown(self):
        self.attempt(40, subject=self.subject, topic=self.topic_a)
        self.attempt(80, subject=self.subject, topic=self.topic_a)
        self.attempt(90)  # koi subject nahi
        subjects = {row["name"]: row for row in analytics.subject_breakdown(self.alice)}
        self.assertEqual(subjects["Python"]["average"], 60)
        self.assertEqual(subjects["No subject"]["attempts"], 1)
        topics = analytics.topic_breakdown(self.alice)
        self.assertEqual([(t["topic"], t["attempts"], t["average"]) for t in topics], [("Models", 2, 60)])

    def test_weak_topics_need_low_average_and_enough_attempts(self):
        self.attempt(30, subject=self.subject, topic=self.topic_a)
        self.attempt(50, subject=self.subject, topic=self.topic_a)  # Models: avg 40, 2 attempts -> weak
        self.attempt(20, subject=self.subject, topic=self.topic_b)  # Views: avg 20 par sirf 1 attempt -> weak nahi
        weak = analytics.weak_topics(self.alice)
        self.assertEqual([row["topic"] for row in weak], ["Models"])

    def test_strong_topic_is_not_weak(self):
        self.attempt(90, subject=self.subject, topic=self.topic_a)
        self.attempt(95, subject=self.subject, topic=self.topic_a)
        self.assertEqual(analytics.weak_topics(self.alice), [])


class TrendTests(AnalyticsTestCase):
    def test_recent_trend_is_oldest_first_with_deltas(self):
        self.attempt(50)
        self.attempt(70)
        trend = analytics.recent_trend(self.alice)
        self.assertEqual([(row["score"], row["delta"]) for row in trend], [(50, None), (70, 20)])

    def test_improvement_needs_six_attempts(self):
        for score in (40, 40, 40, 80, 80):
            self.attempt(score)
        self.assertIsNone(analytics.improvement(self.alice))
        self.attempt(80)
        self.assertEqual(analytics.improvement(self.alice), 40.0)


class AnalyticsPageAndDashboardTests(AnalyticsTestCase):
    def test_analytics_page_empty_and_with_data(self):
        url = reverse("assessments:quiz_analytics")
        self.assertContains(self.client.get(url), "Complete a quiz")
        self.attempt(80, subject=self.subject, topic=self.topic_a)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["overall"]["attempts"], 1)

    def test_dashboard_quiz_stats(self):
        response = self.client.get(reverse("core:dashboard"))
        self.assertEqual((response.context["stats"]["quizzes_attempted"], response.context["stats"]["avg_quiz_score"]), (0, "—"))
        self.attempt(60)
        self.attempt(80)
        self.attempt(10, status="in_progress")  # count nahi hona chahiye
        stats = self.client.get(reverse("core:dashboard")).context["stats"]
        self.assertEqual((stats["quizzes_attempted"], stats["avg_quiz_score"]), (2, "70%"))