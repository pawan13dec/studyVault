from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from guidance.models import GuidanceRun, MLRecommendation
from guidance.services.recommendations import refresh_recommendations
from guidance.tests.helpers import WorldMixin
from assessments.models import QuizAttempt
from interview.models import InterviewQuestion
from resources.models import Note
from revision.models import Flashcard

Kind = MLRecommendation.Kind
Status = MLRecommendation.Status


class RefreshTests(WorldMixin, TestCase):
    def refresh(self, user=None, now=None):
        return refresh_recommendations(user or self.alice, now or self.now)

    def clear_alice_data(self):
        QuizAttempt.objects.filter(owner=self.alice).delete()
        Flashcard.objects.filter(owner=self.alice).delete()
        InterviewQuestion.objects.filter(owner=self.alice).delete()
        Note.objects.filter(owner=self.alice).delete()

    def test_creates_a_weak_and_a_revise_recommendation(self):
        self.build_world()
        result = self.refresh()
        self.assertEqual((result.weak, result.revise, result.created, result.expired), (1, 1, 2, 0))
        weak = MLRecommendation.objects.get(owner=self.alice, kind=Kind.WEAK_TOPIC)
        self.assertEqual(
            (weak.area_key, weak.area_name, weak.subject_name, weak.status, weak.algorithm_version),
            (f"topic:{self.topic.pk}", "Models", "Python", "active", "rules-1"),
        )
        self.assertEqual((weak.topic_id, weak.subject_id, weak.confidence), (self.topic.pk, self.python.pk, "high"))
        self.assertAlmostEqual(weak.score, 73.7, places=1)
        self.assertTrue(weak.reasons)
        revise = MLRecommendation.objects.get(owner=self.alice, kind=Kind.REVISE)
        self.assertGreater(revise.score, 30)

    def test_each_refresh_logs_a_run_with_coverage(self):
        self.build_world()
        self.refresh()
        run = GuidanceRun.objects.get(owner=self.alice)
        self.assertEqual((run.algorithm_version, run.areas_evaluated, run.weak_count, run.revise_count), ("rules-1", 1, 1, 1))
        self.assertEqual(run.coverage["quiz_attempts"], 3)

    def test_refreshing_twice_does_not_duplicate(self):
        self.build_world()
        self.refresh()
        result = self.refresh()
        self.assertEqual((result.created, result.updated), (0, 2))
        self.assertEqual(MLRecommendation.objects.filter(owner=self.alice).count(), 2)
        self.assertEqual(GuidanceRun.objects.filter(owner=self.alice).count(), 2)

    def test_recommendations_expire_when_the_reason_disappears_and_return_later(self):
        self.build_world()
        self.refresh()
        self.clear_alice_data()
        result = self.refresh()
        self.assertEqual(result.expired, 2)
        self.assertFalse(MLRecommendation.objects.filter(owner=self.alice, status=Status.ACTIVE).exists())
        self.build_world()
        self.refresh()
        self.assertEqual(MLRecommendation.objects.filter(owner=self.alice).count(), 2)  # wahi rows
        self.assertEqual(MLRecommendation.objects.filter(owner=self.alice, status=Status.ACTIVE).count(), 2)

    def test_dismissed_recommendations_stay_hidden_until_the_cooldown_ends(self):
        self.build_world()
        self.refresh()
        weak = MLRecommendation.objects.get(owner=self.alice, kind=Kind.WEAK_TOPIC)
        weak.status = Status.DISMISSED
        weak.status_changed_at = self.now
        weak.save()
        self.refresh(now=self.now + timedelta(days=13))
        weak.refresh_from_db()
        self.assertEqual(weak.status, Status.DISMISSED)
        self.refresh(now=self.now + timedelta(days=15))
        weak.refresh_from_db()
        self.assertEqual(weak.status, Status.ACTIVE)

    def test_a_dismissed_recommendation_whose_reason_is_gone_is_not_resurrected(self):
        self.build_world()
        self.refresh()
        MLRecommendation.objects.filter(owner=self.alice).update(status=Status.DISMISSED, status_changed_at=self.now)
        self.clear_alice_data()
        self.refresh(now=self.now + timedelta(days=30))
        self.assertFalse(MLRecommendation.objects.filter(owner=self.alice, status=Status.ACTIVE).exists())

    def test_users_are_isolated(self):
        self.build_world()
        self.refresh()
        result = self.refresh(self.bob)
        self.assertEqual((result.weak, result.revise, result.created), (0, 0, 0))
        self.assertFalse(MLRecommendation.objects.filter(owner=self.bob).exists())
        self.assertEqual(GuidanceRun.objects.filter(owner=self.bob).count(), 1)

    def test_old_runs_are_pruned(self):
        for _ in range(23):
            self.refresh(self.bob)
        self.assertEqual(GuidanceRun.objects.filter(owner=self.bob).count(), 20)

    def test_deleting_the_topic_keeps_the_recommendation_row_with_its_name(self):
        self.build_world()
        self.refresh()
        self.topic.delete()
        weak = MLRecommendation.objects.get(owner=self.alice, kind=Kind.WEAK_TOPIC)
        self.assertEqual((weak.topic_id, weak.area_name), (None, "Models"))
        self.assertEqual(weak.action_links()[0][0], "Take a quiz")  # topic nahi to course link nahi, subject links bache


class CommandTests(WorldMixin, TestCase):
    def test_refreshes_all_active_users(self):
        self.build_world()
        self.bob.is_active = False
        self.bob.save()
        out = StringIO()
        call_command("refresh_guidance", stdout=out)
        self.assertEqual(GuidanceRun.objects.filter(owner=self.alice).count(), 1)
        self.assertFalse(GuidanceRun.objects.filter(owner=self.bob).exists())
        self.assertIn("alice@example.com: 1 weak, 1 to revise", out.getvalue())

    def test_refreshes_a_single_user_by_email(self):
        call_command("refresh_guidance", user="BOB@example.com", stdout=StringIO())
        self.assertTrue(GuidanceRun.objects.filter(owner=self.bob).exists())
        self.assertFalse(GuidanceRun.objects.filter(owner=self.alice).exists())

    def test_unknown_email_is_an_error(self):
        with self.assertRaises(CommandError):
            call_command("refresh_guidance", user="nobody@example.com", stdout=StringIO())