from dataclasses import replace
from datetime import date

from django.test import SimpleTestCase

from guidance.services.config import DEFAULT_CONFIG as C
from guidance.services.feature_engineering import AreaFeatures
from guidance.services.revision_recommender import recommend
from guidance.services.weak_topic_detector import assess, confidence_for, weak_areas


def feats(**overrides):
    base = dict(key=("topic", 1), kind="topic", id=1, name="Models", subject_name="Python", subject_id=1)
    base.update(overrides)
    return AreaFeatures(**base)


def quiz_only(**overrides):
    data = dict(quiz_attempts=3, quiz_fails=3, quiz_recent_avg=40.0, quiz_wrong_answers=15, quiz_answered=30,
                evidence_points=6, has_performance_evidence=True)
    data.update(overrides)
    return feats(**data)


class ConfigTests(SimpleTestCase):
    def test_weights_sum_to_one(self):
        weak = C.w_quiz_recent + C.w_quiz_fail + C.w_quiz_wrong + C.w_card_difficult + C.w_card_lapses + C.w_interview + C.w_notes
        revise = C.r_weakness + C.r_stale + C.r_backlog + C.r_flagged
        self.assertAlmostEqual(weak, 1.0)
        self.assertAlmostEqual(revise, 1.0)


class AssessTests(SimpleTestCase):
    def test_quiz_only_area_is_scored_from_the_available_signals(self):
        # (0.35*0.6 + 0.10*1.0 + 0.10*0.5) / 0.55 = 65.45
        result = assess(quiz_only())
        self.assertEqual(result.score, 65.5)
        self.assertEqual(result.confidence, "medium")
        joined = " | ".join(result.reasons)
        self.assertIn("Recent quiz average is 40% (last 3 attempts)", joined)
        self.assertIn("3 of 3 quiz attempts below the pass mark", joined)
        self.assertIn("50% of the questions you answered were wrong", joined)

    def test_strong_area_has_a_low_score_and_no_reasons(self):
        result = assess(quiz_only(quiz_fails=0, quiz_recent_avg=90.0, quiz_wrong_answers=3))
        self.assertEqual(result.score, 8.2)
        self.assertEqual(result.reasons, [])
        self.assertEqual(weak_areas({("topic", 1): result}), [])

    def test_flashcard_only_area(self):
        # (0.20*0.75 + 0.10*0.5) / 0.30 = 66.7
        f = feats(card_count=2, cards_reviewed=2, card_lapses=2, card_reviews_recent=8, card_difficult_recent=6,
                  evidence_points=8, has_performance_evidence=True)
        result = assess(f)
        self.assertEqual(result.score, 66.7)
        self.assertEqual(result.confidence, "high")
        self.assertTrue(any("6 of 8 flashcard reviews" in reason for reason in result.reasons))
        self.assertTrue(any("forgotten 2 times" in reason for reason in result.reasons))

    def test_missing_signals_do_not_count_as_strong_or_weak(self):
        only_quiz = assess(quiz_only(quiz_wrong_answers=0, quiz_answered=0)).score
        with_interview = assess(quiz_only(quiz_wrong_answers=0, quiz_answered=0, iq_count=2, iq_needs_revision=0)).score
        self.assertGreater(only_quiz, with_interview)  # interview ka strong evidence score ghatata hai

    def test_flags_alone_never_make_an_area_weak(self):
        f = feats(note_count=3, note_needs_revision=3, iq_count=2, iq_needs_revision=2, evidence_points=5,
                  has_performance_evidence=False)
        self.assertIsNone(assess(f))

    def test_too_little_evidence_is_not_scored(self):
        self.assertIsNone(assess(quiz_only(evidence_points=1)))

    def test_confidence_levels(self):
        self.assertEqual([confidence_for(p) for p in (2, 3, 7, 8, 20)], ["low", "medium", "medium", "high", "high"])

    def test_interview_and_note_reasons(self):
        f = quiz_only(iq_count=3, iq_needs_revision=2, note_count=1, note_needs_revision=1, evidence_points=9)
        joined = " | ".join(assess(f).reasons + ["x"])
        self.assertIn("marked Needs revision", joined)


class WeakAreasTests(SimpleTestCase):
    def test_sorted_by_score_filtered_by_threshold_and_limited(self):
        weak_a = assess(quiz_only(quiz_recent_avg=10.0))
        weak_b = assess(quiz_only(quiz_recent_avg=30.0, key=("topic", 2), id=2, name="Views"))
        fine = assess(quiz_only(quiz_fails=0, quiz_recent_avg=90.0, quiz_wrong_answers=3, key=("topic", 3), id=3, name="Forms"))
        assessments = {item.features.key: item for item in (weak_b, fine, weak_a)}
        self.assertEqual([item.features.name for item in weak_areas(assessments)], ["Models", "Views"])
        limited = replace(C, max_weak=1)
        self.assertEqual(len(weak_areas(assessments, limited)), 1)


class RevisionTests(SimpleTestCase):
    today = date(2026, 12, 14)

    def run_one(self, f, assessment=None):
        assessments = {f.key: assessment} if assessment else {}
        return recommend({f.key: f}, assessments, self.today, C)

    def test_stale_area_with_overdue_cards_is_recommended(self):
        f = feats(card_count=5, cards_reviewed=5, card_overdue=5, last_activity=date(2026, 11, 1))
        [item] = self.run_one(f)  # 100 * (0.25*1 + 0.20*0.5) = 35
        self.assertEqual(item.priority, 35.0)
        self.assertEqual(item.reasons[0], "5 flashcards due for review")
        self.assertIn("Last study activity was 43 days ago", item.reasons)

    def test_recent_area_without_backlog_is_not_recommended(self):
        f = feats(card_count=5, cards_reviewed=5, last_activity=date(2026, 12, 13))
        self.assertEqual(self.run_one(f), [])

    def test_staleness_alone_is_not_enough(self):
        f = feats(card_count=5, last_activity=date(2026, 6, 1))  # priority = 25 < 30
        self.assertEqual(self.run_one(f), [])

    def test_area_without_any_content_is_skipped(self):
        self.assertEqual(self.run_one(feats(last_activity=date(2026, 1, 1))), [])

    def test_weak_area_gets_a_boost_and_a_reason(self):
        f = quiz_only(last_activity=date(2026, 11, 29))  # 15 din
        assessment = assess(f)  # 65.5
        [item] = self.run_one(f, assessment)  # 100*(0.4*0.655 + 0.25*0.5) = 38.7
        self.assertEqual(item.priority, 38.7)
        self.assertTrue(item.reasons[0].startswith("Flagged as a weak area (score 66/100)"))

    def test_flagged_items_count(self):
        f = feats(iq_count=2, iq_needs_revision=2, note_count=2, note_needs_revision=2, card_overdue=10, card_count=10,
                  cards_reviewed=10, last_activity=self.today)
        [item] = self.run_one(f)  # 100*(0.2*1 + 0.15*1) = 35
        self.assertEqual(item.priority, 35.0)
        self.assertTrue(any("4 items marked Needs revision" in reason for reason in item.reasons))

    def test_never_active_area_uses_its_creation_date(self):
        f = feats(card_count=3, card_overdue=10, cards_reviewed=3, anchor_date=date(2026, 11, 1))
        [item] = self.run_one(f)  # 100*(0.25*1 + 0.2*1) = 45
        self.assertEqual(item.priority, 45.0)
        self.assertTrue(any("No study activity recorded for 43 days" in reason for reason in item.reasons))

    def test_results_are_sorted_and_limited(self):
        a = feats(key=("topic", 1), id=1, name="A", card_count=1, cards_reviewed=1, card_overdue=10, last_activity=date(2026, 11, 1))
        b = feats(key=("topic", 2), id=2, name="B", card_count=1, cards_reviewed=1, card_overdue=5, last_activity=date(2026, 11, 1))
        items = recommend({a.key: a, b.key: b}, {}, self.today, C)
        self.assertEqual([item.features.name for item in items], ["A", "B"])
        self.assertEqual(len(recommend({a.key: a, b.key: b}, {}, self.today, replace(C, max_revise=1))), 1)