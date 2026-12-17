"""Weak area score (0-100): jitna zyada, utna kamzor. Prediction ya probability NAHI hai.

Har component 0 (strong) se 1 (weak) ke beech hota hai. Sirf wahi components ginte hain jinka evidence maujood hai,
aur weights un par renormalize hote hain (data na ho to area strong ya weak nahi maana jata).
"""
from dataclasses import dataclass, field

from .config import DEFAULT_CONFIG, GuidanceConfig
from .feature_engineering import AreaFeatures
from .text import plural


@dataclass(frozen=True)
class Assessment:
    features: AreaFeatures
    score: float
    confidence: str
    reasons: list = field(default_factory=list)
    components: dict = field(default_factory=dict)


def confidence_for(points: int, config: GuidanceConfig = DEFAULT_CONFIG) -> str:
    if points >= config.confidence_high_points:
        return "high"
    if points >= config.confidence_medium_points:
        return "medium"
    return "low"


def assess(f: AreaFeatures, config: GuidanceConfig = DEFAULT_CONFIG) -> Assessment | None:
    """None = bharosemand score banane layak data nahi hai."""
    if not f.has_performance_evidence or f.evidence_points < config.min_evidence_points:
        return None

    parts = []  # (name, weight, value 0..1, reason ya None)

    if f.quiz_attempts:
        recent_n = min(f.quiz_attempts, config.recent_quiz_count)
        value = 1 - f.quiz_recent_avg / 100
        parts.append((
            "quiz_recent", config.w_quiz_recent, value,
            f"Recent quiz average is {f.quiz_recent_avg:.0f}% (last {plural(recent_n, 'attempt')})" if value >= 0.4 else None,
        ))
        parts.append((
            "quiz_fail", config.w_quiz_fail, f.quiz_fail_rate,
            f"{f.quiz_fails} of {plural(f.quiz_attempts, 'quiz attempt')} below the pass mark" if f.quiz_fails else None,
        ))
    wrong_rate = f.quiz_wrong_rate
    if wrong_rate is not None:
        parts.append((
            "quiz_wrong", config.w_quiz_wrong, wrong_rate,
            f"{round(wrong_rate * 100)}% of the questions you answered were wrong" if wrong_rate >= config.wrong_rate_notable else None,
        ))

    share = f.card_difficult_share
    if share is not None and f.card_reviews_recent >= config.min_card_reviews:
        parts.append((
            "card_difficult", config.w_card_difficult, share,
            f"{f.card_difficult_recent} of {f.card_reviews_recent} flashcard reviews in the last "
            f"{config.review_window_days} days were rated Difficult" if share >= 0.4 else None,
        ))
    if f.cards_reviewed:
        value = min(1.0, f.card_lapses_per_card / config.lapses_cap)
        parts.append((
            "card_lapses", config.w_card_lapses, value,
            f"Flashcards here were forgotten {plural(f.card_lapses, 'time')}" if f.card_lapses else None,
        ))

    if f.iq_count:
        parts.append((
            "interview", config.w_interview, f.iq_needs_revision_share,
            f"{f.iq_needs_revision} of {plural(f.iq_count, 'interview question')} marked Needs revision" if f.iq_needs_revision else None,
        ))
    if f.note_count:
        parts.append((
            "notes", config.w_notes, f.note_needs_revision_share,
            f"{f.note_needs_revision} of {plural(f.note_count, 'note')} marked Needs revision" if f.note_needs_revision else None,
        ))

    total_weight = sum(weight for _, weight, _, _ in parts)
    if total_weight <= 0:
        return None
    score = round(100 * sum(weight * value for _, weight, value, _ in parts) / total_weight, 1)

    ranked = sorted(parts, key=lambda part: part[1] * part[2], reverse=True)  # sabse zyada asar pehle
    reasons = [reason for _, _, _, reason in ranked if reason][:4]
    return Assessment(
        features=f,
        score=score,
        confidence=confidence_for(f.evidence_points, config),
        reasons=reasons,
        components={name: round(value, 3) for name, _, value, _ in parts},
    )


def weak_areas(assessments: dict, config: GuidanceConfig = DEFAULT_CONFIG) -> list:
    weak = [item for item in assessments.values() if item.score >= config.weak_threshold]
    weak.sort(key=lambda item: (-item.score, -item.features.evidence_points, item.features.name))
    return weak[: config.max_weak]