from datetime import timedelta

from django.test import TestCase
from django.urls import reverse

from guidance.models import ModelVersion
from guidance.tests.helpers import PrivateStorageMixin, WorldMixin
from learning.models import Topic
from planner.models import StudyTask


def message_texts(response):
    return [str(message) for message in response.context["messages"]]


class PredictionViewTests(PrivateStorageMixin, WorldMixin, TestCase):
    url = reverse("guidance:predictions")

    def setUp(self):
        super().setUp()
        self.client.force_login(self.alice)

    def test_page_without_data_explains_what_is_missing(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Not enough data yet")
        self.assertContains(response, "not a guarantee")
        self.assertEqual((response.context["rows_available"], response.context["min_rows"]), (0, 24))
        self.assertIsNone(response.context["active"])

    def test_training_with_too_little_data_shows_a_clear_message(self):
        response = self.client.post(reverse("guidance:train"), follow=True)
        self.assertTrue(any("at least 24" in text for text in message_texts(response)))
        self.assertFalse(ModelVersion.objects.exists())

    def test_training_activates_a_model_and_shows_predictions(self):
        self.make_clean_attempts()
        response = self.client.post(reverse("guidance:train"), follow=True)
        self.assertTrue(any("now active" in text for text in message_texts(response)))
        self.assertEqual(response.context["active"].version, 1)
        self.assertEqual([item.name for item in response.context["predictions"]], ["Weak topic", "Strong topic"])
        self.assertContains(response, "not a guarantee")
        self.assertContains(response, "Weak topic")
        self.assertContains(response, "Model history")

    def test_a_trend_is_shown_without_a_model_and_is_not_called_a_prediction(self):
        topic = Topic.objects.create(owner=self.alice, course=self.course, title="Trendy")
        from guidance.tests.test_registry import RegistryTests

        RegistryTests.add_attempts(self, topic, [30, 40, 50])
        response = self.client.get(self.url)
        self.assertContains(response, "trend only, not a prediction")

    def test_other_users_see_nothing_of_a_trained_model(self):
        self.make_clean_attempts()
        self.client.post(reverse("guidance:train"))
        self.client.force_login(self.bob)
        response = self.client.get(self.url)
        self.assertIsNone(response.context["active"])
        self.assertEqual(response.context["predictions"], [])
        self.assertNotContains(response, "Weak topic")

    def test_train_requires_post_and_login(self):
        self.assertEqual(self.client.get(reverse("guidance:train")).status_code, 405)
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"{reverse('accounts:login')}?next={self.url}")


class PlanViewTests(WorldMixin, TestCase):
    url = reverse("guidance:plan")

    def setUp(self):
        super().setUp()
        self.client.force_login(self.alice)

    def test_empty_plan_explains_itself(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Nothing to schedule yet")

    def test_plan_lists_tasks_and_apply_adds_suggestions_once(self):
        StudyTask.objects.create(owner=self.alice, title="Revise ORM", due_date=self.today, estimated_minutes=25)
        Topic.objects.filter(pk=self.topic.pk).update(is_completed=True, completed_at=self.now, order=1)
        Topic.objects.create(owner=self.alice, course=self.course, title="Views", order=2)
        response = self.client.get(self.url)
        self.assertContains(response, "Revise ORM")
        self.assertContains(response, "Learn next: Views")
        self.assertEqual(response.context["plan"].creatable_count, 1)

        response = self.client.post(reverse("guidance:plan_apply"), follow=True)
        self.assertTrue(any("Added 1 task" in text for text in message_texts(response)))
        self.assertTrue(StudyTask.objects.filter(owner=self.alice, title="Learn next: Views").exists())
        response = self.client.post(reverse("guidance:plan_apply"), follow=True)
        self.assertTrue(any("Nothing new" in text for text in message_texts(response)))
        self.assertEqual(StudyTask.objects.filter(title="Learn next: Views").count(), 1)

    def test_plan_never_shows_other_users_tasks(self):
        StudyTask.objects.create(owner=self.bob, title="Bob secret", due_date=self.today)
        self.assertNotContains(self.client.get(self.url), "Bob secret")

    def test_apply_requires_post_and_login(self):
        self.assertEqual(self.client.get(reverse("guidance:plan_apply")).status_code, 405)
        self.client.logout()
        self.assertRedirects(self.client.get(self.url), f"{reverse('accounts:login')}?next={self.url}")


class HomeNextStepsTests(WorldMixin, TestCase):
    def test_home_shows_next_topic_and_study_patterns(self):
        Topic.objects.filter(pk=self.topic.pk).update(is_completed=True, completed_at=self.now, order=1)
        Topic.objects.create(owner=self.alice, course=self.course, title="Views", order=2)
        self.client.force_login(self.alice)
        response = self.client.get(reverse("guidance:home"))
        self.assertContains(response, "Up next to learn")
        self.assertContains(response, "Views")
        self.assertContains(response, "Next in Django (1 of 2 topics done)")
        self.assertContains(response, "Log some study time to see your patterns")
        self.assertContains(response, reverse("guidance:predictions"))
        self.assertContains(response, reverse("guidance:plan"))

    def test_home_suggests_a_practice_quiz_for_a_weak_area(self):
        from assessments.models import Quiz
        from assessments.tests.test_quizzes import add_question

        self.build_world()
        quiz = Quiz.objects.create(owner=self.alice, title="Practice set", **self.link())
        add_question(quiz)
        self.client.force_login(self.alice)
        response = self.client.get(reverse("guidance:home"))
        self.assertContains(response, "Practice for your weak and revision areas")
        self.assertContains(response, "Practice set")
        self.assertEqual(len(response.context["area_steps"]), 1)

    def test_home_does_not_leak_other_users_steps(self):
        self.build_world()
        self.client.force_login(self.alice)
        self.client.get(reverse("guidance:home"))
        self.client.force_login(self.bob)
        response = self.client.get(reverse("guidance:home"))
        self.assertEqual((response.context["next_topics"], response.context["area_steps"]), ([], []))