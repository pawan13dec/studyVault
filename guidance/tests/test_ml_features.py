from datetime import date, timedelta

from django.test import SimpleTestCase

from guidance.services.ml_config import DEFAULT_ML as ML
from guidance.services.performance_features import AttemptPoint, build_training_rows, prediction_features

A = ("topic", 1)
B = ("topic", 2)


def point(area, day, score, passing=60.0):
    return AttemptPoint(area, day, float(score), score >= passing, passing)


class TrainingRowTests(SimpleTestCase):
    def test_features_use_only_earlier_attempts_of_the_same_area(self):
        points = [
            point(A, date(2026, 12, 1), 40),
            point(A, date(2026, 12, 3), 60),
            point(A, date(2026, 12, 10), 80),
        ]
        rows = build_training_rows(points, ML)
        self.assertEqual(len(rows), 2)  # pehle attempt ka row nahi
        self.assertEqual(rows[0].x, [1, 40.0, 40.0, 40.0, 1.0, 2, 40.0, 0.0])
        self.assertEqual((rows[0].y, rows[0].rule_pred), (1, 0))
        self.assertEqual(rows[1].x, [2, 50.0, 50.0, 60.0, 0.5, 7, 50.0, 10.0])
        self.assertEqual((rows[1].y, rows[1].rule_pred), (1, 0))

    def test_other_areas_only_affect_the_global_average(self):
        points = [point(A, date(2026, 12, 1), 40), point(B, date(2026, 12, 2), 90), point(A, date(2026, 12, 3), 60)]
        rows = build_training_rows(points, ML)
        self.assertEqual(len(rows), 1)  # B ka pehla attempt row nahi banata
        self.assertEqual(rows[0].x, [1, 40.0, 40.0, 40.0, 1.0, 2, 65.0, 0.0])

    def test_there_is_no_leakage_from_later_attempts(self):
        base = [point(A, date(2026, 12, day), score) for day, score in ((1, 40), (2, 60), (3, 50))]
        changed = base[:-1] + [point(A, date(2026, 12, 3), 99)]
        self.assertEqual(build_training_rows(base, ML)[0].x, build_training_rows(changed, ML)[0].x)

    def test_rule_baseline_compares_recent_average_with_the_pass_mark(self):
        points = [point(A, date(2026, 12, d), 90) for d in (1, 2, 3)]
        self.assertEqual([row.rule_pred for row in build_training_rows(points, ML)], [1, 1])

    def test_gap_and_attempt_count_are_capped(self):
        gap = build_training_rows([point(A, date(2026, 1, 1), 50), point(A, date(2026, 12, 1), 50)], ML)
        self.assertEqual(gap[0].x[5], 90)
        start = date(2026, 1, 1)
        many = build_training_rows([point(A, start + timedelta(days=i), 50) for i in range(26)], ML)
        self.assertEqual(many[-1].x[0], 20)

    def test_nothing_to_learn_from_an_empty_history(self):
        self.assertEqual(build_training_rows([], ML), [])


class PredictionFeatureTests(SimpleTestCase):
    def test_needs_at_least_two_attempts_in_the_area(self):
        points = [point(A, date(2026, 12, 1), 40), point(B, date(2026, 12, 2), 90)]
        self.assertIsNone(prediction_features(points, A, date(2026, 12, 10), ML))
        self.assertIsNone(prediction_features(points, ("topic", 99), date(2026, 12, 10), ML))

    def test_features_as_of_today_match_the_training_definition(self):
        points = [point(A, date(2026, 12, 1), 40), point(A, date(2026, 12, 3), 60)]
        self.assertEqual(
            prediction_features(points, A, date(2026, 12, 10), ML), [2, 50.0, 50.0, 60.0, 0.5, 7, 50.0, 10.0]
        )