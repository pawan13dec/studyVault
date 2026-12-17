from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from assessments.models import AnswerOption, Question, Quiz
from learning.models import Subject

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


def quiz_data(**overrides):
    data = {
        "title": "Python basics", "description": "", "difficulty": "medium",
        "passing_score_percent": 60, "shuffle_questions": "on", "shuffle_options": "on",
    }
    data.update(overrides)
    return data


def question_data(**overrides):
    data = {
        "question_type": "single", "text": "Capital of France?", "points": 1, "explanation": "Because.",
        "options_text": "*Paris\nLondon\nBerlin", "true_false_answer": "",
    }
    data.update(overrides)
    return data


def add_question(quiz, qtype="single", text="Q?", options=(("A", True), ("B", False)), points=1, explanation=""):
    question = Question.objects.create(
        owner=quiz.owner, quiz=quiz, question_type=qtype, text=text, points=points,
        explanation=explanation, order=quiz.questions.count() + 1,
    )
    for position, (option_text, correct) in enumerate(options, start=1):
        AnswerOption.objects.create(owner=quiz.owner, question=question, text=option_text, is_correct=correct, order=position)
    return question


def option_rows(question):
    return [(o.text, o.is_correct) for o in question.options.all()]


class QuizTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.subject = Subject.objects.create(owner=self.alice, name="Python")
        self.bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        self.bob_quiz = Quiz.objects.create(owner=self.bob, title="Bob quiz")
        self.bob_question = add_question(self.bob_quiz)
        self.client.force_login(self.alice)


class QuizCrudTests(QuizTestCase):
    def test_create_quiz_sets_owner(self):
        response = self.client.post(reverse("assessments:quiz_create"), quiz_data(subject=self.subject.pk, time_limit_minutes=15))
        quiz = Quiz.objects.get(owner=self.alice)
        self.assertRedirects(response, reverse("assessments:quiz_detail", args=[quiz.pk]))
        self.assertEqual((quiz.subject, quiz.time_limit_minutes), (self.subject, 15))

    def test_invalid_settings_are_rejected(self):
        for bad in ({"passing_score_percent": 0}, {"passing_score_percent": 101}, {"time_limit_minutes": 0}):
            response = self.client.post(reverse("assessments:quiz_create"), quiz_data(**bad))
            self.assertEqual(response.status_code, 200, bad)
        self.assertFalse(Quiz.objects.filter(owner=self.alice).exists())

    def test_cannot_link_another_users_subject(self):
        response = self.client.post(reverse("assessments:quiz_create"), quiz_data(subject=self.bob_subject.pk))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Quiz.objects.filter(owner=self.alice).exists())

    def test_list_shows_only_own_quizzes_and_search_works(self):
        Quiz.objects.create(owner=self.alice, title="Django ORM")
        Quiz.objects.create(owner=self.alice, title="Flask")
        response = self.client.get(reverse("assessments:quiz_list"))
        self.assertEqual(sorted(q.title for q in response.context["quizzes"]), ["Django ORM", "Flask"])
        response = self.client.get(reverse("assessments:quiz_list"), {"q": "orm"})
        self.assertEqual([q.title for q in response.context["quizzes"]], ["Django ORM"])

    def test_archive_hides_quiz_from_active_list(self):
        quiz = Quiz.objects.create(owner=self.alice, title="Old")
        self.client.post(reverse("assessments:quiz_archive", args=[quiz.pk]))
        quiz.refresh_from_db()
        self.assertTrue(quiz.is_archived)
        self.assertEqual(len(self.client.get(reverse("assessments:quiz_list")).context["quizzes"]), 0)
        self.assertEqual(len(self.client.get(reverse("assessments:quiz_list"), {"view": "archived"}).context["quizzes"]), 1)

    def test_delete_quiz_removes_questions(self):
        quiz = Quiz.objects.create(owner=self.alice, title="Temp")
        add_question(quiz)
        self.client.post(reverse("assessments:quiz_delete", args=[quiz.pk]))
        self.assertFalse(Quiz.objects.filter(pk=quiz.pk).exists())
        self.assertFalse(Question.objects.filter(owner=self.alice).exists())

    def test_other_users_quiz_and_question_pages_return_404(self):
        for name, args in (
            ("quiz_detail", [self.bob_quiz.pk]), ("quiz_update", [self.bob_quiz.pk]),
            ("quiz_delete", [self.bob_quiz.pk]), ("question_create", [self.bob_quiz.pk]),
            ("question_update", [self.bob_question.pk]), ("question_delete", [self.bob_question.pk]),
        ):
            self.assertEqual(self.client.get(reverse(f"assessments:{name}", args=args)).status_code, 404, name)
        for name, args in (
            ("quiz_archive", [self.bob_quiz.pk]), ("quiz_start", [self.bob_quiz.pk]),
            ("quiz_delete", [self.bob_quiz.pk]), ("question_create", [self.bob_quiz.pk]),
        ):
            self.assertEqual(self.client.post(reverse(f"assessments:{name}", args=args)).status_code, 404, name)
        self.assertTrue(Quiz.objects.filter(pk=self.bob_quiz.pk).exists())
        self.assertEqual(self.bob_quiz.questions.count(), 1)

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        url = reverse("assessments:quiz_list")
        self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")


class QuestionFormTests(QuizTestCase):
    def setUp(self):
        super().setUp()
        self.quiz = Quiz.objects.create(owner=self.alice, title="Mine")
        self.url = reverse("assessments:question_create", args=[self.quiz.pk])

    def test_create_single_choice(self):
        response = self.client.post(self.url, question_data())
        self.assertRedirects(response, reverse("assessments:quiz_detail", args=[self.quiz.pk]))
        question = Question.objects.get(quiz=self.quiz)
        self.assertEqual((question.owner, question.order), (self.alice, 1))
        self.assertEqual(option_rows(question), [("Paris", True), ("London", False), ("Berlin", False)])

    def test_create_multiple_choice(self):
        self.client.post(self.url, question_data(question_type="multiple", options_text="*2\n*3\n4"))
        self.assertEqual(option_rows(Question.objects.get(quiz=self.quiz)), [("2", True), ("3", True), ("4", False)])

    def test_create_true_false(self):
        self.client.post(self.url, question_data(question_type="true_false", options_text="", true_false_answer="false"))
        self.assertEqual(option_rows(Question.objects.get(quiz=self.quiz)), [("True", False), ("False", True)])

    def test_create_short_answer_dedupes_variants(self):
        self.client.post(self.url, question_data(question_type="short", options_text="Jupiter\njupiter\nJove"))
        self.assertEqual(option_rows(Question.objects.get(quiz=self.quiz)), [("Jupiter", True), ("Jove", True)])

    def test_new_questions_are_appended_in_order(self):
        self.client.post(self.url, question_data(text="First"))
        self.client.post(self.url, question_data(text="Second"))
        rows = list(self.quiz.questions.values_list("text", "order"))
        self.assertEqual(rows, [("First", 1), ("Second", 2)])

    def test_invalid_questions_are_rejected(self):
        cases = {
            "no correct option": question_data(options_text="Paris\nLondon"),
            "two correct for single": question_data(options_text="*Paris\n*London"),
            "only one option": question_data(options_text="*Paris"),
            "nine options": question_data(options_text="\n".join(["*A"] + [f"o{i}" for i in range(8)])),
            "duplicate options": question_data(options_text="*Paris\nparis"),
            "tf without answer": question_data(question_type="true_false", options_text="", true_false_answer=""),
            "short without answers": question_data(question_type="short", options_text="  \n"),
            "option too long": question_data(options_text="*" + "x" * 300 + "\nB"),
        }
        for label, data in cases.items():
            self.assertEqual(self.client.post(self.url, data).status_code, 200, label)
        self.assertFalse(Question.objects.filter(quiz=self.quiz).exists())

    def test_edit_form_shows_existing_options_and_replaces_them(self):
        question = add_question(self.quiz, "single", "Old?", [("Paris", True), ("London", False)])
        url = reverse("assessments:question_update", args=[question.pk])
        form = self.client.get(url).context["form"]
        self.assertEqual(form.fields["options_text"].initial, "*Paris\nLondon")
        self.client.post(url, question_data(text="New?", options_text="Paris\n*Rome\nOslo"))
        question.refresh_from_db()
        self.assertEqual(question.text, "New?")
        self.assertEqual(option_rows(question), [("Paris", False), ("Rome", True), ("Oslo", False)])

    def test_delete_question(self):
        question = add_question(self.quiz)
        self.client.post(reverse("assessments:question_delete", args=[question.pk]))
        self.assertFalse(Question.objects.filter(pk=question.pk).exists())
        