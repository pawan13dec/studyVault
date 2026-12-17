"""Guidance ke saare numbers ek jagah. Ye maine chune hain, scientifically validated nahi hain.
Badalna ho to sirf yahan badlo (aur algorithm_version bhi badhao)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class GuidanceConfig:
    algorithm_version: str = "rules-1"

    # --- Data window
    review_window_days: int = 60       # flashcard reviews / interview practice ke "recent" rates
    recent_quiz_count: int = 3         # "recent quiz average" = last itne attempts
    max_quiz_rows: int = 2000          # sabse naye itne quiz attempts hi load hote hain
    min_card_reviews: int = 3          # itne reviews se kam hon to difficult-share par bharosa nahi

    # --- Weak area (0-100). Evidence available hone par hi component ginta hai, weights renormalize hote hain.
    w_quiz_recent: float = 0.35
    w_quiz_fail: float = 0.10
    w_quiz_wrong: float = 0.10
    w_card_difficult: float = 0.20
    w_card_lapses: float = 0.10
    w_interview: float = 0.10
    w_notes: float = 0.05
    lapses_cap: float = 2.0            # card ke 2+ lapses = full weak
    wrong_rate_notable: float = 0.4    # itni galat-rate par wajah dikhti hai
    weak_threshold: float = 55.0
    min_evidence_points: int = 2
    max_weak: int = 8

    # --- Confidence (evidence points se)
    confidence_medium_points: int = 3
    confidence_high_points: int = 8

    # --- Revision priority (0-100)
    r_weakness: float = 0.40
    r_stale: float = 0.25
    r_backlog: float = 0.20
    r_flagged: float = 0.15
    stale_days: int = 30               # itne din bina activity = full stale
    backlog_cap: int = 10              # itne overdue cards = full backlog
    revise_threshold: float = 30.0
    max_revise: int = 8

    # --- Recommendations
    dismiss_cooldown_days: int = 14
    keep_runs: int = 20


DEFAULT_CONFIG = GuidanceConfig()