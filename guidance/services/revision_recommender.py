"""Revision priority (0-100): kaun sa area ab dobara dekhna chahiye.

priority = 100 * (0.40*weakness + 0.25*staleness + 0.20*backlog + 0.15*flagged)
  weakness  = weak-area score / 100 (evaluate na hua ho to 0)
  staleness = last activity ko kitne din hue / stale_days (max 1)
  backlog   = overdue flashcards / backlog_cap (max 1)
  flagged   = "Needs revision" wale notes + interview questions ka share
"""
from dataclasses import dataclass, field
from datetime import date

from .config import DEFAULT_CONFIG, GuidanceConfig
from .feature_engineering import AreaFeatures
from .text import plural
from .weak_topic_detector import confidence_for


@dataclass(frozen=True)
class RevisionItem:
    features: AreaFeatures
    priority: float
    confidence: str
    reasons: list = field(default_factory=list)


def recommend(features: dict, assessments: dict, today: date, config: GuidanceConfig = DEFAULT_CONFIG) -> list:
    items = []
    for key, f in features.items():
        if not (f.card_count or f.iq_count or f.note_count or f.quiz_attempts):
            continue  # revise karne layak kuch juda hi nahi

        assessment = assessments.get(key)
        weakness = assessment.score / 100 if assessment else 0.0

        reference = f.last_activity or f.anchor_date
        days = max(0, (today - reference).days) if reference else 0
        staleness = min(1.0, days / config.stale_days)

        backlog = min(1.0, f.card_overdue / config.backlog_cap)

        flagged_total = f.iq_count + f.note_count
        flagged_count = f.iq_needs_revision + f.note_needs_revision
        flagged = flagged_count / flagged_total if flagged_total else 0.0

        priority = round(
            100 * (config.r_weakness * weakness + config.r_stale * staleness + config.r_backlog * backlog + config.r_flagged * flagged),
            1,
        )
        if priority < config.revise_threshold:
            continue

        contributions = []  # (asar, wajah)
        if assessment and assessment.score >= config.weak_threshold:
            contributions.append((config.r_weakness * weakness, f"Flagged as a weak area (score {assessment.score:.0f}/100)"))
        if f.card_overdue:
            contributions.append((config.r_backlog * backlog, f"{plural(f.card_overdue, 'flashcard')} due for review"))
        if flagged_count:
            contributions.append((config.r_flagged * flagged, f"{plural(flagged_count, 'item')} marked Needs revision (notes or interview questions)"))
        if days >= 7:
            text = f"Last study activity was {days} days ago" if f.last_activity else f"No study activity recorded for {days} days"
            contributions.append((config.r_stale * staleness, text))
        contributions.sort(key=lambda pair: pair[0], reverse=True)

        items.append(
            RevisionItem(
                features=f,
                priority=priority,
                confidence=confidence_for(f.evidence_points, config),
                reasons=[text for _, text in contributions][:4],
            )
        )
    items.sort(key=lambda item: (-item.priority, item.features.name))
    return items[: config.max_revise]