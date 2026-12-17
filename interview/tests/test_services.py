from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from interview.models import InterviewAnswer, InterviewQuestion, PracticeRecord
from interview.services import readiness
from interview.services.answers import set_answer
from interview.services.practice import candidates, pick_next_question, record_practice
from interview.services.starter import import_starter_questions
from interview.starter_data import STARTER_QUESTIONS

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


def make_question(owner, text="What is X?", **extra):
    return InterviewQuestion.objects.create(owner=owner, text=text, **extra)


class InterviewTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)


class PickNextQuestionTests(InterviewTestCase):
    def test_priority_needs_revision_then_new_then_learning_and_mastered_excluded(self):
        now = timezone.now()
        make_question(self.alice, "Learning", status="learning", last_practiced_at=now - timedelta(days=1))
        make_question(self.alice, "New")
        make_question(self.alice, "Revise", status="needs_revision", last_practiced_at=now - timedelta(days=2))
        make_question(self.alice, "Mastered", status="mastered", last_practiced_at=now - timedelta(days=3))

        order = []
        for _ in range(3):
            question = pick_next_question(self.alice)
            order.append(question.text)
            question.delete()
        self.assertEqual(order, ["Revise", "New", "Learning"])
        self.assertIsNone(pick_next_question(self.alice))
        self.assertEqual(pick_next_question(self.alice, include_mastered=True).text, "Mastered")

    def test_least_recently_practiced_comes_first_within_a_group(self):
        now = timezone.now()
        make_question(self.alice, "Recent", status="needs_revision", last_practiced_at=now - timedelta(hours=1))
        make_question(self.alice, "Old", status="needs_revision", last_practiced_at=now - timedelta(days=5))
        self.assertEqual(pick_next_question(self.alice).text, "Old")

    def test_exclude_skips_the_question_only_when_alternatives_exist(self):
        first = make_question(self.alice, "One")
        second = make_question(self.alice, "Two")
        for _ in range(10):  # random tie-break: har baar `first` exclude hona chahiye
            self.assertEqual(pick_next_question(self.alice, exclude_pk=first.pk), second)
        second.delete()
        self.assertEqual(pick_next_question(self.alice, exclude_pk=first.pk), first)  # akela bacha: wahi

    def test_category_and_difficulty_filters(self):
        make_question(self.alice, "Py easy", category="python", difficulty="easy")
        make_question(self.alice, "SQL hard", category="sql", difficulty="hard")
        self.assertEqual(pick_next_question(self.alice, category="sql").text, "SQL hard")
        self.assertEqual(pick_next_question(self.alice, difficulty="easy").text, "Py easy")
        self.assertIsNone(pick_next_question(self.alice, category="java"))
        self.assertEqual(candidates(self.alice, category="python").count(), 1)

    def test_specific_question_wins_even_if_mastered(self):
        mastered = make_question(self.alice, "Done", status="mastered")
        make_question(self.alice, "Other")
        self.assertEqual(pick_next_question(self.alice, question_pk=mastered.pk), mastered)

    def test_other_users_questions_are_never_picked(self):
        theirs = make_question(self.bob, "Bob's")
        self.assertIsNone(pick_next_question(self.alice))
        self.assertIsNone(pick_next_question(self.alice, question_pk=theirs.pk))


class RecordPracticeTests(InterviewTestCase):
    def test_record_updates_status_counters_and_answer(self):
        question = make_question(self.alice)
        record = record_practice(question, "mastered", "My answer text")
        question.refresh_from_db()
        self.assertEqual((question.status, question.practice_count), ("mastered", 1))
        self.assertIsNotNone(question.last_practiced_at)
        self.assertEqual((record.owner, record.result), (self.alice, "mastered"))
        self.assertEqual(question.answer.text, "My answer text")

    def test_none_leaves_answer_alone_and_empty_string_removes_it(self):
        question = make_question(self.alice)
        record_practice(question, "learning", "Keep me")
        record_practice(question, "needs_revision")  # answer_text=None
        question.refresh_from_db()
        self.assertEqual((question.status, question.practice_count, question.answer.text), ("needs_revision", 2, "Keep me"))
        record_practice(question, "learning", "")
        self.assertFalse(InterviewAnswer.objects.filter(question=question).exists())

    def test_invalid_results_are_rejected(self):
        question = make_question(self.alice)
        for bad in ("bogus", "new", ""):
            with self.assertRaises(ValueError):
                record_practice(question, bad)
        self.assertFalse(PracticeRecord.objects.exists())


class AnswerTests(InterviewTestCase):
    def test_set_answer_creates_updates_and_deletes(self):
        question = make_question(self.alice)
        set_answer(question, "  first  ")
        self.assertEqual(question.answer.text, "first")
        set_answer(question, "second")
        self.assertEqual(InterviewAnswer.objects.filter(question=question).count(), 1)
        question.refresh_from_db()
        self.assertEqual(question.answer.text, "second")
        self.assertEqual(question.answer.owner, self.alice)
        self.assertIsNone(set_answer(question, "   "))
        self.assertFalse(InterviewAnswer.objects.filter(question=question).exists())


class ReadinessTests(InterviewTestCase):
    def setUp(self):
        super().setUp()
        make_question(self.alice, "a1", category="python", status="mastered")
        make_question(self.alice, "a2", category="python", status="needs_revision")
        make_question(self.alice, "a3", category="python", status="new")
        make_question(self.alice, "a4", category="sql", status="mastered")
        make_question(self.alice, "a5", category="sql", status="learning")
        make_question(self.bob, "b1", category="python", status="mastered")

    def test_overall_counts_only_own_questions(self):
        stats = readiness.overall(self.alice)
        self.assertEqual(
            (stats["total"], stats["new"], stats["learning"], stats["needs_revision"], stats["mastered"]),
            (5, 1, 1, 1, 2),
        )
        self.assertEqual((stats["practiced"], stats["readiness"], stats["practiced_percent"]), (4, 40, 80))

    def test_overall_with_no_questions(self):
        stats = readiness.overall(User.objects.create_user("c@example.com", "c", PASSWORD))
        self.assertEqual((stats["total"], stats["readiness"]), (0, 0))

    def test_by_category_and_focus(self):
        rows = {row["category"]: row for row in readiness.by_category(self.alice)}
        self.assertEqual(set(rows), {"python", "sql"})
        self.assertEqual((rows["python"]["total"], rows["python"]["mastered"], rows["python"]["readiness"]), (3, 1, 33))
        self.assertEqual((rows["sql"]["total"], rows["sql"]["readiness"]), (2, 50))
        focus = readiness.focus_categories(list(rows.values()))
        self.assertEqual([row["category"] for row in focus], ["python", "sql"])  # kam readiness pehle

    def test_fully_mastered_category_is_not_a_focus_area(self):
        InterviewQuestion.objects.filter(owner=self.alice).update(status="mastered")
        self.assertEqual(readiness.focus_categories(readiness.by_category(self.alice)), [])

    def test_recent_activity_fills_missing_days_and_scales_bars(self):
        question = make_question(self.alice, "practice me")
        now = timezone.now()
        for when in (now, now, now - timedelta(days=2)):
            PracticeRecord.objects.create(owner=self.alice, question=question, result="learning", practiced_at=when)
        PracticeRecord.objects.create(owner=self.bob, question=make_question(self.bob, "bq"), result="learning")
        days = readiness.recent_activity(self.alice)
        self.assertEqual(len(days), 7)
        self.assertEqual([day["count"] for day in days], [0, 0, 0, 0, 1, 0, 2])
        self.assertEqual((days[-1]["width"], days[4]["width"]), (100, 50))


class StarterPackTests(InterviewTestCase):
    def test_starter_data_is_valid(self):
        categories = set(InterviewQuestion.Category.values)
        difficulties = set(InterviewQuestion.Difficulty.values)
        texts = [item["text"].casefold() for item in STARTER_QUESTIONS]
        self.assertEqual(len(texts), len(set(texts)))  # koi duplicate nahi
        for item in STARTER_QUESTIONS:
            self.assertIn(item["category"], categories)
            self.assertIn(item["difficulty"], difficulties)
            self.assertTrue(item["text"].strip() and item["explanation"].strip())
        covered = {item["category"] for item in STARTER_QUESTIONS}
        self.assertEqual(covered, categories - {"other"})

    def test_import_is_idempotent_and_skips_existing_questions(self):
        make_question(self.alice, "  WHAT is the difference between a LIST and a tuple in python?  ")
        created, skipped = import_starter_questions(self.alice)
        self.assertEqual((created, skipped), (len(STARTER_QUESTIONS) - 1, 1))
        self.assertEqual(import_starter_questions(self.alice), (0, len(STARTER_QUESTIONS)))
        starter = InterviewQuestion.objects.filter(owner=self.alice, origin="starter")
        self.assertEqual(starter.count(), len(STARTER_QUESTIONS) - 1)
        self.assertEqual(InterviewQuestion.objects.filter(owner=self.bob).count(), 0)