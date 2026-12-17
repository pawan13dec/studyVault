from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from assessments.models import Quiz, QuizAttempt
from assessments.services.attempts import GRACE_SECONDS
from assessments.tests.test_quizzes import add_question
from learning.models import Subject, Topic, Course

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


def option_id(answer, text):
    return next(o["id"] for o in answer.options_snapshot if o["text"] == text)


class AttemptTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.quiz = Quiz.objects.create(
            owner=self.alice, title="Geo", passing_score_percent=60, shuffle_questions=False, shuffle_options=False
        )
        self.q_single = add_question(
            self.quiz, "single", "Capital of France?", [("Paris", True), ("Rome", False), ("Berlin", False)],
            explanation="Paris is the capital.",
        )
        self.q_multi = add_question(
            self.quiz, "multiple", "Pick the primes", [("2", True), ("3", True), ("4", False)],
            explanation="2 and 3 are prime.",
        )
        self.q_tf = add_question(self.quiz, "true_false", "The sun is a star", [("True", True), ("False", False)])
        self.q_short = add_question(
            self.quiz, "short", "Largest planet in our solar system?", [("Jupiter", True), ("Jove", True)],
            explanation="secret-explanation: Jupiter is a gas giant.",
        )
        self.client.force_login(self.alice)

    # ---- helpers
    def start(self, quiz=None):
        quiz = quiz or self.quiz
        self.client.post(reverse("assessments:quiz_start", args=[quiz.pk]))
        return QuizAttempt.objects.get(owner=self.alice, quiz=quiz, status="in_progress")

    def answer(self, attempt, question_type):
        return attempt.answers.get(question_type=question_type)

    def correct_data(self, attempt):
        data = {}
        for answer in attempt.answers.all():
            if answer.question_type == "short":
                data[f"q_{answer.pk}"] = "jupiter"
            else:
                data[f"q_{answer.pk}"] = [str(o["id"]) for o in answer.options_snapshot if o["is_correct"]]
        return data

    def submit(self, attempt, data):
        return self.client.post(reverse("assessments:attempt_submit", args=[attempt.pk]), data)

    def expire(self, attempt, seconds_ago):
        QuizAttempt.objects.filter(pk=attempt.pk).update(expires_at=timezone.now() - timedelta(seconds=seconds_ago))


class StartAttemptTests(AttemptTestCase):
    def test_start_creates_snapshot_of_all_questions(self):
        attempt = self.start()
        self.assertEqual((attempt.total_questions, attempt.passing_score_percent, attempt.quiz_title), (4, 60, "Geo"))
        self.assertEqual(attempt.answers.count(), 4)
        single = self.answer(attempt, "single")
        self.assertEqual(single.question_text, "Capital of France?")
        self.assertEqual([o["text"] for o in single.options_snapshot], ["Paris", "Rome", "Berlin"])
        self.assertEqual([o["is_correct"] for o in single.options_snapshot], [True, False, False])
        self.assertIsNone(attempt.expires_at)

    def test_time_limit_sets_server_deadline(self):
        self.quiz.time_limit_minutes = 10
        self.quiz.save()
        attempt = self.start()
        self.assertEqual(attempt.expires_at - attempt.started_at, timedelta(minutes=10))

    def test_starting_twice_resumes_the_same_attempt(self):
        first = self.start()
        self.client.post(reverse("assessments:quiz_start", args=[self.quiz.pk]))
        self.assertEqual(QuizAttempt.objects.filter(owner=self.alice).count(), 1)
        self.assertEqual(self.start().pk, first.pk)

    def test_expired_attempt_is_graded_and_a_new_one_starts(self):
        first = self.start()
        self.expire(first, 3600)
        self.client.post(reverse("assessments:quiz_start", args=[self.quiz.pk]))
        first.refresh_from_db()
        self.assertEqual((first.status, first.auto_submitted), ("submitted", True))
        self.assertEqual(QuizAttempt.objects.filter(owner=self.alice, status="in_progress").count(), 1)

    def test_questions_per_attempt_limits_and_picks_distinct_questions(self):
        self.quiz.questions_per_attempt = 2
        self.quiz.save()
        attempt = self.start()
        question_ids = list(attempt.answers.values_list("question_id", flat=True))
        self.assertEqual((len(question_ids), len(set(question_ids))), (2, 2))

    def test_shuffle_options_keeps_the_same_options(self):
        self.quiz.shuffle_options = True
        self.quiz.save()
        attempt = self.start()
        single = self.answer(attempt, "single")
        self.assertEqual(sorted(o["text"] for o in single.options_snapshot), ["Berlin", "Paris", "Rome"])

    def test_quiz_without_questions_cannot_start(self):
        empty = Quiz.objects.create(owner=self.alice, title="Empty")
        response = self.client.post(reverse("assessments:quiz_start", args=[empty.pk]))
        self.assertRedirects(response, reverse("assessments:quiz_detail", args=[empty.pk]))
        self.assertFalse(QuizAttempt.objects.filter(quiz=empty).exists())

    def test_archived_quiz_cannot_start(self):
        self.quiz.is_archived = True
        self.quiz.save()
        self.client.post(reverse("assessments:quiz_start", args=[self.quiz.pk]))
        self.assertFalse(QuizAttempt.objects.exists())

    def test_attempt_records_subject_and_topic(self):
        subject = Subject.objects.create(owner=self.alice, name="Geography")
        course = Course.objects.create(owner=self.alice, subject=subject, title="Europe")
        topic = Topic.objects.create(owner=self.alice, course=course, title="Capitals")
        self.quiz.subject, self.quiz.course, self.quiz.topic = subject, course, topic
        self.quiz.save()
        attempt = self.start()
        self.assertEqual((attempt.subject, attempt.topic), (subject, topic))


class SecrecyTests(AttemptTestCase):
    def test_take_page_never_exposes_correct_answers_or_explanations(self):
        attempt = self.start()
        response = self.client.get(reverse("assessments:attempt_take", args=[attempt.pk]))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("Capital of France?", content)
        self.assertNotIn("is_correct", content)
        self.assertNotIn("Jupiter", content)  # short answer ka accepted answer
        self.assertNotIn("secret-explanation", content)
        self.assertNotIn("Paris is the capital", content)
        for item in response.context["items"]:
            self.assertTrue(all(set(option) == {"id", "text"} for option in item["options"]))

    def test_result_page_is_hidden_until_submission(self):
        attempt = self.start()
        url = reverse("assessments:attempt_result", args=[attempt.pk])
        self.assertRedirects(self.client.get(url), reverse("assessments:attempt_take", args=[attempt.pk]))

    def test_result_shows_answers_and_explanations_after_submission(self):
        attempt = self.start()
        self.submit(attempt, self.correct_data(attempt))
        response = self.client.get(reverse("assessments:attempt_result", args=[attempt.pk]))
        self.assertContains(response, "Paris is the capital.")
        self.assertContains(response, "Jupiter")

    def test_other_users_attempt_pages_return_404(self):
        attempt = self.start()
        self.client.force_login(self.bob)
        for name in ("attempt_take", "attempt_result"):
            self.assertEqual(self.client.get(reverse(f"assessments:{name}", args=[attempt.pk])).status_code, 404, name)
        for name in ("attempt_save", "attempt_submit"):
            self.assertEqual(self.client.post(reverse(f"assessments:{name}", args=[attempt.pk])).status_code, 404, name)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, "in_progress")


class SaveProgressTests(AttemptTestCase):
    def save(self, attempt, data):
        return self.client.post(reverse("assessments:attempt_save", args=[attempt.pk]), data)

    def test_save_stores_answers_and_review_mark(self):
        attempt = self.start()
        single, short = self.answer(attempt, "single"), self.answer(attempt, "short")
        paris = option_id(single, "Paris")
        response = self.save(attempt, {f"q_{single.pk}": [str(paris)], f"review_{single.pk}": "on", f"q_{short.pk}": "  jupiter  "})
        self.assertEqual(response.json(), {"saved": True})
        single.refresh_from_db()
        short.refresh_from_db()
        self.assertEqual((single.selected_option_ids, single.marked_for_review), ([paris], True))
        self.assertEqual(short.text_answer, "jupiter")

    def test_invalid_option_ids_are_ignored_and_single_keeps_only_one(self):
        attempt = self.start()
        single = self.answer(attempt, "single")
        paris, rome = option_id(single, "Paris"), option_id(single, "Rome")
        self.save(attempt, {f"q_{single.pk}": ["999999", "abc", str(paris), str(rome)]})
        single.refresh_from_db()
        self.assertEqual(single.selected_option_ids, [paris])

    def test_option_ids_from_another_question_are_ignored(self):
        attempt = self.start()
        single, multi = self.answer(attempt, "single"), self.answer(attempt, "multiple")
        foreign = option_id(multi, "2")
        self.save(attempt, {f"q_{single.pk}": [str(foreign)]})
        single.refresh_from_db()
        self.assertEqual(single.selected_option_ids, [])

    def test_save_after_submission_returns_409_with_result_url(self):
        attempt = self.start()
        self.submit(attempt, {})
        response = self.save(attempt, {})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["redirect"], reverse("assessments:attempt_result", args=[attempt.pk]))

    def test_save_after_deadline_finishes_the_attempt(self):
        attempt = self.start()
        self.expire(attempt, GRACE_SECONDS + 60)
        response = self.save(attempt, {})
        self.assertEqual(response.status_code, 409)
        attempt.refresh_from_db()
        self.assertEqual((attempt.status, attempt.auto_submitted), ("submitted", True))


class SubmitAndGradingTests(AttemptTestCase):
    def test_all_correct_scores_100_and_passes(self):
        attempt = self.start()
        response = self.submit(attempt, self.correct_data(attempt))
        self.assertRedirects(response, reverse("assessments:attempt_result", args=[attempt.pk]))
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, "submitted")
        self.assertIsNotNone(attempt.submitted_at)
        self.assertEqual((attempt.correct_count, attempt.wrong_count, attempt.unanswered_count), (4, 0, 0))
        self.assertEqual((attempt.points_earned, attempt.points_possible, float(attempt.score_percent)), (4, 4, 100.0))
        self.assertTrue(attempt.passed)
        self.assertFalse(attempt.auto_submitted)
        self.assertTrue(all(a.is_correct for a in attempt.answers.all()))

    def test_mixed_answers_count_correct_wrong_and_unanswered(self):
        attempt = self.start()
        single, multi, short = self.answer(attempt, "single"), self.answer(attempt, "multiple"), self.answer(attempt, "short")
        data = {
            f"q_{single.pk}": [str(option_id(single, "Rome"))],  # wrong
            f"q_{multi.pk}": [str(option_id(multi, "2")), str(option_id(multi, "3"))],  # correct
            f"q_{short.pk}": "Saturn",  # wrong
            # true/false: jawab nahi
        }
        self.submit(attempt, data)
        attempt.refresh_from_db()
        self.assertEqual((attempt.correct_count, attempt.wrong_count, attempt.unanswered_count), (1, 2, 1))
        self.assertEqual(float(attempt.score_percent), 25.0)
        self.assertFalse(attempt.passed)
        self.assertEqual(attempt.accuracy_percent, 33)

    def test_points_are_weighted(self):
        self.q_single.points = 3
        self.q_single.save()
        attempt = self.start()
        single = self.answer(attempt, "single")
        self.submit(attempt, {f"q_{single.pk}": [str(option_id(single, "Paris"))]})
        attempt.refresh_from_db()
        self.assertEqual((attempt.points_earned, attempt.points_possible, float(attempt.score_percent)), (3, 6, 50.0))

    def test_submitting_twice_does_not_regrade(self):
        attempt = self.start()
        self.submit(attempt, self.correct_data(attempt))
        self.submit(attempt, {})  # khaali data: pehle result ko nahi badalna chahiye
        attempt.refresh_from_db()
        self.assertEqual(attempt.correct_count, 4)

    def test_snapshot_protects_result_from_later_question_edits(self):
        attempt = self.start()
        single = self.answer(attempt, "single")
        paris = option_id(single, "Paris")
        self.q_single.options.all().delete()  # quiz baad mein badal diya gaya
        self.submit(attempt, {f"q_{single.pk}": [str(paris)]})
        single.refresh_from_db()
        self.assertTrue(single.is_correct)

    def test_history_survives_quiz_deletion(self):
        attempt = self.start()
        self.submit(attempt, self.correct_data(attempt))
        self.quiz.delete()
        attempt.refresh_from_db()
        self.assertIsNone(attempt.quiz)
        response = self.client.get(reverse("assessments:attempt_result", args=[attempt.pk]))
        self.assertContains(response, "Geo")


class TimerTests(AttemptTestCase):
    def test_opening_an_expired_attempt_auto_submits_saved_answers(self):
        attempt = self.start()
        single = self.answer(attempt, "single")
        self.client.post(
            reverse("assessments:attempt_save", args=[attempt.pk]), {f"q_{single.pk}": [str(option_id(single, "Paris"))]}
        )
        self.expire(attempt, 300)
        response = self.client.get(reverse("assessments:attempt_take", args=[attempt.pk]))
        self.assertRedirects(response, reverse("assessments:attempt_result", args=[attempt.pk]))
        attempt.refresh_from_db()
        self.assertEqual((attempt.status, attempt.auto_submitted, attempt.correct_count), ("submitted", True, 1))

    def test_answers_within_grace_window_are_accepted(self):
        attempt = self.start()
        self.expire(attempt, 2)  # 2 second late, par grace ke andar
        self.submit(attempt, self.correct_data(attempt))
        attempt.refresh_from_db()
        self.assertTrue(attempt.auto_submitted)
        self.assertEqual(attempt.correct_count, 4)

    def test_answers_after_grace_window_are_ignored(self):
        attempt = self.start()
        single = self.answer(attempt, "single")
        self.client.post(  # deadline se pehle ka save
            reverse("assessments:attempt_save", args=[attempt.pk]), {f"q_{single.pk}": [str(option_id(single, "Paris"))]}
        )
        self.expire(attempt, GRACE_SECONDS + 60)
        self.submit(attempt, self.correct_data(attempt))  # late: sab sahi bheja, par ignore hona chahiye
        attempt.refresh_from_db()
        self.assertTrue(attempt.auto_submitted)
        self.assertEqual(attempt.correct_count, 1)

    def test_on_time_submission_is_not_marked_auto_submitted(self):
        self.quiz.time_limit_minutes = 30
        self.quiz.save()
        attempt = self.start()
        self.submit(attempt, self.correct_data(attempt))
        attempt.refresh_from_db()
        self.assertFalse(attempt.auto_submitted)

    def test_take_page_reports_remaining_time(self):
        self.quiz.time_limit_minutes = 30
        self.quiz.save()
        attempt = self.start()
        response = self.client.get(reverse("assessments:attempt_take", args=[attempt.pk]))
        self.assertTrue(0 < response.context["remaining_seconds"] <= 30 * 60)


class HistoryTests(AttemptTestCase):
    def test_history_lists_only_own_submitted_attempts(self):
        done = self.start()
        self.submit(done, self.correct_data(done))
        self.start()  # ye in-progress hai: history mein nahi aana chahiye
        bob_quiz = Quiz.objects.create(owner=self.bob, title="Bob quiz")
        QuizAttempt.objects.create(owner=self.bob, quiz=bob_quiz, quiz_title="Bob quiz", status="submitted", score_percent=50)
        response = self.client.get(reverse("assessments:attempt_history"))
        self.assertEqual([a.pk for a in response.context["attempts"]], [done.pk])

    def test_history_result_filter(self):
        attempt = self.start()
        self.submit(attempt, self.correct_data(attempt))
        url = reverse("assessments:attempt_history")
        self.assertEqual(len(self.client.get(url, {"result": "passed"}).context["attempts"]), 1)
        self.assertEqual(len(self.client.get(url, {"result": "failed"}).context["attempts"]), 0)