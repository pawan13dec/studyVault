from datetime import date

from django.test import SimpleTestCase

from planner.services.month_view import build_month, parse_month, shift_month  # noqa: F401
from planner.services.periods import parse_iso_date, period_bounds
from planner.services.roadmaps import parse_step_lines


class PeriodTests(SimpleTestCase):
    def test_daily(self):
        self.assertEqual(period_bounds("daily", date(2026, 12, 12)), (date(2026, 12, 12), date(2026, 12, 12)))

    def test_weekly_runs_monday_to_sunday(self):
        # 12 Dec 2026 Saturday hai.
        week = (date(2026, 12, 7), date(2026, 12, 13))
        for day in (date(2026, 12, 7), date(2026, 12, 12), date(2026, 12, 13)):
            self.assertEqual(period_bounds("weekly", day), week)
        self.assertEqual(period_bounds("weekly", date(2026, 12, 14))[0], date(2026, 12, 14))

    def test_monthly_handles_month_lengths(self):
        self.assertEqual(period_bounds("monthly", date(2026, 12, 12)), (date(2026, 12, 1), date(2026, 12, 31)))
        self.assertEqual(period_bounds("monthly", date(2028, 2, 10)), (date(2028, 2, 1), date(2028, 2, 29)))
        self.assertEqual(period_bounds("monthly", date(2027, 2, 10)), (date(2027, 2, 1), date(2027, 2, 28)))

    def test_parse_iso_date(self):
        self.assertEqual(parse_iso_date("2026-12-31"), date(2026, 12, 31))
        for bad in ("", "bogus", "2026-13-01", None):
            self.assertIsNone(parse_iso_date(bad), bad)


class MonthParsingTests(SimpleTestCase):
    today = date(2026, 12, 12)

    def test_valid_month(self):
        self.assertEqual(parse_month("2026-03", self.today), (2026, 3))

    def test_invalid_months_fall_back_to_today(self):
        for bad in ("bogus", "2026-13", "2026-00", "1999-05", "2026", "", None, "2026-1-2"):
            self.assertEqual(parse_month(bad, self.today), (2026, 12), bad)

    def test_shift_month_crosses_year_boundaries(self):
        self.assertEqual(shift_month(2026, 12, 1), (2027, 1))
        self.assertEqual(shift_month(2026, 1, -1), (2025, 12))
        self.assertEqual(shift_month(2026, 6, 0), (2026, 6))


class StepLineTests(SimpleTestCase):
    def test_numbers_and_bullets_are_removed_but_real_titles_are_kept(self):
        raw = "1. Python Basics\n2) OOP\n- File handling\n* Exceptions\n•  Django\n\n   \n2026 plan\n10 Things\n3D modelling"
        self.assertEqual(
            parse_step_lines(raw),
            ["Python Basics", "OOP", "File handling", "Exceptions", "Django", "2026 plan", "10 Things", "3D modelling"],
        )

    def test_empty_input(self):
        self.assertEqual(parse_step_lines(""), [])
        self.assertEqual(parse_step_lines(None), [])
        self.assertEqual(parse_step_lines("  \n- \n"), [])