"""Spaced repetition scheduler: SM-2 se inspired, par SIMPLIFIED aur khud ka.

Ye scientifically validated algorithm nahi hai. Neeche ke rules hi asli behaviour hain, aur tests inhe verify karte hain.

Ratings:
  difficult -> yaad nahi aaya / bahut mushkil: interval reset, ease kam, (agar pehle seekha tha) lapse +1
  medium    -> yaad aaya, thodi mehnat se: interval badhta hai
  easy      -> aasani se yaad aaya: interval zyada badhta hai, ease badhti hai
"""
from dataclasses import dataclass, fields, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

RATINGS = ("difficult", "medium", "easy")
DECIMAL_FIELDS = {"starting_ease", "min_ease", "max_ease", "ease_penalty", "ease_bonus", "easy_multiplier"}


@dataclass(frozen=True)
class SchedulerConfig:
    starting_ease: Decimal = Decimal("2.50")
    min_ease: Decimal = Decimal("1.30")
    max_ease: Decimal = Decimal("3.50")
    ease_penalty: Decimal = Decimal("0.20")      # difficult par ease itni ghatti hai
    ease_bonus: Decimal = Decimal("0.15")        # easy par ease itni badhti hai
    easy_multiplier: Decimal = Decimal("1.30")   # easy par interval ka extra gunak
    lapse_interval_days: int = 1                 # difficult ke baad agla review
    first_interval_days: int = 1                 # 1st successful review (medium)
    second_interval_days: int = 3                # 2nd successful review (medium)
    easy_first_interval_days: int = 3            # 1st successful review (easy)
    easy_second_interval_days: int = 7           # 2nd successful review (easy)
    max_interval_days: int = 365
    mastery_interval_days: int = 21              # interval itna ya zyada = mastered
    new_cards_per_day: int = 20


DEFAULT_CONFIG = SchedulerConfig()


def get_config() -> SchedulerConfig:
    """DEFAULT_CONFIG + settings.REVISION_SCHEDULER ke overrides (agar diye hon)."""
    overrides = getattr(settings, "REVISION_SCHEDULER", None) or {}
    valid = {field.name for field in fields(SchedulerConfig)}
    unknown = set(overrides) - valid
    if unknown:
        raise ImproperlyConfigured(f"Unknown REVISION_SCHEDULER keys: {', '.join(sorted(unknown))}")
    try:
        values = {
            key: Decimal(str(value)) if key in DECIMAL_FIELDS else int(value) for key, value in overrides.items()
        }
    except (ValueError, ArithmeticError) as error:
        raise ImproperlyConfigured(f"Invalid REVISION_SCHEDULER value: {error}")
    config = replace(DEFAULT_CONFIG, **values)
    validate_config(config)
    return config


def validate_config(config: SchedulerConfig) -> None:
    for field in fields(config):
        value = getattr(config, field.name)
        minimum = 0 if field.name == "new_cards_per_day" else 1
        if field.name in DECIMAL_FIELDS:
            if value <= 0:
                raise ImproperlyConfigured(f"REVISION_SCHEDULER {field.name} must be greater than 0.")
        elif value < minimum:
            raise ImproperlyConfigured(f"REVISION_SCHEDULER {field.name} must be at least {minimum}.")
    if config.max_interval_days > 3650:
        raise ImproperlyConfigured("REVISION_SCHEDULER max_interval_days cannot exceed 3650.")
    if not config.min_ease <= config.starting_ease <= config.max_ease:
        raise ImproperlyConfigured("REVISION_SCHEDULER needs min_ease <= starting_ease <= max_ease.")


@dataclass(frozen=True)
class CardState:
    interval_days: int
    ease: Decimal
    repetitions: int  # lagataar successful reviews (difficult par 0)
    lapses: int


@dataclass(frozen=True)
class Scheduled:
    state: CardState
    due_date: date
    is_lapse: bool


def _round(value: Decimal) -> int:
    return int(Decimal(value).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def schedule(state: CardState, rating: str, today: date, config: SchedulerConfig | None = None) -> Scheduled:
    """Pure function: state + rating -> naya state aur due date. Kuch mutate nahi hota."""
    config = config or get_config()
    if rating not in RATINGS:
        raise ValueError(f"Invalid rating: {rating!r}")

    if rating == "difficult":
        is_lapse = state.repetitions > 0  # naye card par difficult = lapse nahi
        new_state = CardState(
            interval_days=config.lapse_interval_days,
            ease=max(config.min_ease, state.ease - config.ease_penalty),
            repetitions=0,
            lapses=state.lapses + (1 if is_lapse else 0),
        )
    else:
        is_lapse = False
        easy = rating == "easy"
        repetitions = state.repetitions + 1
        ease = min(config.max_ease, state.ease + config.ease_bonus) if easy else state.ease
        if repetitions == 1:
            interval = config.easy_first_interval_days if easy else config.first_interval_days
        elif repetitions == 2:
            interval = config.easy_second_interval_days if easy else config.second_interval_days
        else:
            factor = ease * (config.easy_multiplier if easy else Decimal(1))
            # Kam se kam 1 din ka izafa, taaki interval kabhi atke nahi.
            interval = max(state.interval_days + 1, _round(Decimal(state.interval_days) * factor))
        new_state = CardState(min(interval, config.max_interval_days), ease, repetitions, state.lapses)

    return Scheduled(new_state, today + timedelta(days=new_state.interval_days), is_lapse)