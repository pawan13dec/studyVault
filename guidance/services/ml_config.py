"""ML aur plan ke saare numbers ek jagah (practical choices, scientifically validated nahi)."""
from dataclasses import dataclass


@dataclass(frozen=True)
class MLConfig:
    model_name: str = "quiz_pass_predictor"
    algorithm: str = "logistic_regression"
    feature_version: str = "qf-1"

    # --- Training eligibility
    min_rows: int = 24            # aise attempts jinke pehle usi area ka koi attempt ho
    test_fraction: float = 0.25   # sabse naye 25% rows test ke liye (time ke hisaab se)
    min_class_train: int = 4      # training mein pass aur fail dono kam se kam itne
    regularization_c: float = 1.0

    # --- Model acceptance (baselines se compare)
    min_auc: float = 0.60

    # --- Features
    rule_recent_n: int = 3
    global_recent_n: int = 5
    max_prior_attempts: int = 20
    max_days_since: int = 90

    # --- Predictions
    predict_min_attempts: int = 2     # model prediction ke liye area mein itne attempts
    fallback_min_attempts: int = 3    # trend estimate ke liye itne
    trend_margin: float = 5.0         # pass mark se +-5 points "near" hai
    round_to_percent: int = 5
    min_shown_percent: int = 5
    max_shown_percent: int = 95

    keep_versions: int = 10

    # --- Study plan
    plan_days: int = 7
    min_capacity: int = 15
    max_capacity: int = 600
    default_task_minutes: int = 30
    weak_minutes: int = 30
    revise_minutes: int = 20
    next_topic_minutes: int = 30
    minutes_per_card: float = 0.5
    min_card_block: int = 5
    max_card_block: int = 20
    max_area_items: int = 6
    next_topic_items: int = 2


DEFAULT_ML = MLConfig()