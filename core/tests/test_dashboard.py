from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from learning.models import Course, Subject, Topic

User = get_user_model()


class DashboardIsolationTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", "Str0ng-Passw0rd!x")
        self.bob = User.objects.create_user("bob@example.com", "bob", "Str0ng-Passw0rd!x")

        for name in ("Python", "SQL"):
            Subject.objects.create(owner=self.alice, name=name)
        bob_subject = Subject.objects.create(owner=self.bob, name="Java")
        bob_course = Course.objects.create(owner=self.bob, subject=bob_subject, title="Spring")
        Topic.objects.create(owner=self.bob, course=bob_course, title="Beans", is_completed=True)

    def test_dashboard_shows_only_own_data(self):
        self.client.force_login(self.alice)
        stats = self.client.get(reverse("core:dashboard")).context["stats"]
        self.assertEqual(stats["subjects"], 2)
        self.assertEqual(stats["courses"], 0)
        self.assertEqual(stats["topics"], 0)
        self.assertEqual(stats["topic_completion_percent"], 0)

    def test_completion_percent_calculation(self):
        self.client.force_login(self.bob)
        stats = self.client.get(reverse("core:dashboard")).context["stats"]
        self.assertEqual(stats["topics"], 1)
        self.assertEqual(stats["topic_completion_percent"], 100)