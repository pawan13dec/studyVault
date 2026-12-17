from dataclasses import replace
from datetime import date
from decimal import Decimal

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings

from revision.services.scheduler import DEFAULT_CONFIG, CardState, get_config, schedule

TODAY = date(2026, 12, 14)


def new_state():
    return CardState(0, Decimal("2.50"), 0, 0)


def run(*ratings, state=None):
    """Ratings ek ke baad ek lagao. Har step ka (interval, ease, repetitions, lapses) return karta hai."""
    state = state or new_state()
    steps = []
    for rating in ratings:
        state = schedule(state, rating, TODAY, DEFAULT_CONFIG).state
        steps.append((state.interval_days, str(state.ease), state.repetitions, state.lapses))
    return steps


class IntervalGrowthTests(SimpleTestCase):
    def test_repeated_medium_grows_1_3_then_multiplies_by_ease(self):
        intervals = [step[0] for step in run("medium", "medium", "medium", "medium", "medium")]
        self.assertEqual(intervals, [1, 3, 8, 20, 50])  # 3*2.5=7.5 -> 8 (half up)

    def test_medium_keeps_ease_unchanged(self):
        self.assertEqual({step[1] for step in run("medium", "medium", "medium")}, {"2.50"})

    def test_repeated_easy_grows_faster_and_raises_ease(self):
        steps = run("easy", "easy", "easy")
        self.assertEqual([step[0] for step in steps], [3, 7, 27])  # 7 * (2.95 * 1.3) = 26.8 -> 27
        self.assertEqual([step[1] for step in steps], ["2.65", "2.80", "2.95"])

    def test_due_date_is_today_plus_interval(self):
        self.assertEqual(schedule(new_state(), "medium", TODAY, DEFAULT_CONFIG).due_date, date(2026, 12, 15))
        self.assertEqual(schedule(new_state(), "easy", TODAY, DEFAULT_CONFIG).due_date, date(2026, 12, 17))

    def test_interval_always_grows_by_at_least_one_day(self):
        low_ease = CardState(1, Decimal("1.30"), 2, 0)  # 1 * 1.3 = 1.3 -> 1, par kam se kam 2 hona chahiye
        self.assertEqual(schedule(low_ease, "medium", TODAY, DEFAULT_CONFIG).state.interval_days, 2)
        self.assertEqual(schedule(CardState(2, Decimal("1.30"), 3, 0), "medium", TODAY, DEFAULT_CONFIG).state.interval_days, 3)

    def test_interval_is_capped_at_the_maximum(self):
        state = CardState(300, Decimal("2.50"), 5, 0)
        result = schedule(state, "medium", TODAY, DEFAULT_CONFIG)
        self.assertEqual(result.state.interval_days, 365)
        self.assertEqual((result.due_date - TODAY).days, 365)


class DifficultTests(SimpleTestCase):
    def test_difficult_on_a_learned_card_is_a_lapse(self):
        state = CardState(8, Decimal("2.50"), 3, 0)
        result = schedule(state, "difficult", TODAY, DEFAULT_CONFIG)
        self.assertEqual(
            (result.state.interval_days, result.state.ease, result.state.repetitions, result.state.lapses),
            (1, Decimal("2.30"), 0, 1),
        )
        self.assertTrue(result.is_lapse)
        self.assertEqual(result.due_date, date(2026, 12, 15))

    def test_difficult_on_a_new_card_is_not_a_lapse(self):
        result = schedule(new_state(), "difficult", TODAY, DEFAULT_CONFIG)
        self.assertEqual((result.state.interval_days, result.state.lapses, result.is_lapse), (1, 0, False))
        self.assertEqual(result.state.ease, Decimal("2.30"))

    def test_ease_never_drops_below_the_minimum(self):
        steps = run("difficult", "difficult", "difficult", "difficult", "difficult", "difficult")
        self.assertEqual([step[1] for step in steps][-3:], ["1.30", "1.30", "1.30"])
        self.assertEqual(schedule(CardState(1, Decimal("1.35"), 0, 0), "difficult", TODAY, DEFAULT_CONFIG).state.ease, Decimal("1.30"))

    def test_ease_never_exceeds_the_maximum(self):
        state = CardState(10, Decimal("3.45"), 3, 0)
        self.assertEqual(schedule(state, "easy", TODAY, DEFAULT_CONFIG).state.ease, Decimal("3.50"))

    def test_after_a_lapse_the_climb_starts_again(self):
        steps = run("medium", "medium", "medium", "difficult", "medium", "medium")
        self.assertEqual([step[0] for step in steps], [1, 3, 8, 1, 1, 3])
        self.assertEqual(steps[3][3], 1)  # ek lapse

    def test_easy_then_difficult_counts_a_lapse_and_lowers_ease(self):
        steps = run("easy", "difficult")
        self.assertEqual(steps[1], (1, "2.45", 0, 1))


class PurityAndValidationTests(SimpleTestCase):
    def test_schedule_does_not_mutate_its_input(self):
        state = CardState(8, Decimal("2.50"), 3, 0)
        schedule(state, "easy", TODAY, DEFAULT_CONFIG)
        self.assertEqual(state, CardState(8, Decimal("2.50"), 3, 0))

    def test_invalid_rating_raises(self):
        for bad in ("again", "", None, "EASY"):
            with self.assertRaises(ValueError):
                schedule(new_state(), bad, TODAY, DEFAULT_CONFIG)

    def test_custom_config_changes_the_result(self):
        config = replace(DEFAULT_CONFIG, first_interval_days=2, max_interval_days=10)
        self.assertEqual(schedule(new_state(), "medium", TODAY, config).state.interval_days, 2)
        capped = schedule(CardState(8, Decimal("2.50"), 3, 0), "medium", TODAY, config)
        self.assertEqual(capped.state.interval_days, 10)


class ConfigTests(SimpleTestCase):
    def test_defaults(self):
        self.assertEqual(get_config(), DEFAULT_CONFIG)

    @override_settings(REVISION_SCHEDULER={"max_interval_days": 30, "ease_bonus": "0.10", "new_cards_per_day": 5})
    def test_settings_override_defaults(self):
        config = get_config()
        self.assertEqual((config.max_interval_days, config.ease_bonus, config.new_cards_per_day), (30, Decimal("0.10"), 5))
        self.assertEqual(config.mastery_interval_days, 21)  # baaki defaults

    def test_bad_settings_are_rejected(self):
        bad_values = [
            {"nonsense_key": 1},
            {"max_interval_days": 0},
            {"max_interval_days": 5000},
            {"ease_bonus": "-1"},
            {"min_ease": 4},
            {"first_interval_days": "abc"},
        ]
        for value in bad_values:
            with override_settings(REVISION_SCHEDULER=value):
                with self.assertRaises(ImproperlyConfigured, msg=value):
                    get_config()

    @override_settings(REVISION_SCHEDULER={"new_cards_per_day": 0})
    def test_zero_new_cards_per_day_is_allowed(self):
        self.assertEqual(get_config().new_cards_per_day, 0)