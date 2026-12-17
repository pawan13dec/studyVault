
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from learning.models import Subject
from resources.models import Tag
from revision.models import Flashcard, ReviewRecord

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


def make_card(owner, front="Q?", back="A", **extra):
    return Flashcard.objects.create(owner=owner, front=front, back=back, **extra)


def card_data(**overrides):
    data = {"front": "What is an ORM?", "back": "Object Relational Mapper", "tags_text": ""}
    data.update(overrides)
    return data


class ViewTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.today = timezone.localdate()
        self.bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        self.bob_card = make_card(self.bob, "Bob's card")
        self.client.force_login(self.alice)


class CardCrudTests(ViewTestCase):
    url = reverse("revision:card_create")

    def test_create_card_with_tags(self):
        response = self.client.post(self.url, card_data(tags_text="Django, ORM"))
        card = Flashcard.objects.get(owner=self.alice)
        self.assertRedirects(response, reverse("revision:card_detail", args=[card.pk]))
        self.assertEqual((card.review_count, card.due_date, card.state), (0, self.today, "new"))
        self.assertEqual(sorted(card.tags.values_list("name", flat=True)), ["django", "orm"])

    def test_save_and_add_another_returns_to_the_form(self):
        response = self.client.post(self.url, card_data(add_another="1"))
        self.assertRedirects(response, self.url)

    def test_duplicate_question_is_rejected_case_insensitively(self):
        make_card(self.alice, "What is an ORM?")
        response = self.client.post(self.url, card_data(front="what is an orm?"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Flashcard.objects.filter(owner=self.alice).count(), 1)

    def test_invalid_input_is_rejected(self):
        cases = [
            card_data(front="   "), card_data(back="   "),
            card_data(front="x" * 2001), card_data(back="y" * 2001),
            card_data(subject=self.bob_subject.pk),
        ]
        for data in cases:
            self.assertEqual(self.client.post(self.url, data).status_code, 200, data)
        self.assertFalse(Flashcard.objects.filter(owner=self.alice).exists())

    def test_form_is_prefilled_from_query_string(self):
        subject = Subject.objects.create(owner=self.alice, name="Python")
        response = self.client.get(self.url, {"subject": subject.pk})
        self.assertEqual(response.context["form"].initial["subject"], subject.pk)

    def test_editing_text_keeps_the_schedule(self):
        card = make_card(self.alice, "Old?", review_count=3, interval_days=8, repetitions=3, due_date=self.today + timedelta(days=8))
        self.client.post(reverse("revision:card_update", args=[card.pk]), card_data(front="New?", back="New answer", tags_text="a"))
        card.refresh_from_db()
        self.assertEqual((card.front, card.back), ("New?", "New answer"))
        self.assertEqual((card.review_count, card.interval_days, card.repetitions, card.due_date), (3, 8, 3, self.today + timedelta(days=8)))
        self.assertEqual(list(card.tags.values_list("name", flat=True)), ["a"])

    def test_editing_without_changing_the_question_is_not_a_duplicate(self):
        card = make_card(self.alice, "Same?")
        response = self.client.post(reverse("revision:card_update", args=[card.pk]), card_data(front="Same?"))
        self.assertEqual(response.status_code, 302)

    def test_delete_removes_the_card_and_its_history(self):
        card = make_card(self.alice)
        self.client.post(reverse("revision:rate", args=[card.pk]), {"rating": "easy"})
        self.assertEqual(ReviewRecord.objects.count(), 1)
        self.client.post(reverse("revision:card_delete", args=[card.pk]))
        self.assertFalse(Flashcard.objects.filter(pk=card.pk).exists())
        self.assertFalse(ReviewRecord.objects.exists())

    def test_suspend_toggle(self):
        card = make_card(self.alice)
        url = reverse("revision:card_suspend", args=[card.pk])
        self.client.post(url)
        card.refresh_from_db()
        self.assertTrue(card.is_suspended)
        self.client.post(url)
        card.refresh_from_db()
        self.assertFalse(card.is_suspended)

    def test_other_users_card_is_never_accessible(self):
        pk = self.bob_card.pk
        for name in ("card_detail", "card_update", "card_delete"):
            self.assertEqual(self.client.get(reverse(f"revision:{name}", args=[pk])).status_code, 404, name)
        for name, data in (("card_suspend", {}), ("card_delete", {}), ("rate", {"rating": "easy"})):
            self.assertEqual(self.client.post(reverse(f"revision:{name}", args=[pk]), data).status_code, 404, name)
        self.bob_card.refresh_from_db()
        self.assertEqual((self.bob_card.is_suspended, self.bob_card.review_count), (False, 0))
        self.assertIsNone(self.client.get(reverse("revision:study"), {"card": pk}).context["card"])

    def test_actions_require_post(self):
        card = make_card(self.alice)
        for name in ("card_suspend", "rate"):
            self.assertEqual(self.client.get(reverse(f"revision:{name}", args=[card.pk])).status_code, 405, name)

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        url = reverse("revision:overview")
        self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")


class BulkAddTests(ViewTestCase):
    url = reverse("revision:card_bulk")

    def test_bulk_add_with_subject_and_tags(self):
        subject = Subject.objects.create(owner=self.alice, name="Python")
        lines = "Q1 :: A1\n\nQ2 :: A2\nQ3 :: answer with :: colons\n"
        response = self.client.post(self.url, {"lines": lines, "subject": subject.pk, "tags_text": "basics"})
        self.assertRedirects(response, reverse("revision:card_list"))
        cards = {card.front: card for card in Flashcard.objects.filter(owner=self.alice)}
        self.assertEqual(sorted(cards), ["Q1", "Q2", "Q3"])
        self.assertEqual(cards["Q3"].back, "answer with :: colons")
        self.assertEqual((cards["Q1"].subject, [t.name for t in cards["Q1"].tags.all()]), (subject, ["basics"]))

    def test_second_run_skips_duplicates(self):
        self.client.post(self.url, {"lines": "Q1 :: A1\nQ2 :: A2", "tags_text": ""})
        self.client.post(self.url, {"lines": "q1 :: again\nQ3 :: A3", "tags_text": ""})
        self.assertEqual(Flashcard.objects.filter(owner=self.alice).count(), 3)

    def test_invalid_lines_create_nothing(self):
        cases = ["no separator here", "Q :: ", " :: A", "Q1 :: A1\nbroken line", "", "  \n \n", "Q :: " + "x" * 2001]
        for lines in cases:
            self.assertEqual(self.client.post(self.url, {"lines": lines, "tags_text": ""}).status_code, 200, lines)
        self.assertFalse(Flashcard.objects.filter(owner=self.alice).exists())

    def test_limit_and_foreign_subject(self):
        many = "\n".join(f"Q{i} :: A{i}" for i in range(101))
        self.assertEqual(self.client.post(self.url, {"lines": many, "tags_text": ""}).status_code, 200)
        response = self.client.post(self.url, {"lines": "Q :: A", "subject": self.bob_subject.pk, "tags_text": ""})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Flashcard.objects.filter(owner=self.alice).exists())


class CardListTests(ViewTestCase):
    url = reverse("revision:card_list")

    def fronts(self, response):
        return [card.front for card in response.context["cards"]]

    def test_list_shows_only_own_cards_and_search_works(self):
        make_card(self.alice, "Django ORM", "maps tables to classes")
        make_card(self.alice, "Flask", "micro framework")
        self.assertEqual(sorted(self.fronts(self.client.get(self.url))), ["Django ORM", "Flask"])
        self.assertEqual(self.fronts(self.client.get(self.url, {"q": "tables"})), ["Django ORM"])

    def test_state_tabs_and_counts(self):
        today = self.today
        make_card(self.alice, "new")
        make_card(self.alice, "due", review_count=1, interval_days=3, due_date=today)
        make_card(self.alice, "mastered", review_count=4, interval_days=30, due_date=today + timedelta(days=30))
        make_card(self.alice, "suspended", is_suspended=True)
        self.assertEqual(self.fronts(self.client.get(self.url, {"view": "due"})), ["due"])
        self.assertEqual(self.fronts(self.client.get(self.url, {"view": "new"})), ["new"])
        self.assertEqual(self.fronts(self.client.get(self.url, {"view": "mastered"})), ["mastered"])
        self.assertEqual(self.fronts(self.client.get(self.url, {"view": "suspended"})), ["suspended"])
        counts = self.client.get(self.url).context["counts"]
        self.assertEqual((counts["total"], counts["due"], counts["new"], counts["mastered"], counts["suspended"]), (4, 1, 1, 1, 1))

    def test_subject_and_tag_filters_ignore_other_users_ids(self):
        python = Subject.objects.create(owner=self.alice, name="Python")
        tagged = make_card(self.alice, "tagged", subject=python)
        make_card(self.alice, "plain")
        tag = Tag.objects.create(owner=self.alice, name="orm")
        tagged.tags.add(tag)
        self.assertEqual(self.fronts(self.client.get(self.url, {"subject": python.pk})), ["tagged"])
        self.assertEqual(self.fronts(self.client.get(self.url, {"tag": tag.pk})), ["tagged"])
        bob_tag = Tag.objects.create(owner=self.bob, name="secret")
        self.bob_card.tags.add(bob_tag)
        self.assertEqual(self.fronts(self.client.get(self.url, {"tag": bob_tag.pk})), [])


class StudyTests(ViewTestCase):
    url = reverse("revision:study")

    def test_shows_due_card_before_new_card_with_interval_previews(self):
        make_card(self.alice, "new one")
        make_card(self.alice, "due one", review_count=2, interval_days=3, repetitions=2, due_date=self.today)
        response = self.client.get(self.url)
        self.assertEqual(response.context["card"].front, "due one")
        self.assertEqual([(p["rating"], p["days"]) for p in response.context["previews"]], [("difficult", 1), ("medium", 8), ("easy", 10)])
        self.assertEqual((response.context["counts"]["due"], response.context["counts"]["new_available"]), (1, 1))

    def test_new_card_previews(self):
        make_card(self.alice, "fresh")
        previews = self.client.get(self.url).context["previews"]
        self.assertEqual([(p["rating"], p["days"]) for p in previews], [("difficult", 1), ("medium", 1), ("easy", 3)])

    def test_empty_states_and_next_due_date(self):
        response = self.client.get(self.url)
        self.assertIsNone(response.context["card"])
        self.assertFalse(response.context["has_cards"])
        later = self.today + timedelta(days=4)
        make_card(self.alice, "later", review_count=1, interval_days=4, due_date=later)
        response = self.client.get(self.url)
        self.assertIsNone(response.context["card"])
        self.assertTrue(response.context["has_cards"])
        self.assertEqual(response.context["next_due"], later)

    def test_specific_card_can_be_studied_even_if_not_due(self):
        card = make_card(self.alice, "early", review_count=1, interval_days=9, due_date=self.today + timedelta(days=9))
        self.assertEqual(self.client.get(self.url, {"card": card.pk}).context["card"], card)

    def test_suspended_cards_are_not_in_the_queue(self):
        make_card(self.alice, "paused", review_count=1, due_date=self.today, is_suspended=True)
        self.assertIsNone(self.client.get(self.url).context["card"])

    def test_subject_filter_ignores_other_users_subject(self):
        make_card(self.alice, "mine")
        response = self.client.get(self.url, {"subject": self.bob_subject.pk})
        self.assertIsNone(response.context["subject_id"])
        self.assertEqual(response.context["card"].front, "mine")


class RateTests(ViewTestCase):
    def test_rating_updates_the_card_and_redirects_to_the_next_one(self):
        card = make_card(self.alice, "first")
        make_card(self.alice, "second")
        url = reverse("revision:rate", args=[card.pk])
        response = self.client.post(url, {"rating": "medium", "review_count": "0"})
        self.assertRedirects(response, reverse("revision:study"))
        card.refresh_from_db()
        self.assertEqual((card.interval_days, card.review_count, card.due_date), (1, 1, self.today + timedelta(days=1)))
        self.assertEqual(self.client.get(reverse("revision:study")).context["card"].front, "second")

    def test_double_submit_is_ignored(self):
        card = make_card(self.alice)
        url = reverse("revision:rate", args=[card.pk])
        self.client.post(url, {"rating": "easy", "review_count": "0"})
        self.client.post(url, {"rating": "easy", "review_count": "0"})  # stale: ab review_count 1 hai
        card.refresh_from_db()
        self.assertEqual((card.review_count, card.interval_days), (1, 3))
        self.assertEqual(ReviewRecord.objects.count(), 1)

    def test_invalid_rating_returns_400(self):
        card = make_card(self.alice)
        for bad in ("again", "", "EASY"):
            self.assertEqual(self.client.post(reverse("revision:rate", args=[card.pk]), {"rating": bad}).status_code, 400, bad)
        self.assertFalse(ReviewRecord.objects.exists())

    def test_subject_is_kept_in_the_redirect_only_if_it_is_yours(self):
        subject = Subject.objects.create(owner=self.alice, name="Python")
        card = make_card(self.alice, subject=subject)
        response = self.client.post(reverse("revision:rate", args=[card.pk]), {"rating": "easy", "subject": subject.pk})
        self.assertEqual(parse_qs(urlparse(response.url).query), {"subject": [str(subject.pk)]})
        other = make_card(self.alice, "other")
        response = self.client.post(
            reverse("revision:rate", args=[other.pk]), {"rating": "easy", "subject": self.bob_subject.pk}
        )
        self.assertEqual(response.url, reverse("revision:study"))

    def test_a_difficult_card_is_not_shown_again_today(self):
        card = make_card(self.alice, review_count=3, interval_days=8, repetitions=3, due_date=self.today)
        self.client.post(reverse("revision:rate", args=[card.pk]), {"rating": "difficult", "review_count": "3"})
        card.refresh_from_db()
        self.assertEqual((card.interval_days, card.lapses, card.due_date), (1, 1, self.today + timedelta(days=1)))
        self.assertIsNone(self.client.get(reverse("revision:study")).context["card"])


class HistoryOverviewDashboardTests(ViewTestCase):
    def test_history_lists_only_own_reviews_and_filters(self):
        mine = make_card(self.alice, "Mine")
        self.client.post(reverse("revision:rate", args=[mine.pk]), {"rating": "easy"})
        self.client.post(reverse("revision:rate", args=[mine.pk]), {"rating": "difficult"})
        ReviewRecord.objects.create(
            owner=self.bob, card=self.bob_card, rating="easy", interval_before=0, interval_after=3,
            ease_after="2.65", due_after=self.today,
        )
        url = reverse("revision:history")
        self.assertEqual(len(self.client.get(url).context["records"]), 2)
        self.assertEqual(len(self.client.get(url, {"rating": "easy"}).context["records"]), 1)
        self.assertEqual(len(self.client.get(url, {"q": "bob"}).context["records"]), 0)

    def test_overview_page(self):
        self.assertContains(self.client.get(reverse("revision:overview")), "No flashcards yet")
        make_card(self.alice, "A")
        make_card(self.alice, "B", review_count=1, interval_days=3, due_date=self.today)
        response = self.client.get(reverse("revision:overview"))
        self.assertEqual((response.context["overview"]["total"], response.context["overview"]["due"]), (2, 1))
        self.assertEqual(len(response.context["forecast"]), 7)

    def test_dashboard_shows_the_revision_widget(self):
        self.assertEqual(self.client.get(reverse("core:dashboard")).context["revision"]["total"], 0)
        make_card(self.alice, "A")
        make_card(self.alice, "B", review_count=1, interval_days=3, due_date=self.today)
        widget = self.client.get(reverse("core:dashboard")).context["revision"]
        self.assertEqual((widget["total"], widget["due"], widget["new_available"], widget["queue_total"]), (2, 1, 1, 2))