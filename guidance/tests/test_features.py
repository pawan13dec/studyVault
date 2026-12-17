from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from assessments.models import QuizAttempt
from guidance.services.config import DEFAULT_CONFIG as C
from guidance.services.data_preprocessing import load_user_data
from guidance.services.feature_engineering import build_features
from guidance.services.pipeline import build_insights
from guidance.tests.helpers import WorldMixin
from interview.models import InterviewQuestion
from learning.models import Subject
from resources.models import Note
from revision.models import Flashcard


class FeatureTests(WorldMixin, TestCase):
    def features(self, user=None):
        data = load_user_data(user or self.alice, self.now, C)
        return data, build_features(data, C)

    def test_features_for_a_topic_area(self):
        self.build_world()
        _, areas = self.features()
        self.assertEqual(list(areas), [("topic", self.topic.pk)])  # topic-linked data subject area nahi banata
        f = areas[("topic", self.topic.pk)]
        self.assertEqual((f.name, f.subject_name, f.kind), ("Models", "Python", "topic"))
        self.assertEqual((f.quiz_attempts, f.quiz_fails), (3, 3))
        self.assertAlmostEqual(f.quiz_recent_avg, 40.0)
        self.assertAlmostEqual(f.quiz_wrong_rate, 0.6)
        self.assertEqual((f.card_count, f.cards_reviewed, f.card_lapses, f.card_overdue), (2, 1, 2, 1))
        self.assertEqual((f.card_reviews_recent, f.card_difficult_recent), (6, 5))
        self.assertAlmostEqual(f.card_difficult_share, 5 / 6)
        self.assertEqual((f.iq_count, f.iq_needs_revision, f.note_count, f.note_needs_revision), (2, 1, 1, 1))
        self.assertEqual(f.evidence_points, 14)  # 2*3 quiz + 6 reviews + 0 practice + 1 iq flag + 1 note flag
        self.assertTrue(f.has_performance_evidence)
        self.assertEqual(self.today - f.last_activity, timedelta(days=1))

    def test_recent_quiz_average_uses_only_the_latest_attempts(self):
        for index, score in enumerate((10, 20, 80, 90, 100)):
            QuizAttempt.objects.create(
                owner=self.alice, quiz_title="Q", status="submitted", score_percent=Decimal(score), passing_score_percent=60,
                submitted_at=self.now - timedelta(days=10 - index), subject=self.python,
            )
        f = self.features()[1][("subject", self.python.pk)]
        self.assertAlmostEqual(f.quiz_recent_avg, 90.0)  # (80+90+100)/3
        self.assertEqual((f.quiz_attempts, f.quiz_fails), (5, 2))

    def test_subject_only_items_form_a_subject_area(self):
        QuizAttempt.objects.create(
            owner=self.alice, quiz_title="Q", status="submitted", score_percent=Decimal(50), passing_score_percent=60,
            submitted_at=self.now, subject=self.python,
        )
        _, areas = self.features()
        f = areas[("subject", self.python.pk)]
        self.assertEqual((f.kind, f.name, f.subject_name, f.quiz_attempts), ("subject", "Python", "Python", 1))

    def test_unusable_rows_are_skipped_and_reported(self):
        user = self.alice
        QuizAttempt.objects.create(owner=user, quiz_title="running", status="in_progress", topic=self.topic, subject=self.python)
        QuizAttempt.objects.create(owner=user, quiz_title="broken", status="submitted", score_percent=None,
                                   submitted_at=self.now, topic=self.topic, subject=self.python)
        QuizAttempt.objects.create(owner=user, quiz_title="unlinked", status="submitted", score_percent=Decimal(40),
                                   submitted_at=self.now)
        Flashcard.objects.create(owner=user, front="orphan", back="x")
        Flashcard.objects.create(owner=user, front="paused", back="x", is_suspended=True, **self.link())
        InterviewQuestion.objects.create(owner=user, text="orphan q")
        Note.objects.create(owner=user, title="orphan note")
        data, areas = self.features()
        coverage = data.coverage
        self.assertEqual(
            (coverage["quiz_attempts"], coverage["quiz_unlinked"], coverage["invalid_rows"]), (1, 1, 1)
        )
        self.assertEqual((coverage["flashcards"], coverage["flashcards_unlinked"]), (1, 1))  # suspended nahi ginta
        self.assertEqual((coverage["interview_unlinked"], coverage["notes_unlinked"]), (1, 1))
        self.assertEqual(areas, {})  # sab kuch ya to unlinked ya invalid

    def test_scores_are_clamped(self):
        QuizAttempt.objects.create(owner=self.alice, quiz_title="Q", status="submitted", score_percent=Decimal("250"),
                                   submitted_at=self.now, subject=self.python)
        data, _ = self.features()
        self.assertEqual(data.quizzes[0].score, 100.0)

    def test_old_reviews_are_outside_the_recent_window_but_last_review_still_counts(self):
        card = Flashcard.objects.create(
            owner=self.alice, front="old", back="x", review_count=2, due_date=self.today, lapses=0,
            last_reviewed_at=self.now - timedelta(days=100), **self.link(),
        )
        from revision.models import ReviewRecord

        ReviewRecord.objects.create(owner=self.alice, card=card, rating="difficult", reviewed_at=self.now - timedelta(days=100),
                                    interval_before=1, interval_after=1, ease_after=Decimal("2.30"), due_after=self.today)
        f = self.features()[1][("topic", self.topic.pk)]
        self.assertEqual(f.card_reviews_recent, 0)
        self.assertEqual(self.today - f.last_activity, timedelta(days=100))

    def test_other_users_data_is_never_included(self):
        self.build_world()
        bob_subject = Subject.objects.create(owner=self.bob, name="Secret")
        QuizAttempt.objects.create(owner=self.bob, quiz_title="Q", status="submitted", score_percent=Decimal(10),
                                   passing_score_percent=60, submitted_at=self.now, subject=bob_subject)
        _, alice_areas = self.features(self.alice)
        _, bob_areas = self.features(self.bob)
        self.assertNotIn(("subject", bob_subject.pk), alice_areas)
        self.assertEqual(list(bob_areas), [("subject", bob_subject.pk)])
        self.assertEqual(bob_areas[("subject", bob_subject.pk)].quiz_attempts, 1)


class PipelineTests(WorldMixin, TestCase):
    def test_weak_topic_and_revision_item_are_found(self):
        self.build_world()
        insights = build_insights(self.alice, self.now)
        self.assertEqual(insights.areas_evaluated, 1)
        [weak] = insights.weak
        self.assertEqual((weak.features.name, weak.confidence), ("Models", "high"))
        self.assertAlmostEqual(weak.score, 73.7, places=1)
        self.assertTrue(any("below the pass mark" in reason for reason in weak.reasons))
        [item] = insights.revise
        self.assertEqual(item.features.name, "Models")
        self.assertGreater(item.priority, 30)

    def test_empty_account_has_no_insights(self):
        insights = build_insights(self.bob, self.now)
        self.assertEqual((insights.weak, insights.revise, insights.areas_evaluated), ([], [], 0))
        self.assertEqual(insights.coverage["quiz_attempts"], 0)

    def test_a_single_good_quiz_is_not_weak(self):
        QuizAttempt.objects.create(owner=self.alice, quiz_title="Q", status="submitted", score_percent=Decimal(95),
                                   passing_score_percent=60, correct_count=9, wrong_count=1, submitted_at=self.now,
                                   subject=self.python)
        insights = build_insights(self.alice, self.now)
        self.assertEqual(insights.weak, [])
        self.assertEqual(insights.areas_evaluated, 1)