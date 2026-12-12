from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from learning.models import Course, Subject, Topic

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


class LearningTestCase(TestCase):
    """Alice (logged in) aur Bob (dusra user) ka common setup."""

    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.alice_subject = Subject.objects.create(owner=self.alice, name="Python")
        self.alice_course = Course.objects.create(
            owner=self.alice, subject=self.alice_subject, title="Django"
        )
        self.bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        self.bob_course = Course.objects.create(
            owner=self.bob, subject=self.bob_subject, title="Spring"
        )
        self.bob_topic = Topic.objects.create(
            owner=self.bob, course=self.bob_course, title="Beans", order=1
        )
        self.client.force_login(self.alice)


class SubjectTests(LearningTestCase):
    def test_create_subject_sets_owner(self):
        response = self.client.post(reverse("learning:subject_create"), {"name": "SQL"})
        subject = Subject.objects.get(owner=self.alice, name="SQL")
        self.assertRedirects(response, reverse("learning:subject_detail", args=[subject.pk]))

    def test_duplicate_name_is_rejected_case_insensitively(self):
        response = self.client.post(reverse("learning:subject_create"), {"name": "python"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Subject.objects.filter(owner=self.alice).count(), 1)

    def test_same_name_allowed_for_different_user(self):
        self.client.post(reverse("learning:subject_create"), {"name": "Java"})
        self.assertTrue(Subject.objects.filter(owner=self.alice, name="Java").exists())

    def test_list_shows_only_own_subjects(self):
        response = self.client.get(reverse("learning:subject_list"))
        self.assertEqual([s.name for s in response.context["subjects"]], ["Python"])

    def test_search_filters_subjects(self):
        Subject.objects.create(owner=self.alice, name="SQL")
        response = self.client.get(reverse("learning:subject_list"), {"q": "sql"})
        self.assertEqual([s.name for s in response.context["subjects"]], ["SQL"])

    def test_other_users_subject_pages_return_404(self):
        for name in ("subject_detail", "subject_update", "subject_delete"):
            url = reverse(f"learning:{name}", args=[self.bob_subject.pk])
            self.assertEqual(self.client.get(url).status_code, 404, name)
        response = self.client.post(reverse("learning:subject_delete", args=[self.bob_subject.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Subject.objects.filter(pk=self.bob_subject.pk).exists())

    def test_delete_subject_removes_courses_and_topics(self):
        Topic.objects.create(owner=self.alice, course=self.alice_course, title="Models")
        self.client.post(reverse("learning:subject_delete", args=[self.alice_subject.pk]))
        self.assertFalse(Subject.objects.filter(owner=self.alice).exists())
        self.assertFalse(Course.objects.filter(owner=self.alice).exists())
        self.assertFalse(Topic.objects.filter(owner=self.alice).exists())

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        url = reverse("learning:subject_list")
        self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")


class CourseTests(LearningTestCase):
    def test_create_course_in_own_subject(self):
        response = self.client.post(
            reverse("learning:course_create"),
            {"subject": self.alice_subject.pk, "title": "Flask", "description": ""},
        )
        course = Course.objects.get(title="Flask")
        self.assertEqual(course.owner, self.alice)
        self.assertRedirects(response, reverse("learning:course_detail", args=[course.pk]))

    def test_cannot_create_course_in_another_users_subject(self):
        response = self.client.post(
            reverse("learning:course_create"),
            {"subject": self.bob_subject.pk, "title": "Flask", "description": ""},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Course.objects.filter(title="Flask").exists())

    def test_duplicate_title_in_same_subject_is_rejected(self):
        response = self.client.post(
            reverse("learning:course_create"),
            {"subject": self.alice_subject.pk, "title": "django", "description": ""},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Course.objects.filter(owner=self.alice).count(), 1)

    def test_filter_by_another_users_subject_returns_nothing(self):
        response = self.client.get(reverse("learning:course_list"), {"subject": self.bob_subject.pk})
        self.assertEqual(len(response.context["courses"]), 0)

    def test_other_users_course_pages_return_404(self):
        for name in ("course_detail", "course_update", "course_delete"):
            url = reverse(f"learning:{name}", args=[self.bob_course.pk])
            self.assertEqual(self.client.get(url).status_code, 404, name)


class TopicTests(LearningTestCase):
    def _make_topics(self, count=3):
        return [
            Topic.objects.create(owner=self.alice, course=self.alice_course, title=f"T{i}", order=i)
            for i in range(1, count + 1)
        ]

    def test_new_topics_are_appended_in_order(self):
        url = reverse("learning:topic_create", args=[self.alice_course.pk])
        self.client.post(url, {"title": "Models"})
        self.client.post(url, {"title": "Views"})
        rows = list(
            Topic.objects.filter(course=self.alice_course).order_by("order").values_list("title", "order")
        )
        self.assertEqual(rows, [("Models", 1), ("Views", 2)])

    def test_cannot_add_topic_to_another_users_course(self):
        url = reverse("learning:topic_create", args=[self.bob_course.pk])
        self.assertEqual(self.client.post(url, {"title": "Hack"}).status_code, 404)
        self.assertFalse(Topic.objects.filter(title="Hack").exists())

    def test_toggle_marks_completed_and_back(self):
        topic = self._make_topics(1)[0]
        url = reverse("learning:topic_toggle", args=[topic.pk])
        self.client.post(url)
        topic.refresh_from_db()
        self.assertTrue(topic.is_completed)
        self.assertIsNotNone(topic.completed_at)
        self.client.post(url)
        topic.refresh_from_db()
        self.assertFalse(topic.is_completed)
        self.assertIsNone(topic.completed_at)

    def test_cannot_toggle_another_users_topic(self):
        response = self.client.post(reverse("learning:topic_toggle", args=[self.bob_topic.pk]))
        self.assertEqual(response.status_code, 404)
        self.bob_topic.refresh_from_db()
        self.assertFalse(self.bob_topic.is_completed)

    def test_toggle_requires_post(self):
        topic = self._make_topics(1)[0]
        self.assertEqual(self.client.get(reverse("learning:topic_toggle", args=[topic.pk])).status_code, 405)

    def test_move_up_swaps_positions(self):
        _, t2, t3 = self._make_topics(3)
        self.client.post(reverse("learning:topic_move", args=[t3.pk]), {"direction": "up"})
        t2.refresh_from_db()
        t3.refresh_from_db()
        self.assertEqual((t3.order, t2.order), (2, 3))

    def test_move_first_topic_up_changes_nothing(self):
        t1, _, _ = self._make_topics(3)
        self.client.post(reverse("learning:topic_move", args=[t1.pk]), {"direction": "up"})
        t1.refresh_from_db()
        self.assertEqual(t1.order, 1)

    def test_move_with_invalid_direction_returns_400(self):
        t1 = self._make_topics(1)[0]
        response = self.client.post(reverse("learning:topic_move", args=[t1.pk]), {"direction": "left"})
        self.assertEqual(response.status_code, 400)

    def test_course_progress_percentage(self):
        topics = self._make_topics(4)
        self.client.post(reverse("learning:topic_toggle", args=[topics[0].pk]))
        response = self.client.get(reverse("learning:course_detail", args=[self.alice_course.pk]))
        self.assertEqual(response.context["progress_percent"], 25)