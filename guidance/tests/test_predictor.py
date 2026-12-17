from datetime import date, timedelta

from django.test import SimpleTestCase

from guidance.services.ml_config import DEFAULT_ML as ML
from guidance.services.performance_features import AttemptPoint, build_training_rows, prediction_features
from guidance.services.performance_predictor import (
    check_data,
    judge,
    make_pipeline,
    predict_probability,
    split_chronological,
    train,
)

STRONG = ("topic", 1)
WEAK = ("topic", 2)


def point(area, day, score, passing=60.0):
    return AttemptPoint(area, day, float(score), score >= passing, passing)


def clean_points(n_each=30):
    """Strong topic ~85, weak topic ~35, roz ek-ek attempt: features se result saaf alag hota hai."""
    start = date(2026, 1, 1)
    points = []
    for i in range(n_each):
        day = start + timedelta(days=i)
        points.append(point(STRONG, day, 85 + ((i * 7) % 11 - 5)))
        points.append(point(WEAK, day, 35 + ((i * 5) % 9 - 4)))
    return points


def single_area_points(scores):
    start = date(2026, 1, 1)
    return [point(STRONG, start + timedelta(days=i), score) for i, score in enumerate(scores)]


GOOD = {
    "accuracy": 0.9, "roc_auc": 0.85, "brier": 0.10,
    "baseline_majority_accuracy": 0.5, "baseline_rule_accuracy": 0.8, "baseline_brier": 0.25,
}


class JudgeTests(SimpleTestCase):
    def test_a_model_that_beats_every_baseline_is_usable(self):
        self.assertEqual(judge(GOOD, ML), (True, []))

    def test_weak_ranking_quality_is_rejected(self):
        usable, reasons = judge({**GOOD, "roc_auc": 0.55}, ML)
        self.assertFalse(usable)
        self.assertTrue(any("AUC" in reason for reason in reasons))

    def test_not_beating_the_rule_or_the_majority_guess_is_rejected(self):
        usable, reasons = judge({**GOOD, "accuracy": 0.7}, ML)
        self.assertFalse(usable)
        self.assertTrue(any("rule" in reason for reason in reasons))
        usable, reasons = judge({**GOOD, "accuracy": 0.7, "baseline_rule_accuracy": 0.5, "baseline_majority_accuracy": 0.8}, ML)
        self.assertFalse(usable)
        self.assertTrue(any("most common outcome" in reason for reason in reasons))

    def test_worse_probabilities_than_the_pass_rate_are_rejected(self):
        usable, reasons = judge({**GOOD, "brier": 0.30}, ML)
        self.assertFalse(usable)
        self.assertTrue(any("probabilities" in reason for reason in reasons))


class DataCheckTests(SimpleTestCase):
    def test_too_few_rows(self):
        rows = build_training_rows(clean_points(5), ML)
        self.assertEqual(len(rows), 8)
        outcome = train(rows, ML)
        self.assertEqual((outcome.status, outcome.usable, outcome.pipeline), ("insufficient_data", False, None))
        self.assertIn("at least 24", outcome.reasons[0])
        self.assertIn("You have 8", outcome.reasons[0])

    def test_training_period_needs_both_outcomes(self):
        scores = [30 if i in (3, 5) else 90 for i in range(40)]  # sirf 2 fails
        reason = check_data(build_training_rows(single_area_points(scores), ML), ML)
        self.assertIn("at least 4 passed and 4 failed", reason)

    def test_test_period_needs_both_outcomes(self):
        scores = [90 if i % 2 == 0 else 30 for i in range(24)] + [90] * 9
        rows = build_training_rows(single_area_points(scores), ML)
        self.assertEqual(len(rows), 32)
        self.assertIn("cannot be tested fairly", check_data(rows, ML))

    def test_enough_data_passes_the_check(self):
        self.assertIsNone(check_data(build_training_rows(clean_points(), ML), ML))

    def test_split_is_chronological_and_never_shuffled(self):
        rows = build_training_rows(clean_points(), ML)
        train_rows, test_rows = split_chronological(rows, ML.test_fraction)
        self.assertEqual((len(train_rows), len(test_rows)), (43, 15))
        self.assertEqual(train_rows + test_rows, rows)


class TrainingTests(SimpleTestCase):
    def setUp(self):
        self.points = clean_points()
        self.outcome = train(build_training_rows(self.points, ML), ML)

    def test_a_clear_signal_gives_a_usable_model_with_honest_metrics(self):
        outcome = self.outcome
        self.assertEqual((outcome.status, outcome.usable, outcome.reasons), ("evaluated", True, []))
        self.assertEqual((outcome.n_rows, outcome.n_train, outcome.n_test), (58, 43, 15))
        metrics = outcome.metrics
        self.assertGreaterEqual(metrics["accuracy"], 0.99)
        self.assertGreaterEqual(metrics["roc_auc"], 0.99)
        self.assertLess(metrics["brier"], 0.1)
        self.assertLess(metrics["baseline_majority_accuracy"], 0.7)  # classes lagbhag barabar
        self.assertAlmostEqual(metrics["baseline_brier"], 0.25, places=1)
        self.assertEqual(len(metrics["coefficients"]), 8)

    def test_predictions_separate_the_strong_and_the_weak_topic(self):
        today = date(2026, 2, 1)
        strong = predict_probability(self.outcome.pipeline, prediction_features(self.points, STRONG, today, ML))
        weak = predict_probability(self.outcome.pipeline, prediction_features(self.points, WEAK, today, ML))
        self.assertGreater(strong, 0.7)
        self.assertLess(weak, 0.3)

    def test_training_is_deterministic(self):
        again = train(build_training_rows(clean_points(), ML), ML)
        self.assertEqual(again.metrics, self.outcome.metrics)

    def test_pipeline_is_scaler_plus_logistic_regression(self):
        self.assertEqual([name for name, _ in make_pipeline(ML).steps], ["scale", "model"])