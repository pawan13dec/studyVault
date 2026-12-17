import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.storage import FileSystemStorage
from django.utils import timezone

from assessments.models import QuizAttempt
from guidance.models import ModelVersion
from interview.models import InterviewQuestion
from learning.models import Course, Subject, Topic
from resources.models import Note
from revision.models import Flashcard, ReviewRecord

User = get_user_model()
PASSWORD = "Str0ng-Passw0rd!x"


class PrivateStorageMixin:
    """Test mein model files real private_media/ mein nahi, temporary folder mein jati hain."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._model_tmp = tempfile.mkdtemp(prefix="studyvault_models_")
        cls._model_field = ModelVersion._meta.get_field("file")
        cls._model_original = cls._model_field.storage
        cls._model_field.storage = FileSystemStorage(location=cls._model_tmp)

    @classmethod
    def tearDownClass(cls):
        cls._model_field.storage = cls._model_original
        shutil.rmtree(cls._model_tmp, ignore_errors=True)
        super().tearDownClass()


class WorldMixin:
    """Alice ka ek chhota 'weak topic' wala data. TestCase ke saath mix karo: class X(WorldMixin, TestCase)."""

    def setUp(self):
        super().setUp()
        self.alice = User.objects.create_user("alice@example.com", "alice", PASSWORD)
        self.bob = User.objects.create_user("bob@example.com", "bob", PASSWORD)
        self.now = timezone.now()
        self.today = timezone.localdate(self.now)
        self.python = Subject.objects.create(owner=self.alice, name="Python")
        self.course = Course.objects.create(owner=self.alice, subject=self.python, title="Django")
        self.topic = Topic.objects.create(owner=self.alice, course=self.course, title="Models")

    def link(self):
        return {"topic": self.topic, "subject": self.python}

    def build_world(self):
        """Topic 'Models' ke liye: 3 kharab quizzes, 1 reviewed + 1 new card, 6 reviews (5 difficult),
        2 interview questions (1 needs revision), 1 note (needs revision)."""
        user, now = self.alice, self.now
        for index, (score, correct, wrong) in enumerate(((30, 3, 7), (40, 4, 6), (50, 5, 5))):
            QuizAttempt.objects.create(
                owner=user, quiz_title="Models quiz", status="submitted", score_percent=Decimal(score),
                passing_score_percent=60, correct_count=correct, wrong_count=wrong, total_questions=10,
                submitted_at=now - timedelta(days=3 - index), **self.link(),
            )
        card = Flashcard.objects.create(
            owner=user, front="What is a model?", back="x", review_count=3, interval_days=1, lapses=2,
            due_date=self.today - timedelta(days=2), last_reviewed_at=now - timedelta(days=1), **self.link(),
        )
        Flashcard.objects.create(owner=user, front="A new card", back="x", **self.link())
        for index, rating in enumerate(["difficult"] * 5 + ["medium"]):
            ReviewRecord.objects.create(
                owner=user, card=card, rating=rating, reviewed_at=now - timedelta(days=1, hours=index),
                interval_before=1, interval_after=1, ease_after=Decimal("2.30"), due_after=self.today,
            )
        InterviewQuestion.objects.create(owner=user, text="What is a model in Django?", status="needs_revision", **self.link())
        InterviewQuestion.objects.create(owner=user, text="What is a field?", status="learning", **self.link())
        Note.objects.create(owner=user, title="Models notes", revision_status="needs_revision", **self.link())
        return card

    def make_clean_attempts(self, n_each=30):
        """Do topics: 'Strong topic' (~85%) aur 'Weak topic' (~35%), roz ek-ek attempt. Features se bilkul alag hote hain,
        isliye model ko seekhna aasaan hai. Rows = 2 * n_each - 2."""
        strong = Topic.objects.create(owner=self.alice, course=self.course, title="Strong topic")
        weak = Topic.objects.create(owner=self.alice, course=self.course, title="Weak topic")
        base = self.now - timedelta(days=n_each + 1)
        for i in range(n_each):
            day = base + timedelta(days=i)
            for topic, score, offset in (
                (strong, 85 + ((i * 7) % 11 - 5), timedelta()),
                (weak, 35 + ((i * 5) % 9 - 4), timedelta(hours=1)),
            ):
                QuizAttempt.objects.create(
                    owner=self.alice, quiz_title="Q", status="submitted", score_percent=Decimal(score),
                    passing_score_percent=60, correct_count=score // 10, wrong_count=10 - score // 10,
                    total_questions=10, submitted_at=day + offset, subject=self.python, topic=topic,
                )
        return strong, weak