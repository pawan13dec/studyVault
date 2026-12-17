from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from interview.models import InterviewAnswer, InterviewQuestion, PracticeRecord
from interview.starter_data import STARTER_QUESTIONS
from learning.models import Course, Subject, Topic
from resources.models import Tag

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


def make_question(owner, text="What is X?", **extra):
    return InterviewQuestion.objects.create(owner=owner, text=text, **extra)


def question_data(**overrides):
    data = {
        "text": "What is a closure?", "category": "javascript", "difficulty": "medium",
        "explanation": "A function plus its scope.", "my_answer": "", "tags_text": "",
    }
    data.update(overrides)
    return data


class ViewTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        self.bob_question = make_question(self.bob, "Bob's question")
        self.client.force_login(self.alice)


class CreateEditDeleteTests(ViewTestCase):
    url = reverse("interview:question_create")

    def test_create_with_tags_and_answer(self):
        response = self.client.post(self.url, question_data(tags_text="JS, Basics", my_answer="Mine"))
        question = InterviewQuestion.objects.get(owner=self.alice)
        self.assertRedirects(response, reverse("interview:question_detail", args=[question.pk]))
        self.assertEqual((question.status, question.origin), ("new", "custom"))
        self.assertEqual(sorted(question.tags.values_list("name", flat=True)), ["basics", "js"])
        self.assertEqual(question.answer.text, "Mine")

    def test_duplicate_question_is_rejected_case_insensitively(self):
        make_question(self.alice, "What is a closure?")
        response = self.client.post(self.url, question_data(text="what is a CLOSURE?"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(InterviewQuestion.objects.filter(owner=self.alice).count(), 1)

    def test_same_text_is_allowed_for_a_different_user(self):
        make_question(self.bob, "What is a closure?")
        self.client.post(self.url, question_data())
        self.assertTrue(InterviewQuestion.objects.filter(owner=self.alice).exists())

    def test_invalid_input_is_rejected(self):
        cases = [
            question_data(category="bogus"), question_data(difficulty="extreme"),
            question_data(text="   "), question_data(text="x" * 1001),
            question_data(my_answer="y" * 5001), question_data(explanation="z" * 5001),
            question_data(subject=self.bob_subject.pk),  # dusre ka subject
        ]
        for data in cases:
            self.assertEqual(self.client.post(self.url, data).status_code, 200, data)
        self.assertFalse(InterviewQuestion.objects.filter(owner=self.alice).exists())

    def test_choosing_a_topic_fills_course_and_subject(self):
        subject = Subject.objects.create(owner=self.alice, name="Python")
        course = Course.objects.create(owner=self.alice, subject=subject, title="Django")
        topic = Topic.objects.create(owner=self.alice, course=course, title="ORM")
        self.client.post(self.url, question_data(topic=topic.pk))
        question = InterviewQuestion.objects.get(owner=self.alice)
        self.assertEqual((question.course, question.subject), (course, subject))

    def test_edit_updates_question_tags_and_answer(self):
        question = make_question(self.alice, "Old?")
        url = reverse("interview:question_update", args=[question.pk])
        form = self.client.get(url).context["form"]
        self.assertEqual(form.initial["text"], "Old?")
        response = self.client.post(url, question_data(text="New?", tags_text="a", my_answer="Ans"))
        self.assertRedirects(response, reverse("interview:question_detail", args=[question.pk]))
        question.refresh_from_db()
        self.assertEqual((question.text, question.answer.text), ("New?", "Ans"))
        self.assertEqual(list(question.tags.values_list("name", flat=True)), ["a"])

    def test_editing_without_changing_the_text_is_not_a_duplicate(self):
        question = make_question(self.alice, "Same?")
        url = reverse("interview:question_update", args=[question.pk])
        self.assertEqual(self.client.post(url, question_data(text="Same?")).status_code, 302)

    def test_delete_removes_answer_and_history(self):
        question = make_question(self.alice)
        InterviewAnswer.objects.create(owner=self.alice, question=question, text="x")
        PracticeRecord.objects.create(owner=self.alice, question=question, result="learning")
        self.client.post(reverse("interview:question_delete", args=[question.pk]))
        self.assertFalse(InterviewQuestion.objects.filter(pk=question.pk).exists())
        self.assertFalse(InterviewAnswer.objects.exists())
        self.assertFalse(PracticeRecord.objects.exists())


class ListTests(ViewTestCase):
    url = reverse("interview:question_list")

    def texts(self, response):
        return [question.text for question in response.context["questions"]]

    def test_list_shows_only_own_questions(self):
        make_question(self.alice, "Mine")
        self.assertEqual(self.texts(self.client.get(self.url)), ["Mine"])

    def test_search_covers_question_explanation_and_personal_answer(self):
        make_question(self.alice, "What is a decorator?", explanation="wraps functions")
        with_answer = make_question(self.alice, "What is SQL?")
        InterviewAnswer.objects.create(owner=self.alice, question=with_answer, text="joins tables")
        self.assertEqual(self.texts(self.client.get(self.url, {"q": "decorator"})), ["What is a decorator?"])
        self.assertEqual(self.texts(self.client.get(self.url, {"q": "wraps"})), ["What is a decorator?"])
        self.assertEqual(self.texts(self.client.get(self.url, {"q": "joins"})), ["What is SQL?"])

    def test_category_difficulty_and_status_filters(self):
        make_question(self.alice, "Py", category="python", difficulty="easy", status="mastered")
        make_question(self.alice, "SQL", category="sql", difficulty="hard", status="needs_revision", is_saved=True)
        self.assertEqual(self.texts(self.client.get(self.url, {"category": "sql"})), ["SQL"])
        self.assertEqual(self.texts(self.client.get(self.url, {"difficulty": "easy"})), ["Py"])
        self.assertEqual(self.texts(self.client.get(self.url, {"view": "mastered"})), ["Py"])
        self.assertEqual(self.texts(self.client.get(self.url, {"view": "needs_revision"})), ["SQL"])
        self.assertEqual(self.texts(self.client.get(self.url, {"view": "saved"})), ["SQL"])

    def test_counts_and_has_answer_annotation(self):
        answered = make_question(self.alice, "A", status="mastered")
        make_question(self.alice, "B")
        InterviewAnswer.objects.create(owner=self.alice, question=answered, text="x")
        response = self.client.get(self.url)
        counts = response.context["counts"]
        self.assertEqual((counts["total"], counts["mastered"], counts["new"]), (2, 1, 1))
        self.assertEqual(response.context["readiness_percent"], 50)
        flags = {question.text: question.has_answer for question in response.context["questions"]}
        self.assertEqual(flags, {"A": True, "B": False})

    def test_tag_filter_ignores_other_users_tags(self):
        mine = make_question(self.alice, "Tagged")
        make_question(self.alice, "Plain")
        tag = Tag.objects.create(owner=self.alice, name="oop")
        mine.tags.add(tag)
        self.assertEqual(self.texts(self.client.get(self.url, {"tag": tag.pk})), ["Tagged"])
        bob_tag = Tag.objects.create(owner=self.bob, name="secret")
        self.bob_question.tags.add(bob_tag)
        self.assertEqual(self.texts(self.client.get(self.url, {"tag": bob_tag.pk})), [])

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"{reverse('accounts:login')}?next={self.url}")


class QuickActionTests(ViewTestCase):
    def test_status_save_and_answer_actions(self):
        question = make_question(self.alice)
        self.client.post(reverse("interview:question_status", args=[question.pk]), {"status": "mastered"})
        self.client.post(reverse("interview:question_save", args=[question.pk]))
        self.client.post(reverse("interview:question_answer", args=[question.pk]), {"my_answer": " Hello "})
        question.refresh_from_db()
        self.assertEqual((question.status, question.is_saved, question.answer.text), ("mastered", True, "Hello"))
        self.assertEqual(question.practice_count, 0)  # quick mark practice record nahi banata
        self.assertFalse(PracticeRecord.objects.exists())
        self.client.post(reverse("interview:question_answer", args=[question.pk]), {"my_answer": ""})
        self.assertFalse(InterviewAnswer.objects.filter(question=question).exists())

    def test_invalid_status_returns_400_and_too_long_answer_is_rejected(self):
        question = make_question(self.alice)
        self.assertEqual(
            self.client.post(reverse("interview:question_status", args=[question.pk]), {"status": "bogus"}).status_code, 400
        )
        self.client.post(reverse("interview:question_answer", args=[question.pk]), {"my_answer": "x" * 5001})
        self.assertFalse(InterviewAnswer.objects.filter(question=question).exists())

    def test_other_users_question_is_never_accessible(self):
        pk = self.bob_question.pk
        for name in ("question_detail", "question_update", "question_delete"):
            self.assertEqual(self.client.get(reverse(f"interview:{name}", args=[pk])).status_code, 404, name)
        for name, data in (
            ("question_status", {"status": "mastered"}), ("question_save", {}),
            ("question_answer", {"my_answer": "hack"}), ("practice_rate", {"result": "mastered"}),
            ("question_delete", {}),
        ):
            self.assertEqual(self.client.post(reverse(f"interview:{name}", args=[pk]), data).status_code, 404, name)
        self.bob_question.refresh_from_db()
        self.assertEqual((self.bob_question.status, self.bob_question.is_saved), ("new", False))
        self.assertFalse(InterviewAnswer.objects.exists())

    def test_actions_require_post(self):
        question = make_question(self.alice)
        for name in ("question_status", "question_save", "question_answer", "practice_rate"):
            self.assertEqual(self.client.get(reverse(f"interview:{name}", args=[question.pk])).status_code, 405, name)

    def test_detail_page_shows_answer_and_history(self):
        question = make_question(self.alice)
        InterviewAnswer.objects.create(owner=self.alice, question=question, text="my words")
        PracticeRecord.objects.create(owner=self.alice, question=question, result="mastered")
        response = self.client.get(reverse("interview:question_detail", args=[question.pk]))
        self.assertEqual(response.context["answer"].text, "my words")
        self.assertEqual(len(response.context["history"]), 1)

    def test_starter_import(self):
        url = reverse("interview:import_starter")
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        self.assertEqual(InterviewQuestion.objects.filter(owner=self.alice).count(), len(STARTER_QUESTIONS))
        self.client.post(url)  # dobara: duplicates nahi
        self.assertEqual(InterviewQuestion.objects.filter(owner=self.alice).count(), len(STARTER_QUESTIONS))
        self.assertEqual(InterviewQuestion.objects.filter(owner=self.bob).count(), 1)


class PracticeViewTests(ViewTestCase):
    url = reverse("interview:practice")

    def test_shows_needs_revision_question_first(self):
        make_question(self.alice, "Fresh")
        make_question(self.alice, "Revise me", status="needs_revision")
        self.assertEqual(self.client.get(self.url).context["question"].text, "Revise me")

    def test_empty_states(self):
        response = self.client.get(self.url)
        self.assertIsNone(response.context["question"])
        self.assertFalse(response.context["has_any_questions"])
        make_question(self.alice, "Done", status="mastered")
        response = self.client.get(self.url)
        self.assertIsNone(response.context["question"])  # mastered chhupe hain
        self.assertTrue(response.context["has_any_questions"])
        self.assertEqual(self.client.get(self.url, {"include_mastered": "1"}).context["question"].text, "Done")

    def test_unknown_filters_are_ignored_and_bobs_question_never_shown(self):
        make_question(self.alice, "Mine", category="python")
        response = self.client.get(self.url, {"category": "bogus", "question": self.bob_question.pk})
        self.assertEqual(response.context["question"].text, "Mine")
        self.assertEqual(response.context["filters"]["category"], "")

    def test_page_includes_reference_answer_and_prefilled_answer(self):
        question = make_question(self.alice, "Q?", explanation="Reference text")
        InterviewAnswer.objects.create(owner=self.alice, question=question, text="Draft")
        response = self.client.get(self.url)
        self.assertContains(response, "Reference text")
        self.assertEqual(response.context["answer_form"].initial["my_answer"], "Draft")

    def test_rating_records_practice_saves_answer_and_redirects_with_filters(self):
        question = make_question(self.alice, "Q?", category="python")
        response = self.client.post(
            reverse("interview:practice_rate", args=[question.pk]),
            {"result": "mastered", "my_answer": "Final answer", "category": "python", "include_mastered": "1", "evil": "x"},
        )
        question.refresh_from_db()
        self.assertEqual((question.status, question.practice_count, question.answer.text), ("mastered", 1, "Final answer"))
        self.assertEqual(PracticeRecord.objects.get().result, "mastered")
        parsed = urlparse(response.url)
        self.assertEqual(parsed.path, self.url)
        self.assertEqual(
            parse_qs(parsed.query),
            {"category": ["python"], "include_mastered": ["1"], "exclude": [str(question.pk)]},
        )

    def test_invalid_result_returns_400_and_changes_nothing(self):
        question = make_question(self.alice)
        for bad in ("new", "bogus", ""):
            response = self.client.post(reverse("interview:practice_rate", args=[question.pk]), {"result": bad})
            self.assertEqual(response.status_code, 400, bad)
        self.assertFalse(PracticeRecord.objects.exists())

    def test_too_long_answer_records_nothing(self):
        question = make_question(self.alice)
        response = self.client.post(
            reverse("interview:practice_rate", args=[question.pk]), {"result": "mastered", "my_answer": "x" * 5001}
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(f"question={question.pk}", response.url)
        question.refresh_from_db()
        self.assertEqual((question.status, question.practice_count), ("new", 0))
        self.assertFalse(PracticeRecord.objects.exists())

    def test_practiced_today_counter(self):
        question = make_question(self.alice)
        self.assertEqual(self.client.get(self.url).context["practiced_today"], 0)
        self.client.post(reverse("interview:practice_rate", args=[question.pk]), {"result": "learning"})
        self.assertEqual(self.client.get(self.url).context["practiced_today"], 1)


class HistoryReadinessDashboardTests(ViewTestCase):
    def test_history_lists_only_own_records_and_filters_by_result(self):
        mine = make_question(self.alice, "Mine")
        PracticeRecord.objects.create(owner=self.alice, question=mine, result="mastered")
        PracticeRecord.objects.create(owner=self.alice, question=mine, result="needs_revision")
        PracticeRecord.objects.create(owner=self.bob, question=self.bob_question, result="mastered")
        url = reverse("interview:history")
        self.assertEqual(len(self.client.get(url).context["records"]), 2)
        self.assertEqual(len(self.client.get(url, {"result": "mastered"}).context["records"]), 1)
        self.assertEqual(len(self.client.get(url, {"q": "bob"}).context["records"]), 0)

    def test_readiness_page_empty_and_with_data(self):
        url = reverse("interview:readiness")
        self.assertContains(self.client.get(url), "Add questions to see your readiness")
        make_question(self.alice, "A", category="python", status="mastered")
        make_question(self.alice, "B", category="sql")
        response = self.client.get(url)
        self.assertEqual((response.context["overall"]["total"], response.context["overall"]["readiness"]), (2, 50))
        self.assertEqual(len(response.context["activity"]), 7)
        self.assertEqual([row["category"] for row in response.context["focus"]], ["sql"])

    def test_dashboard_shows_interview_progress(self):
        self.assertEqual(self.client.get(reverse("core:dashboard")).context["stats"]["interview_progress"], "—")
        make_question(self.alice, "A", status="mastered")
        make_question(self.alice, "B")
        self.assertEqual(self.client.get(reverse("core:dashboard")).context["stats"]["interview_progress"], "1/2")