import hashlib
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase

from assessments.models import QuizAttempt
from guidance.models import ModelVersion
from guidance.services.ml_config import DEFAULT_ML
from guidance.services.model_registry import load_active_model, predict_areas, train_and_register
from guidance.services.performance_features import FEATURE_NAMES
from guidance.tests.helpers import PrivateStorageMixin, WorldMixin
from learning.models import Topic

Status = ModelVersion.Status


class RegistryTests(PrivateStorageMixin, WorldMixin, TestCase):
    def add_attempts(self, topic, scores):
        for index, score in enumerate(scores):
            QuizAttempt.objects.create(
                owner=self.alice, quiz_title="Q", status="submitted", score_percent=Decimal(score),
                passing_score_percent=60, submitted_at=self.now - timedelta(days=len(scores) - index),
                subject=self.python, topic=topic,
            )

    def test_insufficient_data_trains_nothing(self):
        report = train_and_register(self.alice, self.now)
        self.assertEqual((report.status, report.version), ("insufficient_data", None))
        self.assertIn("at least 24", report.reasons[0])
        self.assertEqual(ModelVersion.objects.count(), 0)

    def test_training_activates_a_version_with_a_verified_file(self):
        self.make_clean_attempts()
        report = train_and_register(self.alice, self.now)
        self.assertEqual(report.status, "activated")
        version = report.version
        self.assertEqual(
            (version.version, version.status, version.n_rows, version.n_train, version.n_test), (1, "active", 58, 43, 15)
        )
        self.assertEqual((version.name, version.algorithm), ("quiz_pass_predictor", "logistic_regression"))
        self.assertEqual(version.feature_names, list(FEATURE_NAMES))
        self.assertGreaterEqual(version.metrics["accuracy"], 0.99)
        self.assertTrue(version.file.name.startswith(f"ml_models/user_{self.alice.pk}/"))
        handle = version.file.open("rb")
        try:
            payload = handle.read()
        finally:
            handle.close()
        self.assertEqual(hashlib.sha256(payload).hexdigest(), version.sha256)

    def test_retraining_retires_the_previous_version(self):
        self.make_clean_attempts()
        train_and_register(self.alice, self.now)
        train_and_register(self.alice, self.now)
        statuses = dict(ModelVersion.objects.values_list("version", "status"))
        self.assertEqual(statuses, {1: "retired", 2: "active"})

    def test_an_unreliable_model_is_recorded_but_never_activated(self):
        self.make_clean_attempts()
        train_and_register(self.alice, self.now)
        impossible = replace(DEFAULT_ML, min_auc=1.01)  # AUC kabhi 1.01 nahi hota
        report = train_and_register(self.alice, self.now, impossible)
        self.assertEqual(report.status, "rejected")
        rejected = report.version
        self.assertEqual((rejected.version, rejected.status), (2, "rejected"))
        self.assertFalse(rejected.file)
        self.assertTrue(rejected.notes)
        self.assertEqual(ModelVersion.objects.get(version=1).status, Status.ACTIVE)  # purana model chalta rahe

    def test_old_versions_are_pruned_but_the_active_one_survives(self):
        self.make_clean_attempts()
        config = replace(DEFAULT_ML, keep_versions=2)
        for _ in range(4):
            train_and_register(self.alice, self.now, config)
        self.assertEqual(sorted(ModelVersion.objects.values_list("version", flat=True)), [3, 4])
        self.assertEqual(ModelVersion.objects.get(status=Status.ACTIVE).version, 4)

    def test_load_active_model_and_tamper_detection(self):
        self.make_clean_attempts()
        version = train_and_register(self.alice, self.now).version
        loaded, problem = load_active_model(self.alice)
        self.assertEqual((loaded.version.pk, problem), (version.pk, ""))
        self.assertEqual(loaded.pipeline.predict_proba([[5, 80.0, 80.0, 80.0, 0.0, 1, 60.0, 0.0]]).shape, (1, 2))

        with open(version.file.path, "wb") as handle:
            handle.write(b"not the model you trained")
        loaded, problem = load_active_model(self.alice)
        self.assertIsNone(loaded)
        self.assertIn("integrity check", problem)

    def test_missing_file_is_reported_not_crashed(self):
        self.make_clean_attempts()
        version = train_and_register(self.alice, self.now).version
        version.file.storage.delete(version.file.name)
        loaded, problem = load_active_model(self.alice)
        self.assertIsNone(loaded)
        self.assertIn("missing", problem)

    def test_no_model_means_no_loaded_model(self):
        self.assertEqual(load_active_model(self.alice), (None, ""))


class PredictionTests(PrivateStorageMixin, WorldMixin, TestCase):
    def test_model_predictions_rank_the_weak_topic_first(self):
        strong, weak = self.make_clean_attempts()
        train_and_register(self.alice, self.now)
        result = predict_areas(self.alice, self.now)
        self.assertEqual([item.name for item in result.predictions], ["Weak topic", "Strong topic"])
        weak_item, strong_item = result.predictions
        self.assertEqual((weak_item.method, weak_item.subject_name, weak_item.attempts), ("model", "Python", 30))
        self.assertLessEqual(weak_item.probability, 30)
        self.assertGreaterEqual(strong_item.probability, 70)
        for item in result.predictions:
            self.assertEqual(item.probability % 5, 0)
            self.assertTrue(5 <= item.probability <= 95)  # kabhi 0% ya 100% nahi
        self.assertIsNotNone(result.version)

    def test_without_a_model_areas_fall_back_to_a_trend(self):
        low = Topic.objects.create(owner=self.alice, course=self.course, title="Low topic")
        high = Topic.objects.create(owner=self.alice, course=self.course, title="High topic")
        thin = Topic.objects.create(owner=self.alice, course=self.course, title="Thin topic")
        RegistryTests.add_attempts(self, low, [30, 40, 50])
        RegistryTests.add_attempts(self, high, [80, 85, 90])
        RegistryTests.add_attempts(self, thin, [20, 20])  # sirf 2 attempts
        result = predict_areas(self.alice, self.now)
        self.assertIsNone(result.version)
        self.assertEqual([(item.name, item.method, item.outlook, item.probability) for item in result.predictions],
                         [("Low topic", "trend", "below", None), ("High topic", "trend", "above", None)])
        self.assertEqual(result.skipped_areas, 1)

    def test_a_trend_near_the_pass_mark(self):
        topic = Topic.objects.create(owner=self.alice, course=self.course, title="Borderline")
        RegistryTests.add_attempts(self, topic, [58, 60, 62])
        self.assertEqual(predict_areas(self.alice, self.now).predictions[0].outlook, "near")

    def test_unlinked_attempts_are_not_predicted(self):
        QuizAttempt.objects.create(owner=self.alice, quiz_title="Q", status="submitted", score_percent=Decimal(10),
                                   submitted_at=self.now)
        result = predict_areas(self.alice, self.now)
        self.assertEqual((result.predictions, result.skipped_areas), ([], 0))

    def test_users_never_share_models_or_data(self):
        self.make_clean_attempts()
        train_and_register(self.alice, self.now)
        report = train_and_register(self.bob, self.now)
        self.assertEqual(report.status, "insufficient_data")
        result = predict_areas(self.bob, self.now)
        self.assertEqual((result.predictions, result.version), ([], None))
        self.assertFalse(ModelVersion.objects.filter(owner=self.bob).exists())