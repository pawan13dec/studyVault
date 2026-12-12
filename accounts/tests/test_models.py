from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from learning.models import Course, Subject, Topic

User = get_user_model()


class OwnershipTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice@example.com", "alice", "Str0ng-Passw0rd!x")
        self.bob = User.objects.create_user("bob@example.com", "bob", "Str0ng-Passw0rd!x")
        self.alice_subject = Subject.objects.create(owner=self.alice, name="Python")

    def test_course_cannot_use_another_users_subject(self):
        course = Course(owner=self.bob, subject=self.alice_subject, title="Django")
        with self.assertRaises(ValidationError):
            course.full_clean()

    def test_topic_cannot_use_another_users_course(self):
        course = Course.objects.create(owner=self.alice, subject=self.alice_subject, title="Django")
        topic = Topic(owner=self.bob, course=course, title="Models")
        with self.assertRaises(ValidationError):
            topic.full_clean()

    def test_subject_name_unique_per_owner_only(self):
        Subject.objects.create(owner=self.bob, name="Python")  # alag owner: allowed
        with self.assertRaises(IntegrityError), transaction.atomic():
            Subject.objects.create(owner=self.alice, name="Python")