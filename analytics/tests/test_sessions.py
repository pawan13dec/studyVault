from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from analytics.models import StudySession
from learning.models import Course, Subject, Topic

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


def make_session(owner, minutes=30, days_ago=0, **extra):
    return StudySession.objects.create(owner=owner, minutes=minutes, studied_on=timezone.localdate() - timedelta(days=days_ago), **extra)


def make_running(owner, minutes_ago=25, **extra):
    started = timezone.now() - timedelta(minutes=minutes_ago)
    return StudySession.objects.create(owner=owner, source="timer", started_at=started, studied_on=timezone.localdate(started), **extra)


def session_data(**overrides):
    data = {"studied_on": timezone.localdate().isoformat(), "minutes": 45, "note": ""}
    data.update(overrides)
    return data


class SessionTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.today = timezone.localdate()
        self.bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        self.bob_session = make_session(self.bob, 60)
        self.client.force_login(self.alice)


class TimerTests(SessionTestCase):
    def test_start_creates_a_running_timer_and_a_second_start_reuses_it(self):
        self.client.post(reverse("analytics:timer_start"), {"note": "Reading ORM docs"})
        self.client.post(reverse("analytics:timer_start"), {})
        running = StudySession.objects.filter(owner=self.alice)
        self.assertEqual(running.count(), 1)
        session = running.get()
        self.assertEqual((session.source, session.minutes, session.note), ("timer", None, "Reading ORM docs"))
        self.assertTrue(session.is_running)
        self.assertIsNotNone(session.started_at)

    def test_start_with_own_subject_and_rejects_other_users_subject(self):
        subject = Subject.objects.create(owner=self.alice, name="Python")
        self.client.post(reverse("analytics:timer_start"), {"subject": subject.pk})
        self.assertEqual(StudySession.objects.get(owner=self.alice).subject, subject)
        StudySession.objects.filter(owner=self.alice).delete()
        self.client.post(reverse("analytics:timer_start"), {"subject": self.bob_subject.pk})
        self.assertFalse(StudySession.objects.filter(owner=self.alice).exists())

    def test_database_allows_only_one_running_timer_per_user(self):
        make_running(self.alice)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_running(self.alice)
        make_running(self.bob)  # dusre user ka timer alag hai

    def test_stop_saves_the_elapsed_minutes(self):
        session = make_running(self.alice, minutes_ago=25)
        self.client.post(reverse("analytics:timer_stop"))
        session.refresh_from_db()
        self.assertEqual((session.minutes, session.source, session.is_running), (25, "timer", False))

    def test_stop_records_at_least_one_minute(self):
        session = make_running(self.alice, minutes_ago=0)
        self.client.post(reverse("analytics:timer_stop"))
        session.refresh_from_db()
        self.assertEqual(session.minutes, 1)

    def test_a_forgotten_timer_is_capped_at_12_hours_with_a_warning(self):
        session = make_running(self.alice, minutes_ago=20 * 60)
        response = self.client.post(reverse("analytics:timer_stop"), follow=True)
        session.refresh_from_db()
        self.assertEqual(session.minutes, 720)
        self.assertTrue(any("12 hours" in str(message) for message in response.context["messages"]))

    def test_stopping_without_a_running_timer_is_harmless(self):
        response = self.client.post(reverse("analytics:timer_stop"))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(StudySession.objects.filter(owner=self.alice).exists())

    def test_stop_only_stops_your_own_timer(self):
        bobs = make_running(self.bob)
        self.client.post(reverse("analytics:timer_stop"))
        bobs.refresh_from_db()
        self.assertTrue(bobs.is_running)

    def test_next_url_is_honoured_only_for_local_urls(self):
        response = self.client.post(reverse("analytics:timer_start"), {"next": reverse("core:dashboard")})
        self.assertRedirects(response, reverse("core:dashboard"))
        response = self.client.post(reverse("analytics:timer_stop"), {"next": "https://evil.example.com/"})
        self.assertRedirects(response, reverse("analytics:session_list"))

    def test_timer_actions_require_post(self):
        for name in ("timer_start", "timer_stop"):
            self.assertEqual(self.client.get(reverse(f"analytics:{name}")).status_code, 405, name)

    def test_elapsed_seconds(self):
        session = make_running(self.alice, minutes_ago=2)
        self.assertTrue(115 <= session.elapsed_seconds() <= 125)
        self.assertEqual(make_session(self.alice).elapsed_seconds(), 0)


class ManualLogTests(SessionTestCase):
    url = reverse("analytics:session_create")

    def test_log_time_manually(self):
        subject = Subject.objects.create(owner=self.alice, name="Python")
        response = self.client.post(self.url, session_data(subject=subject.pk, note="Chapter 3"))
        self.assertRedirects(response, reverse("analytics:session_list"))
        session = StudySession.objects.get(owner=self.alice)
        self.assertEqual((session.minutes, session.source, session.subject, session.note), (45, "manual", subject, "Chapter 3"))

    def test_choosing_a_topic_fills_course_and_subject(self):
        subject = Subject.objects.create(owner=self.alice, name="Python")
        course = Course.objects.create(owner=self.alice, subject=subject, title="Django")
        topic = Topic.objects.create(owner=self.alice, course=course, title="ORM")
        self.client.post(self.url, session_data(topic=topic.pk))
        session = StudySession.objects.get(owner=self.alice)
        self.assertEqual((session.course, session.subject), (course, subject))

    def test_invalid_entries_are_rejected(self):
        tomorrow = (self.today + timedelta(days=1)).isoformat()
        cases = [
            session_data(minutes=0), session_data(minutes=721), session_data(minutes=""),
            session_data(studied_on=tomorrow), session_data(studied_on="not-a-date"),
            session_data(subject=self.bob_subject.pk), session_data(note="x" * 201),
        ]
        for data in cases:
            self.assertEqual(self.client.post(self.url, data).status_code, 200, data)
        self.assertFalse(StudySession.objects.filter(owner=self.alice).exists())

    def test_a_day_cannot_exceed_24_hours(self):
        make_session(self.alice, 700)
        make_session(self.alice, 700)  # 1400 min
        self.assertEqual(self.client.post(self.url, session_data(minutes=100)).status_code, 200)
        self.assertEqual(self.client.post(self.url, session_data(minutes=40)).status_code, 302)  # ghar 1440 tak theek
        self.assertEqual(StudySession.objects.filter(owner=self.alice).count(), 3)

    def test_other_users_logged_time_does_not_count_against_the_daily_limit(self):
        make_session(self.bob, 700)
        make_session(self.bob, 700)
        self.assertEqual(self.client.post(self.url, session_data(minutes=500)).status_code, 302)

    def test_form_is_prefilled_from_query_string(self):
        subject = Subject.objects.create(owner=self.alice, name="Python")
        response = self.client.get(self.url, {"subject": subject.pk})
        self.assertEqual(response.context["form"].initial["subject"], subject.pk)


class ListEditDeleteTests(SessionTestCase):
    def test_list_shows_only_own_finished_sessions(self):
        make_session(self.alice, 30, note="Mine")
        make_running(self.alice)
        response = self.client.get(reverse("analytics:session_list"))
        self.assertEqual([session.note for session in response.context["sessions"]], ["Mine"])
        self.assertIsNotNone(response.context["running"])
        self.assertEqual(response.context["totals"]["today"], 30)

    def test_search_and_subject_filter(self):
        python = Subject.objects.create(owner=self.alice, name="Python")
        make_session(self.alice, 10, note="django orm", subject=python)
        make_session(self.alice, 20, note="flask routes")
        url = reverse("analytics:session_list")
        self.assertEqual(len(self.client.get(url, {"q": "orm"}).context["sessions"]), 1)
        self.assertEqual(len(self.client.get(url, {"subject": python.pk}).context["sessions"]), 1)
        self.assertEqual(len(self.client.get(url, {"subject": self.bob_subject.pk}).context["sessions"]), 0)

    def test_edit_session(self):
        session = make_session(self.alice, 30)
        response = self.client.post(reverse("analytics:session_update", args=[session.pk]), session_data(minutes=50, note="edited"))
        self.assertRedirects(response, reverse("analytics:session_list"))
        session.refresh_from_db()
        self.assertEqual((session.minutes, session.note), (50, "edited"))

    def test_editing_does_not_double_count_its_own_minutes_against_the_daily_limit(self):
        session = make_session(self.alice, 700)
        make_session(self.alice, 700)
        self.assertEqual(
            self.client.post(reverse("analytics:session_update", args=[session.pk]), session_data(minutes=720)).status_code, 302
        )

    def test_a_running_timer_cannot_be_edited_but_can_be_discarded(self):
        running = make_running(self.alice)
        self.assertEqual(self.client.get(reverse("analytics:session_update", args=[running.pk])).status_code, 404)
        self.client.post(reverse("analytics:session_delete", args=[running.pk]))
        self.assertFalse(StudySession.objects.filter(pk=running.pk).exists())

    def test_delete_session(self):
        session = make_session(self.alice)
        self.client.post(reverse("analytics:session_delete", args=[session.pk]))
        self.assertFalse(StudySession.objects.filter(pk=session.pk).exists())

    def test_other_users_sessions_are_never_accessible(self):
        pk = self.bob_session.pk
        for name in ("session_update", "session_delete"):
            self.assertEqual(self.client.get(reverse(f"analytics:{name}", args=[pk])).status_code, 404, name)
        self.assertEqual(self.client.post(reverse("analytics:session_delete", args=[pk])).status_code, 404)
        self.assertEqual(
            self.client.post(reverse("analytics:session_update", args=[pk]), session_data(minutes=1)).status_code, 404
        )
        self.bob_session.refresh_from_db()
        self.assertEqual(self.bob_session.minutes, 60)

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        url = reverse("analytics:session_list")
        self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")