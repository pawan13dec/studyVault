"""Model ko train karke ModelVersion mein save karna, verify karke load karna, aur predictions banana."""
import hashlib
import io
from dataclasses import dataclass, field
from statistics import fmean

import joblib
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from assessments.models import QuizAttempt
from learning.models import Subject, Topic

from ..models import ModelVersion
from .config import DEFAULT_CONFIG as GUIDANCE
from .ml_config import DEFAULT_ML, MLConfig
from .performance_features import FEATURE_NAMES, AttemptPoint, build_training_rows, prediction_features
from .performance_predictor import predict_probability, train

Status = ModelVersion.Status


# --------------------------------------------------------------------------- Data
def build_points(user, limit: int) -> list:
    """User ke submitted quiz attempts (purane se naye). Sirf user ka apna data."""
    rows = list(
        QuizAttempt.objects.filter(
            owner=user, status=QuizAttempt.Status.SUBMITTED, score_percent__isnull=False, submitted_at__isnull=False
        )
        .order_by("-submitted_at", "-pk")
        .values("topic_id", "subject_id", "score_percent", "passing_score_percent", "submitted_at")[:limit]
    )
    rows.reverse()
    points = []
    for row in rows:
        if row["topic_id"]:
            area = ("topic", row["topic_id"])
        elif row["subject_id"]:
            area = ("subject", row["subject_id"])
        else:
            continue  # kisi se linked nahi: area nahi
        score = min(100.0, max(0.0, float(row["score_percent"])))
        passing = float(row["passing_score_percent"] or 60)
        points.append(AttemptPoint(area, timezone.localtime(row["submitted_at"]).date(), score, score >= passing, passing))
    return points


# --------------------------------------------------------------------------- Training
@dataclass
class TrainingReport:
    status: str  # "insufficient_data" | "activated" | "rejected"
    version: ModelVersion | None
    reasons: list = field(default_factory=list)
    rows_available: int = 0
    rows_needed: int = 0


def prune_versions(user, config: MLConfig) -> None:
    keep = list(
        ModelVersion.objects.filter(owner=user, name=config.model_name)
        .order_by("-version")
        .values_list("pk", flat=True)[: config.keep_versions]
    )
    (
        ModelVersion.objects.filter(owner=user, name=config.model_name)
        .exclude(pk__in=keep)
        .exclude(status=Status.ACTIVE)  # active version kabhi nahi hatta
        .delete()
    )


@transaction.atomic
def train_and_register(user, now=None, ml_config: MLConfig = DEFAULT_ML) -> TrainingReport:
    now = now or timezone.now()
    points = build_points(user, GUIDANCE.max_quiz_rows)
    rows = build_training_rows(points, ml_config)
    outcome = train(rows, ml_config)
    if outcome.status == "insufficient_data":
        return TrainingReport("insufficient_data", None, outcome.reasons, len(rows), ml_config.min_rows)

    latest = ModelVersion.objects.filter(owner=user, name=ml_config.model_name).aggregate(m=Max("version"))["m"] or 0
    if outcome.usable:
        ModelVersion.objects.filter(owner=user, name=ml_config.model_name, status=Status.ACTIVE).update(
            status=Status.RETIRED
        )
    version = ModelVersion(
        owner=user,
        name=ml_config.model_name,
        version=latest + 1,
        algorithm=ml_config.algorithm,
        feature_version=ml_config.feature_version,
        feature_names=list(FEATURE_NAMES),
        status=Status.ACTIVE if outcome.usable else Status.REJECTED,
        trained_at=now,
        n_rows=outcome.n_rows,
        n_train=outcome.n_train,
        n_test=outcome.n_test,
        metrics=outcome.metrics,
        notes=outcome.reasons,
    )
    if outcome.usable:
        buffer = io.BytesIO()
        joblib.dump(outcome.pipeline, buffer)
        payload = buffer.getvalue()
        version.sha256 = hashlib.sha256(payload).hexdigest()
        version.file.save(f"{ml_config.model_name}_v{version.version}.joblib", ContentFile(payload), save=False)
    version.save()
    prune_versions(user, ml_config)
    return TrainingReport(
        "activated" if outcome.usable else "rejected", version, outcome.reasons, len(rows), ml_config.min_rows
    )


# --------------------------------------------------------------------------- Loading
@dataclass(frozen=True)
class LoadedModel:
    version: ModelVersion
    pipeline: object


def load_active_model(user, ml_config: MLConfig = DEFAULT_ML) -> tuple[LoadedModel | None, str]:
    """(model, problem). Checksum match na ho to file load hi nahi hoti (joblib pickle hai)."""
    version = ModelVersion.objects.filter(owner=user, name=ml_config.model_name, status=Status.ACTIVE).first()
    if version is None or not version.file:
        return None, ""
    try:
        handle = version.file.open("rb")
        try:
            payload = handle.read()
        finally:
            handle.close()
    except OSError:
        return None, "The saved model file is missing. Train the model again."
    if hashlib.sha256(payload).hexdigest() != version.sha256:
        return None, "The saved model file failed its integrity check, so it was not loaded. Train the model again."
    try:
        pipeline = joblib.load(io.BytesIO(payload))
    except Exception:  # noqa: BLE001  (kharab/purani file ko crash nahi banne dena)
        return None, "The saved model could not be read. Train the model again."
    return LoadedModel(version, pipeline), ""


# --------------------------------------------------------------------------- Predictions
@dataclass(frozen=True)
class AreaPrediction:
    area: tuple
    kind: str
    name: str
    subject_name: str
    attempts: int
    last_score: float
    recent_avg: float
    passing: float
    method: str  # "model" | "trend"
    probability: int | None = None  # percent (sirf model)
    outlook: str | None = None      # "above" / "near" / "below" (sirf trend)


@dataclass
class PredictionSet:
    predictions: list
    skipped_areas: int
    version: ModelVersion | None
    problem: str = ""


def _area_names(user, areas) -> dict:
    topic_ids = [identifier for kind, identifier in areas if kind == "topic"]
    subject_ids = [identifier for kind, identifier in areas if kind == "subject"]
    names = {}
    for row in Topic.objects.filter(owner=user, pk__in=topic_ids).values("id", "title", "course__subject__name"):
        names[("topic", row["id"])] = (row["title"], row["course__subject__name"] or "")
    for row in Subject.objects.filter(owner=user, pk__in=subject_ids).values("id", "name"):
        names[("subject", row["id"])] = (row["name"], row["name"])
    return names


def _shown_percent(probability: float, config: MLConfig) -> int:
    step = config.round_to_percent
    value = int(round(probability * 100 / step) * step)
    return max(config.min_shown_percent, min(config.max_shown_percent, value))


def predict_areas(user, now=None, ml_config: MLConfig = DEFAULT_ML, points=None) -> PredictionSet:
    now = now or timezone.now()
    today = timezone.localdate(now)
    points = points if points is not None else build_points(user, GUIDANCE.max_quiz_rows)
    loaded, problem = load_active_model(user, ml_config)

    by_area: dict = {}
    for point in points:
        by_area.setdefault(point.area, []).append(point)
    names = _area_names(user, list(by_area))

    predictions, skipped = [], 0
    for area, history in by_area.items():
        attempts = len(history)
        label = names.get(area)
        if label is None:
            skipped += 1
            continue
        recent_avg = fmean([point.score for point in history][-ml_config.rule_recent_n:])
        common = dict(
            area=area, kind=area[0], name=label[0], subject_name=label[1], attempts=attempts,
            last_score=history[-1].score, recent_avg=recent_avg, passing=history[-1].passing,
        )
        if loaded is not None and attempts >= ml_config.predict_min_attempts:
            features = prediction_features(points, area, today, ml_config)
            probability = predict_probability(loaded.pipeline, features)
            predictions.append(
                AreaPrediction(**common, method="model", probability=_shown_percent(probability, ml_config))
            )
        elif attempts >= ml_config.fallback_min_attempts:
            passing = common["passing"]
            if recent_avg >= passing + ml_config.trend_margin:
                outlook = "above"
            elif recent_avg < passing - ml_config.trend_margin:
                outlook = "below"
            else:
                outlook = "near"
            predictions.append(AreaPrediction(**common, method="trend", outlook=outlook))
        else:
            skipped += 1

    predictions.sort(key=lambda item: (0, item.probability) if item.method == "model" else (1, item.recent_avg))
    return PredictionSet(predictions, skipped, loaded.version if loaded else None, problem)