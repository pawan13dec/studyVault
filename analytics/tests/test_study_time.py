from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from analytics.formatting import format_minutes
from analytics.models import StudySession
from analytics.services import study_time
from analytics.services.study_time import compute_streaks
from assessments.models import QuizAttempt
from interview.models import InterviewQuestion, PracticeRecord
from learning.models import Course, Subject, Topic
from planner.models import StudyTask
from revision.models import Flashcard, ReviewRecord

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


class FormatMinutesTests(SimpleTestCase):
    def test_formats(self):
        self.assertEqual([format_minutes(m) for m in (0, None, 45, 60, 75, 120, 605)], ["0m", "0m", "45m", "1h", "1h 15m", "2h", "10h 05m"])


class StreakTests(SimpleTestCase):
    today = date(2026, 12, 14)

    def days(self, *offsets):
        return {self.today - timedelta(days=offset) for offset in offsets}

    def test_no_activity(self):
        self.assertEqual(compute_streaks(set(), self.today), (0, 0))

    def test_current_streak_counts_back_from_today(self):
        self.assertEqual(compute_streaks(self.days(0, 1, 2, 5), self.today), (3, 3))

    def test_streak_survives_until_the_day_ends(self):
        self.assertEqual(compute_streaks(self.days(1, 2), self.today), (2, 2))  # aaj abhi kuch nahi kiya

    def test_streak_is_broken_after_a_missed_day(self):
        self.assertEqual(compute_streaks(self.days(2, 3), self.today), (0, 2))

    def test_longest_streak_can_be_in_the_past(self):
        self.assertEqual(compute_streaks(self.days(0, 10, 11, 12, 13, 14), self.today), (1, 5))

    def test_future_days_are_ignored(self):
        self.assertEqual(compute_streaks({self.today + timedelta(days=1)}, self.today), (0, 0))


class StudyTimeTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.today = timezone.localdate()

    def log(self, owner, minutes, day, **extra):
        return StudySession.objects.create(owner=owner, studied_on=day, minutes=minutes, **extra)


class SeriesTests(StudyTimeTestCase):
    wednesday = date(2026, 12, 16)

    def test_totals_use_calendar_week_and_month(self):
        self.log(self.alice, 25, date(2026, 12, 16))   # aaj
        self.log(self.alice, 30, date(2026, 12, 14))   # is hafte (Monday)
        self.log(self.alice, 20, date(2026, 12, 13))   # pichhla hafta, isi mahine
        self.log(self.alice, 10, date(2026, 11, 30))   # pichhla mahina
        self.log(self.bob, 999, date(2026, 12, 16))
        StudySession.objects.create(owner=self.alice, source="timer", started_at=timezone.now(), studied_on=self.wednesday)  # chalta timer
        totals = study_time.study_totals(self.alice, self.wednesday)
        self.assertEqual((totals["today"], totals["week"], totals["month"], totals["all_time"]), (25, 55, 75, 85))
        self.assertEqual((totals["all_time_hours"], totals["week_label"]), (1.4, "55m"))

    def test_totals_for_a_user_with_no_sessions(self):
        totals = study_time.study_totals(self.alice, self.wednesday)
        self.assertEqual((totals["all_time"], totals["today_label"], totals["all_time_hours"]), (0, "0m", 0.0))

    def test_daily_series_fills_missing_days(self):
        self.log(self.alice, 25, date(2026, 12, 16))
        self.log(self.alice, 15, date(2026, 12, 3))
        self.log(self.alice, 999, date(2026, 12, 2))  # 14 din ke bahar
        series = study_time.daily_series(self.alice, self.wednesday)
        self.assertEqual(len(series), 14)
        self.assertEqual((series[0]["date"], series[0]["minutes"]), (date(2026, 12, 3), 15))
        self.assertEqual((series[-1]["date"], series[-1]["minutes"]), (date(2026, 12, 16), 25))
        self.assertEqual(sum(item["minutes"] for item in series), 40)

    def test_weekly_series_groups_monday_to_sunday(self):
        self.log(self.alice, 30, date(2026, 12, 14))  # Mon: is hafte
        self.log(self.alice, 20, date(2026, 12, 13))  # Sun: pichhla hafta
        self.log(self.alice, 10, date(2026, 12, 7))   # Mon: pichhla hafta
        series = study_time.weekly_series(self.alice, self.wednesday)
        self.assertEqual(len(series), 8)
        self.assertEqual((series[-1]["start"], series[-1]["minutes"]), (date(2026, 12, 14), 30))
        self.assertEqual((series[-2]["start"], series[-2]["minutes"]), (date(2026, 12, 7), 30))

    def test_monthly_series_covers_six_months(self):
        self.log(self.alice, 10, date(2026, 12, 1))
        self.log(self.alice, 20, date(2026, 11, 30))
        self.log(self.alice, 5, date(2026, 7, 5))
        self.log(self.alice, 99, date(2026, 6, 30))  # bahar
        series = study_time.monthly_series(self.alice, self.wednesday)
        self.assertEqual([item["label"] for item in series], ["Jul 2026", "Aug 2026", "Sep 2026", "Oct 2026", "Nov 2026", "Dec 2026"])
        self.assertEqual([item["minutes"] for item in series], [5, 0, 0, 0, 20, 10])

    def test_monthly_series_crosses_the_year_boundary(self):
        series = study_time.monthly_series(self.alice, date(2026, 2, 10))
        self.assertEqual([item["label"] for item in series][:2], ["Sep 2025", "Oct 2025"])

    def test_subject_minutes_sorted_and_windowed(self):
        python = Subject.objects.create(owner=self.alice, name="Python")
        self.log(self.alice, 30, date(2026, 12, 16), subject=python)
        self.log(self.alice, 10, date(2026, 12, 15))
        self.log(self.alice, 500, date(2026, 11, 1), subject=python)  # 30 din ke bahar
        self.assertEqual(
            study_time.subject_minutes(self.alice, self.wednesday),
            [{"name": "Python", "minutes": 30}, {"name": "No subject", "minutes": 10}],
        )


class ActivityStreakTests(StudyTimeTestCase):
    def test_every_activity_source_counts_toward_the_streak(self):
        now = timezone.now()

        def when(days_ago):
            return now - timedelta(days=days_ago)

        self.log(self.alice, 20, self.today)                                                    # 0: study
        card = Flashcard.objects.create(owner=self.alice, front="Q", back="A")
        ReviewRecord.objects.create(owner=self.alice, card=card, rating="easy", reviewed_at=when(1),
                                    interval_before=0, interval_after=3, ease_after="2.65", due_after=self.today)  # 1: review
        QuizAttempt.objects.create(owner=self.alice, quiz_title="Q", status="submitted", submitted_at=when(2),
                                   score_percent=50)                                              # 2: quiz
        question = InterviewQuestion.objects.create(owner=self.alice, text="Q?")
        PracticeRecord.objects.create(owner=self.alice, question=question, result="learning", practiced_at=when(3))  # 3: practice
        task = StudyTask.objects.create(owner=self.alice, title="T", status="done")
        StudyTask.objects.filter(pk=task.pk).update(completed_at=when(4))                         # 4: task
        subject = Subject.objects.create(owner=self.alice, name="S")
        course = Course.objects.create(owner=self.alice, subject=subject, title="C")
        Topic.objects.create(owner=self.alice, course=course, title="T", is_completed=True, completed_at=when(5))  # 5: topic

        expected = {timezone.localdate(when(offset)) for offset in range(1, 6)} | {self.today}
        self.assertEqual(study_time.activity_dates(self.alice), expected)
        self.assertEqual(study_time.streaks(self.alice, self.today), (6, 6))

    def test_other_users_and_unfinished_things_do_not_count(self):
        self.log(self.bob, 30, self.today)
        QuizAttempt.objects.create(owner=self.alice, quiz_title="Q", status="in_progress")
        StudyTask.objects.create(owner=self.alice, title="open task")
        StudySession.objects.create(owner=self.alice, source="timer", started_at=timezone.now(), studied_on=self.today)  # chal raha hai
        self.assertEqual(study_time.activity_dates(self.alice), set())
        self.assertEqual(study_time.streaks(self.alice, self.today), (0, 0))