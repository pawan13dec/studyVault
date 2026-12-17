"""Quiz history -> (features, target) rows. Har row ke features sirf us attempt se PEHLE ke data se bante hain."""
from dataclasses import dataclass
from datetime import date
from statistics import fmean

from .ml_config import DEFAULT_ML, MLConfig

FEATURE_NAMES = [
    "prior_attempts",
    "area_avg_all",
    "area_avg_recent",
    "area_last_score",
    "area_fail_rate",
    "days_since_last",
    "global_avg_recent",
    "last_minus_avg",
]

FEATURE_LABELS = {
    "prior_attempts": "Number of earlier attempts here",
    "area_avg_all": "Average of all earlier scores here",
    "area_avg_recent": "Average of the last few scores here",
    "area_last_score": "Most recent score here",
    "area_fail_rate": "Share of earlier attempts failed",
    "days_since_last": "Days since the last attempt here",
    "global_avg_recent": "Recent average across all your quizzes",
    "last_minus_avg": "Latest score compared with your average here",
}


@dataclass(frozen=True)
class AttemptPoint:
    area: tuple  # ("topic", id) ya ("subject", id)
    day: date
    score: float
    passed: bool
    passing: float = 60.0


@dataclass(frozen=True)
class TrainingRow:
    x: list
    y: int          # 1 = pass, 0 = fail
    day: date
    rule_pred: int  # baseline rule: recent average >= pass mark


def _features(history: list, everything: list, day: date, config: MLConfig) -> list:
    """history = isi area ke pehle ke attempts, everything = sabhi areas ke pehle ke attempts (chronological)."""
    scores = [point.score for point in history]
    average_all = fmean(scores)
    last = scores[-1]
    gap = (day - history[-1].day).days
    return [
        float(min(len(history), config.max_prior_attempts)),
        average_all,
        fmean(scores[-config.rule_recent_n:]),
        last,
        sum(1 for point in history if not point.passed) / len(history),
        float(min(max(0, gap), config.max_days_since)),
        fmean([point.score for point in everything][-config.global_recent_n:]),
        last - average_all,
    ]


def build_training_rows(points: list, config: MLConfig = DEFAULT_ML) -> list:
    """`points` purane se naye (chronological) hone chahiye. Jis attempt ke pehle usi area ka koi attempt nahi,
    uska row nahi banta (features ka matlab hi nahi hota)."""
    rows = []
    by_area: dict = {}
    everything: list = []
    for point in points:
        history = by_area.setdefault(point.area, [])
        if history:
            x = _features(history, everything, point.day, config)
            rows.append(
                TrainingRow(x=x, y=int(point.passed), day=point.day, rule_pred=int(x[2] >= point.passing))
            )
        history.append(point)
        everything.append(point)
    return rows


def prediction_features(points: list, area: tuple, today: date, config: MLConfig = DEFAULT_ML):
    """Agle attempt ke liye features (aaj tak ke data se). Kam attempts ho to None."""
    history = [point for point in points if point.area == area]
    if len(history) < config.predict_min_attempts:
        return None
    return _features(history, points, today, config)