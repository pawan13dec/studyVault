from datetime import date

from django.test import TestCase

from analytics.models import StudySession
from guidance.services.patterns import study_patterns
from guidance.tests.helpers import WorldMixin
from learning.models import Subject
from planner.models import StudyTask

TODAY = date(2026, 12, 16)  # Wednesday


class PatternTests(WorldMixin, TestCase):
    def log(self, day, minutes, owner=None, **extra):
        return StudySession.objects.create(owner=owner or self.alice, studied_on=day, minutes=minutes, **extra)

    def test_no_data(self):
        patterns = study_patterns(self.alice, TODAY)
        self.assertFalse(patterns["has_data"])
        self.assertEqual((patterns["active_days"], patterns["best_weekday"], patterns["top_subject"], patterns["task_rate"]),
                         (0, None, None, None))

    def test_frequency_duration_and_weekday_pattern(self):
        java = Subject.objects.create(owner=self.alice, name="Java")
        self.log(date(2026, 12, 14), 30, subject=self.python)   # Monday
        self.log(date(2026, 12, 14), 20)                         # Monday, doosra session
        self.log(date(2026, 12, 15), 60, subject=self.python)   # Tuesday
        self.log(date(2026, 12, 9), 40, subject=java)           # Wednesday
        self.log(date(2026, 12, 8), 10)                          # Tuesday
        self.log(date(2026, 12, 15), 999, owner=self.bob)        # dusre user ka
        patterns = study_patterns(self.alice, TODAY)
        self.assertEqual((patterns["active_days"], patterns["total_minutes"], patterns["avg_per_active_day"]), (4, 160, 40))
        self.assertEqual(patterns["consistency_percent"], 14)
        self.assertEqual([(d["name"], d["minutes"]) for d in patterns["weekday_minutes"][:3]],
                         [("Mon", 50), ("Tue", 70), ("Wed", 40)])
        self.assertEqual(patterns["weekday_minutes"][1]["width"], 100)
        self.assertEqual(patterns["best_weekday"], "Tuesday")
        self.assertEqual(patterns["top_subject"], "Python")

    def test_best_weekday_needs_enough_active_days(self):
        self.log(date(2026, 12, 14), 30)
        self.log(date(2026, 12, 15), 60)
        patterns = study_patterns(self.alice, TODAY)
        self.assertEqual((patterns["active_days"], patterns["best_weekday"]), (2, None))

    def test_task_completion_rate_needs_enough_tasks(self):
        for index in range(3):
            StudyTask.objects.create(owner=self.alice, title=f"Done {index}", status="done", due_date=date(2026, 12, 10))
        StudyTask.objects.create(owner=self.alice, title="Open", due_date=date(2026, 12, 11))
        StudyTask.objects.create(owner=self.alice, title="Too old", due_date=date(2026, 10, 1))
        StudyTask.objects.create(owner=self.bob, title="Bob", status="done", due_date=date(2026, 12, 10))
        self.assertEqual(study_patterns(self.alice, TODAY)["task_rate"], {"total": 4, "done": 3, "percent": 75})
        self.assertIsNone(study_patterns(self.bob, TODAY)["task_rate"])  # sirf 1 task

    def test_quiz_improvement_is_none_without_enough_attempts(self):
        self.assertIsNone(study_patterns(self.alice, TODAY)["quiz_improvement"])