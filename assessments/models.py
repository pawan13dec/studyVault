from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from core.models import OwnedModel
from learning.models import Course, Subject, Topic
from resources.services.links import learning_link_errors

MAX_QUESTIONS_PER_QUIZ = 200


class Quiz(OwnedModel):
    class Difficulty(models.TextChoices):
        EASY = "easy", "Easy"
        MEDIUM = "medium", "Medium"
        HARD = "hard", "Hard"

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    # Subject/course/topic delete ho to quiz bacha rahe (SET_NULL).
    subject = models.ForeignKey(Subject, null=True, blank=True, on_delete=models.SET_NULL, related_name="quizzes")
    course = models.ForeignKey(Course, null=True, blank=True, on_delete=models.SET_NULL, related_name="quizzes")
    topic = models.ForeignKey(Topic, null=True, blank=True, on_delete=models.SET_NULL, related_name="quizzes")
    difficulty = models.CharField(max_length=10, choices=Difficulty.choices, default=Difficulty.MEDIUM)

    # null = koi time limit nahi
    time_limit_minutes = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(600)]
    )
    passing_score_percent = models.PositiveSmallIntegerField(
        default=60, validators=[MinValueValidator(1), MaxValueValidator(100)]
    )
    # null = saare questions; warna har attempt mein itne random questions
    questions_per_attempt = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(MAX_QUESTIONS_PER_QUIZ)]
    )
    shuffle_questions = models.BooleanField(default=True)
    shuffle_options = models.BooleanField(default=True)
    is_archived = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "is_archived", "-created_at"], name="quiz_owner_archived_idx"),
        ]

    def clean(self):
        super().clean()
        errors = learning_link_errors(self)
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return self.title


class Question(OwnedModel):
    class Type(models.TextChoices):
        SINGLE = "single", "Single correct answer"
        MULTIPLE = "multiple", "Multiple correct answers"
        TRUE_FALSE = "true_false", "True / False"
        SHORT = "short", "Short answer"

    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="questions")
    question_type = models.CharField(max_length=12, choices=Type.choices, default=Type.SINGLE)
    text = models.TextField()
    explanation = models.TextField(blank=True)
    points = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(100)])
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        indexes = [models.Index(fields=["quiz", "order"], name="question_quiz_order_idx")]

    def clean(self):
        super().clean()
        if self.quiz_id and self.owner_id and self.quiz.owner_id != self.owner_id:
            raise ValidationError({"quiz": "You can only add questions to quizzes that you own."})

    def __str__(self):
        return self.text[:80]


class AnswerOption(OwnedModel):
    """MCQ ka option. Short-answer question mein har row ek 'accepted answer' hai (is_correct=True)."""

    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="options")
    text = models.CharField(max_length=255)
    is_correct = models.BooleanField(default=False)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.text


TYPE_HINTS = {
    Question.Type.SINGLE: "Select one answer",
    Question.Type.MULTIPLE: "Select all that apply",
    Question.Type.TRUE_FALSE: "True or false",
    Question.Type.SHORT: "Type your answer",
}


class QuizAttempt(OwnedModel):
    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "In progress"
        SUBMITTED = "submitted", "Submitted"

    # Quiz delete hone par history bachi rahe: quiz SET_NULL + title ka snapshot.
    quiz = models.ForeignKey(Quiz, null=True, on_delete=models.SET_NULL, related_name="attempts")
    quiz_title = models.CharField(max_length=200)
    subject = models.ForeignKey(Subject, null=True, blank=True, on_delete=models.SET_NULL, related_name="quiz_attempts")
    topic = models.ForeignKey(Topic, null=True, blank=True, on_delete=models.SET_NULL, related_name="quiz_attempts")

    status = models.CharField(max_length=12, choices=Status.choices, default=Status.IN_PROGRESS)
    passing_score_percent = models.PositiveSmallIntegerField(default=60)

    started_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)  # server-side deadline
    submitted_at = models.DateTimeField(null=True, blank=True)
    auto_submitted = models.BooleanField(default=False)  # time khatam hone par submit hua?

    total_questions = models.PositiveSmallIntegerField(default=0)
    correct_count = models.PositiveSmallIntegerField(default=0)
    wrong_count = models.PositiveSmallIntegerField(default=0)
    unanswered_count = models.PositiveSmallIntegerField(default=0)
    points_earned = models.PositiveIntegerField(default=0)
    points_possible = models.PositiveIntegerField(default=0)
    score_percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    passed = models.BooleanField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        indexes = [
            models.Index(fields=["owner", "status", "-started_at"], name="attempt_owner_status_idx"),
        ]
        constraints = [
            # Ek user ka ek quiz par ek hi time mein sirf ek in-progress attempt.
            models.UniqueConstraint(
                fields=["owner", "quiz"],
                condition=Q(status="in_progress"),
                name="one_active_attempt_per_quiz",
            ),
        ]

    def is_expired(self, now=None) -> bool:
        return self.expires_at is not None and (now or timezone.now()) > self.expires_at

    def seconds_remaining(self, now=None):
        if self.expires_at is None:
            return None
        return max(0, int((self.expires_at - (now or timezone.now())).total_seconds()))

    @property
    def accuracy_percent(self):
        """Jo questions attempt kiye unmein se kitne sahi (score se alag cheez)."""
        attempted = self.correct_count + self.wrong_count
        return round(self.correct_count * 100 / attempted) if attempted else None

    def __str__(self):
        return f"{self.quiz_title} ({self.get_status_display()})"


class AttemptAnswer(OwnedModel):
    """Ek attempt mein ek question. Question aur options ka SNAPSHOT yahin rehta hai,
    isliye baad mein quiz edit/delete hone par bhi purana result wahi rehta hai."""

    attempt = models.ForeignKey(QuizAttempt, on_delete=models.CASCADE, related_name="answers")
    question = models.ForeignKey(Question, null=True, on_delete=models.SET_NULL, related_name="attempt_answers")
    position = models.PositiveSmallIntegerField()

    question_type = models.CharField(max_length=12, choices=Question.Type.choices)
    question_text = models.TextField()
    explanation = models.TextField(blank=True)
    points = models.PositiveSmallIntegerField(default=1)
    # [{"id": 1, "text": "Paris", "is_correct": true}, ...]  (dikhaye gaye order mein).
    # SERVER-ONLY: take page ko kabhi poora snapshot nahi diya jata.
    options_snapshot = models.JSONField(default=list)

    selected_option_ids = models.JSONField(default=list)
    text_answer = models.CharField(max_length=255, blank=True)
    marked_for_review = models.BooleanField(default=False)

    is_correct = models.BooleanField(null=True, blank=True)  # submit se pehle None
    points_awarded = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["attempt", "position"], name="unique_position_per_attempt"),
        ]

    @property
    def is_answered(self) -> bool:
        return bool(self.selected_option_ids) or bool(self.text_answer.strip())

    @property
    def type_hint(self) -> str:
        return TYPE_HINTS.get(self.question_type, "")

    def public_options(self) -> list[dict]:
        """Quiz dete waqt browser ko sirf id + text (correctness NAHI)."""
        return [{"id": option["id"], "text": option["text"]} for option in self.options_snapshot]

    def option_rows(self) -> list[dict]:
        """Result page ke liye: har option ke saath correct/selected flags."""
        selected = set(self.selected_option_ids)
        return [
            {"text": option["text"], "is_correct": option["is_correct"], "selected": option["id"] in selected}
            for option in self.options_snapshot
        ]

    def accepted_answers(self) -> list[str]:
        return [option["text"] for option in self.options_snapshot if option["is_correct"]]