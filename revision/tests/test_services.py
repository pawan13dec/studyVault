from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from learning.models import Subject
from revision.models import Flashcard, ReviewRecord
from revision.services import stats
from revision.services.cards import create_cards
from revision.services.queue import new_cards_left, next_card, queue_counts, state_q
from revision.services.review import preview_intervals, review_card
from revision.services.scheduler import DEFAULT_CONFIG

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


def make_card(owner, front="Q?", back="A", **extra):
    return Flashcard.objects.create(owner=owner, front=front, back=back, **extra)


def make_record(owner, card, rating="medium", when=None, **extra):
    when = when or timezone.now()
    data = dict(
        rating=rating, reviewed_at=when, was_new=False, interval_before=1, interval_after=3,
        ease_after=Decimal("2.50"), due_after=timezone.localdate(when) + timedelta(days=3),
    )
    data.update(extra)
    return ReviewRecord.objects.create(owner=owner, card=card, **data)


class RevisionTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.today = timezone.localdate()


class CardModelTests(RevisionTestCase):
    def test_new_card_defaults(self):
        card = make_card(self.alice)
        self.assertEqual((card.due_date, card.interval_days, card.ease, card.review_count), (self.today, 0, Decimal("2.50"), 0))
        self.assertEqual((card.state, card.is_new), ("new", True))

    def test_state_follows_interval(self):
        learning = make_card(self.alice, "L", review_count=2, interval_days=20)
        mastered = make_card(self.alice, "M", review_count=3, interval_days=21)
        self.assertEqual((learning.state, mastered.state), ("learning", "mastered"))

    def test_due_in_days(self):
        card = make_card(self.alice, due_date=self.today + timedelta(days=3))
        self.assertEqual(card.due_in_days, 3)


class ReviewCardTests(RevisionTestCase):
    def test_first_medium_review_updates_card_and_creates_record(self):
        card = make_card(self.alice)
        now = timezone.now()
        record = review_card(card, "medium", today=self.today, now=now)
        card.refresh_from_db()
        self.assertEqual((card.interval_days, card.repetitions, card.review_count, card.lapses), (1, 1, 1, 0))
        self.assertEqual((card.due_date, card.ease, card.last_reviewed_at), (self.today + timedelta(days=1), Decimal("2.50"), now))
        self.assertEqual((record.owner, record.card, record.rating, record.was_new), (self.alice, card, "medium", True))
        self.assertEqual((record.interval_before, record.interval_after, record.due_after), (0, 1, card.due_date))

    def test_second_review_is_not_new_and_difficult_counts_a_lapse(self):
        card = make_card(self.alice)
        review_card(card, "easy", today=self.today)
        record = review_card(card, "difficult", today=self.today)
        card.refresh_from_db()
        self.assertFalse(record.was_new)
        self.assertEqual((record.interval_before, record.interval_after), (3, 1))
        self.assertEqual((card.lapses, card.repetitions, card.review_count, card.ease), (1, 0, 2, Decimal("2.45")))

    def test_stale_review_count_is_ignored(self):
        card = make_card(self.alice)
        self.assertIsNone(review_card(card, "easy", expected_review_count=5))
        card.refresh_from_db()
        self.assertEqual(card.review_count, 0)
        self.assertFalse(ReviewRecord.objects.exists())

    def test_matching_review_count_is_accepted_but_not_twice(self):
        card = make_card(self.alice)
        self.assertIsNotNone(review_card(card, "easy", expected_review_count=0))
        self.assertIsNone(review_card(card, "easy", expected_review_count=0))  # double click
        self.assertEqual(ReviewRecord.objects.count(), 1)

    def test_invalid_rating_raises_and_changes_nothing(self):
        card = make_card(self.alice)
        with self.assertRaises(ValueError):
            review_card(card, "again")
        card.refresh_from_db()
        self.assertEqual(card.review_count, 0)

    def test_preview_intervals_show_each_outcome(self):
        card = make_card(self.alice)
        self.assertEqual([(p["rating"], p["days"]) for p in preview_intervals(card)], [("difficult", 1), ("medium", 1), ("easy", 3)])
        learned = make_card(self.alice, "L", interval_days=3, repetitions=2, review_count=2)
        self.assertEqual([p["days"] for p in preview_intervals(learned)], [1, 8, 10])  # easy: 3 * (2.65 * 1.3) = 10.3


class QueueTests(RevisionTestCase):
    def test_due_reviews_first_oldest_due_first_then_new_cards(self):
        make_card(self.alice, "new")
        make_card(self.alice, "late", review_count=2, interval_days=3, due_date=self.today - timedelta(days=5))
        make_card(self.alice, "recent", review_count=1, interval_days=1, due_date=self.today)
        make_card(self.alice, "future", review_count=1, due_date=self.today + timedelta(days=1))
        make_card(self.alice, "suspended", review_count=1, due_date=self.today - timedelta(days=1), is_suspended=True)
        make_card(self.bob, "bobs", review_count=1, due_date=self.today - timedelta(days=9))

        order = []
        for _ in range(3):
            card = next_card(self.alice, today=self.today, config=DEFAULT_CONFIG)
            order.append(card.front)
            card.delete()
        self.assertEqual(order, ["late", "recent", "new"])
        self.assertIsNone(next_card(self.alice, today=self.today, config=DEFAULT_CONFIG))

    def test_daily_new_card_limit_counts_cards_introduced_today(self):
        config = replace(DEFAULT_CONFIG, new_cards_per_day=2)
        for index in range(5):
            make_card(self.alice, f"card {index}")
        counts = queue_counts(self.alice, today=self.today, config=config)
        self.assertEqual((counts["due"], counts["new_available"], counts["total"]), (0, 2, 2))

        first = next_card(self.alice, today=self.today, config=config)
        self.assertEqual(first.front, "card 0")  # purana pehle
        review_card(first, "medium", today=self.today, config=config)
        second = next_card(self.alice, today=self.today, config=config)
        review_card(second, "medium", today=self.today, config=config)
        self.assertEqual(new_cards_left(self.alice, self.today, config), 0)
        self.assertIsNone(next_card(self.alice, today=self.today, config=config))  # limit khatam, kal ke liye 3 baaki

    def test_subject_filter_limits_the_queue(self):
        python = Subject.objects.create(owner=self.alice, name="Python")
        make_card(self.alice, "in subject", subject=python)
        make_card(self.alice, "elsewhere")
        card = next_card(self.alice, today=self.today, config=DEFAULT_CONFIG, subject_id=python.pk)
        self.assertEqual(card.front, "in subject")
        self.assertEqual(queue_counts(self.alice, today=self.today, config=DEFAULT_CONFIG, subject_id=python.pk)["total"], 1)

    def test_state_filters(self):
        today = self.today
        make_card(self.alice, "new")
        make_card(self.alice, "due", review_count=1, interval_days=3, due_date=today)
        make_card(self.alice, "learning", review_count=1, interval_days=3, due_date=today + timedelta(days=3))
        make_card(self.alice, "mastered", review_count=4, interval_days=30, due_date=today + timedelta(days=30))
        make_card(self.alice, "suspended", is_suspended=True)

        def fronts(state):
            return sorted(Flashcard.objects.filter(state_q(state, today, DEFAULT_CONFIG)).values_list("front", flat=True))

        self.assertEqual(fronts("new"), ["new"])
        self.assertEqual(fronts("due"), ["due"])
        self.assertEqual(fronts("learning"), ["due", "learning"])
        self.assertEqual(fronts("mastered"), ["mastered"])
        self.assertEqual(fronts("suspended"), ["suspended"])
        self.assertEqual(len(fronts("all")), 5)


class StatsTests(RevisionTestCase):
    def setUp(self):
        super().setUp()
        today = self.today
        self.python = Subject.objects.create(owner=self.alice, name="Python")
        make_card(self.alice, "new", subject=self.python)
        self.due = make_card(self.alice, "due", review_count=1, interval_days=3, due_date=today, subject=self.python)
        make_card(self.alice, "overdue", review_count=1, interval_days=3, due_date=today - timedelta(days=3))
        make_card(self.alice, "tomorrow", review_count=2, interval_days=20, due_date=today + timedelta(days=1))
        make_card(self.alice, "mastered", review_count=5, interval_days=30, due_date=today + timedelta(days=21), subject=self.python)
        make_card(self.alice, "suspended", review_count=1, due_date=today, is_suspended=True)
        make_card(self.bob, "bobs", review_count=5, interval_days=40)

    def test_overview_counts(self):
        data = stats.overview(self.alice)
        self.assertEqual(
            (data["total"], data["new"], data["learning"], data["mastered"], data["suspended"], data["due"]),
            (6, 1, 3, 1, 1, 2),
        )
        self.assertEqual((data["active"], data["mastery_percent"]), (5, 20))
        self.assertEqual((data["new_available"], data["queue_total"], data["reviewed_today"]), (1, 3, 0))

    def test_forecast_puts_overdue_cards_in_today(self):
        days = stats.forecast(self.alice)
        self.assertEqual([day["count"] for day in days], [2, 1, 0, 0, 0, 0, 0])
        self.assertEqual((days[0]["is_today"], days[0]["width"], days[1]["width"]), (True, 100, 50))

    def test_by_subject(self):
        rows = {row["name"]: row for row in stats.by_subject(self.alice)}
        self.assertEqual((rows["Python"]["total"], rows["Python"]["mastered"], rows["Python"]["percent"]), (3, 1, 33))
        self.assertEqual((rows["No subject"]["total"], rows["No subject"]["due"]), (2, 1))  # suspended shamil nahi

    def test_recall_rate_uses_last_30_days_only(self):
        now = timezone.now()
        make_record(self.alice, self.due, "easy", now)
        make_record(self.alice, self.due, "medium", now - timedelta(days=5))
        make_record(self.alice, self.due, "difficult", now - timedelta(days=10))
        make_record(self.alice, self.due, "difficult", now - timedelta(days=40))  # bahar
        make_record(self.bob, Flashcard.objects.get(owner=self.bob), "difficult", now)
        self.assertEqual(stats.recall_rate(self.alice), 67)
        self.assertIsNone(stats.recall_rate(self.bob + 0 if False else User.objects.create_user("c@example.com", "c", PASSWORD)))

    def test_recent_activity_fills_missing_days(self):
        now = timezone.now()
        for when in (now, now, now - timedelta(days=2)):
            make_record(self.alice, self.due, "medium", when)
        days = stats.recent_activity(self.alice)
        self.assertEqual([day["count"] for day in days], [0, 0, 0, 0, 1, 0, 2])
        self.assertEqual((days[-1]["width"], days[4]["width"]), (100, 50))

    def test_dashboard_widget(self):
        widget = stats.dashboard_widget(self.alice)
        self.assertEqual((widget["total"], widget["due"], widget["new_available"], widget["queue_total"]), (6, 2, 1, 3))


class BulkCreateTests(RevisionTestCase):
    def test_creates_cards_skips_duplicates_and_sets_tags(self):
        make_card(self.alice, "What is ORM?")
        subject = Subject.objects.create(owner=self.alice, name="Python")
        pairs = [("what is  orm?", "dup"), ("Q1", "A1"), ("q1", "dup in batch"), ("Q2", "A2")]
        created, skipped = create_cards(self.alice, pairs, subject=subject, tag_names=["django", "orm"])
        self.assertEqual((created, skipped), (2, 2))
        card = Flashcard.objects.get(owner=self.alice, front="Q1")
        self.assertEqual((card.back, card.subject), ("A1", subject))
        self.assertEqual(sorted(card.tags.values_list("name", flat=True)), ["django", "orm"])

    def test_other_users_subject_is_rejected(self):
        theirs = Subject.objects.create(owner=self.bob, name="Java")
        with self.assertRaises(ValueError):
            create_cards(self.alice, [("Q", "A")], subject=theirs)
        self.assertFalse(Flashcard.objects.filter(owner=self.alice).exists())