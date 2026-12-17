from dataclasses import dataclass, field
from datetime import date, datetime

from django.utils import timezone

from .config import DEFAULT_CONFIG, GuidanceConfig
from .data_preprocessing import load_user_data
from .feature_engineering import build_features
from .revision_recommender import recommend
from .weak_topic_detector import assess, weak_areas


@dataclass
class Insights:
    now: datetime
    today: date
    features: dict
    assessments: dict
    weak: list
    revise: list
    areas_evaluated: int
    coverage: dict = field(default_factory=dict)


def build_insights(user, now: datetime | None = None, config: GuidanceConfig = DEFAULT_CONFIG) -> Insights:
    """Data -> features -> weak areas + revision list. Database mein kuch likhta nahi."""
    now = now or timezone.now()
    data = load_user_data(user, now, config)
    features = build_features(data, config)
    assessments = {}
    for key, area_features in features.items():
        assessment = assess(area_features, config)
        if assessment is not None:
            assessments[key] = assessment
    return Insights(
        now=now,
        today=data.today,
        features=features,
        assessments=assessments,
        weak=weak_areas(assessments, config),
        revise=recommend(features, assessments, data.today, config),
        areas_evaluated=len(assessments),
        coverage=data.coverage,
    )