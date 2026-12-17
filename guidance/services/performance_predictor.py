"""Per-user logistic regression: 'agli quiz attempt pass hogi?'. Pure ML (database nahi chhuta)."""
from dataclasses import dataclass, field

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from .ml_config import DEFAULT_ML, MLConfig
from .performance_features import FEATURE_NAMES


@dataclass
class TrainingOutcome:
    status: str  # "insufficient_data" | "evaluated"
    usable: bool = False
    reasons: list = field(default_factory=list)
    n_rows: int = 0
    n_train: int = 0
    n_test: int = 0
    metrics: dict = field(default_factory=dict)
    pipeline: object = None  # sirf usable model ke liye (saare rows par refit)


def make_pipeline(config: MLConfig = DEFAULT_ML) -> Pipeline:
    # penalty argument jaan-bujhkar nahi diya (sklearn 1.8 mein deprecate hua): default L2 hi chahiye.
    return Pipeline(
        [
            ("scale", StandardScaler()),
            ("model", LogisticRegression(C=config.regularization_c, max_iter=1000)),
        ]
    )


def split_chronological(rows: list, test_fraction: float) -> tuple[list, list]:
    """Rows pehle se time ke hisaab se hain: pehle hissa train, aakhri hissa test (shuffle nahi)."""
    cut = int(len(rows) * (1 - test_fraction))
    return rows[:cut], rows[cut:]


def check_data(rows: list, config: MLConfig = DEFAULT_ML) -> str | None:
    """None = data kaafi hai; warna seedhi bhasha mein wajah."""
    if len(rows) < config.min_rows:
        return (
            f"Need at least {config.min_rows} quiz attempts that have an earlier attempt in the same topic "
            f"or subject. You have {len(rows)}."
        )
    train_rows, test_rows = split_chronological(rows, config.test_fraction)
    passes = sum(row.y for row in train_rows)
    fails = len(train_rows) - passes
    if min(passes, fails) < config.min_class_train:
        return (
            f"Need at least {config.min_class_train} passed and {config.min_class_train} failed attempts "
            "in the training period, so the model can learn both outcomes."
        )
    test_passes = sum(row.y for row in test_rows)
    if test_passes == 0 or test_passes == len(test_rows):
        return "Your most recent attempts are all passes (or all fails), so the model cannot be tested fairly yet."
    return None


def judge(metrics: dict, config: MLConfig = DEFAULT_ML) -> tuple[bool, list]:
    """Model tab hi usable hai jab woh simple baselines ko harata hai."""
    reasons = []
    if metrics["roc_auc"] < config.min_auc:
        reasons.append(f"Its ranking quality (AUC {metrics['roc_auc']:.2f}) is below {config.min_auc:.2f}.")
    if metrics["accuracy"] < metrics["baseline_rule_accuracy"]:
        reasons.append("It is less accurate than the simple rule 'recent average vs pass mark'.")
    if metrics["accuracy"] < metrics["baseline_majority_accuracy"]:
        reasons.append("It is less accurate than always guessing your most common outcome.")
    if metrics["brier"] > metrics["baseline_brier"]:
        reasons.append("Its probabilities are less reliable than simply using your overall pass rate.")
    return (not reasons), reasons


def train(rows: list, config: MLConfig = DEFAULT_ML) -> TrainingOutcome:
    reason = check_data(rows, config)
    if reason:
        return TrainingOutcome(status="insufficient_data", reasons=[reason], n_rows=len(rows))

    train_rows, test_rows = split_chronological(rows, config.test_fraction)
    x_train = np.array([row.x for row in train_rows], dtype=float)
    y_train = np.array([row.y for row in train_rows])
    x_test = np.array([row.x for row in test_rows], dtype=float)
    y_test = np.array([row.y for row in test_rows])

    fitted = make_pipeline(config).fit(x_train, y_train)
    probabilities = fitted.predict_proba(x_test)[:, 1]
    predicted = (probabilities >= 0.5).astype(int)

    train_pass_rate = float(y_train.mean())
    majority = 1 if train_pass_rate >= 0.5 else 0
    rule_predictions = np.array([row.rule_pred for row in test_rows])
    metrics = {
        "accuracy": float(accuracy_score(y_test, predicted)),
        "roc_auc": float(roc_auc_score(y_test, probabilities)),
        "brier": float(brier_score_loss(y_test, probabilities)),
        "baseline_majority_accuracy": float(np.mean(y_test == majority)),
        "baseline_rule_accuracy": float(np.mean(y_test == rule_predictions)),
        "baseline_brier": float(np.mean((train_pass_rate - y_test) ** 2)),
        "test_pass_rate": float(y_test.mean()),
    }
    usable, reasons = judge(metrics, config)

    pipeline = None
    if usable:
        # Metrics holdout ke hain; deploy karne wala model saare rows par dobara fit hota hai (zyada data).
        all_x = np.vstack([x_train, x_test])
        all_y = np.concatenate([y_train, y_test])
        pipeline = make_pipeline(config).fit(all_x, all_y)
        coefficients = pipeline.named_steps["model"].coef_[0]
        metrics["coefficients"] = {name: round(float(value), 3) for name, value in zip(FEATURE_NAMES, coefficients)}

    return TrainingOutcome(
        status="evaluated",
        usable=usable,
        reasons=reasons,
        n_rows=len(rows),
        n_train=len(train_rows),
        n_test=len(test_rows),
        metrics=metrics,
        pipeline=pipeline,
    )


def predict_probability(pipeline, features: list) -> float:
    return float(pipeline.predict_proba(np.array([features], dtype=float))[0, 1])