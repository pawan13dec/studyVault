from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max

from core.forms import BootstrapFormMixin
from resources.form_mixins import LearningLinksFormMixin

from .models import MAX_QUESTIONS_PER_QUIZ, AnswerOption, Question, Quiz
from .services.attempts import normalize_answer

MIN_CHOICES = 2
MAX_CHOICES = 8
MAX_ACCEPTED_ANSWERS = 10
MAX_OPTION_LENGTH = 255


class QuizForm(LearningLinksFormMixin, BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Quiz
        fields = (
            "title", "description", "difficulty", "subject", "course", "topic",
            "time_limit_minutes", "passing_score_percent", "questions_per_attempt",
            "shuffle_questions", "shuffle_options",
        )
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}
        labels = {
            "time_limit_minutes": "Time limit (minutes)",
            "passing_score_percent": "Passing score (%)",
            "questions_per_attempt": "Questions per attempt",
            "shuffle_questions": "Randomize question order",
            "shuffle_options": "Randomize option order",
        }
        help_texts = {
            "time_limit_minutes": "Leave blank for no time limit.",
            "questions_per_attempt": "Leave blank to ask all questions. Otherwise each attempt picks this many at random.",
        }

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.instance.owner = owner
        self.setup_learning_links(owner)

    def clean_title(self):
        return self.cleaned_data["title"].strip()

    def clean(self):
        return self.resolve_learning_links(super().clean())


def parse_option_lines(raw: str) -> list[tuple[str, bool]]:
    """'*Paris\\nLondon' -> [('Paris', True), ('London', False)]. Line ke shuru ka * = correct."""
    items = []
    for line in (raw or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        is_correct = stripped.startswith("*")
        text = stripped[1:].strip() if is_correct else stripped
        if text:
            items.append((text, is_correct))
    return items


class QuestionForm(BootstrapFormMixin, forms.ModelForm):
    options_text = forms.CharField(label="Options", required=False, widget=forms.Textarea(attrs={"rows": 6}))
    true_false_answer = forms.ChoiceField(
        label="Correct answer",
        required=False,
        choices=[("", "— choose —"), ("true", "True"), ("false", "False")],
    )

    field_order = ["question_type", "text", "points", "options_text", "true_false_answer", "explanation"]

    class Meta:
        model = Question
        fields = ("question_type", "text", "points", "explanation")
        widgets = {
            "text": forms.Textarea(attrs={"rows": 3}),
            "explanation": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {"text": "Question", "question_type": "Question type"}

    def __init__(self, *args, owner, quiz, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        self.quiz = quiz
        self.instance.owner = owner
        self.instance.quiz = quiz
        self._parsed_options: list[tuple[str, bool]] = []
        self.fields["explanation"].help_text = "Shown to the learner after the quiz is submitted."
        if self.instance.pk and not self.is_bound:
            self._load_existing_options()

    def _load_existing_options(self):
        options = list(self.instance.options.all())
        question_type = self.instance.question_type
        if question_type == Question.Type.TRUE_FALSE:
            correct = next((option for option in options if option.is_correct), None)
            self.fields["true_false_answer"].initial = (
                "" if correct is None else ("true" if correct.text == "True" else "false")
            )
        elif question_type == Question.Type.SHORT:
            self.fields["options_text"].initial = "\n".join(option.text for option in options)
        else:
            self.fields["options_text"].initial = "\n".join(
                f"*{option.text}" if option.is_correct else option.text for option in options
            )

    def clean(self):
        cleaned = super().clean()
        question_type = cleaned.get("question_type")
        if not question_type:
            return cleaned

        if not self.instance.pk and self.quiz.questions.count() >= MAX_QUESTIONS_PER_QUIZ:
            raise ValidationError(f"A quiz can have at most {MAX_QUESTIONS_PER_QUIZ} questions.")

        if question_type in {Question.Type.SINGLE, Question.Type.MULTIPLE}:
            self._clean_choice_options(cleaned.get("options_text", ""), question_type)
        elif question_type == Question.Type.TRUE_FALSE:
            answer = cleaned.get("true_false_answer")
            if not answer:
                self.add_error("true_false_answer", "Choose the correct answer.")
            else:
                self._parsed_options = [("True", answer == "true"), ("False", answer == "false")]
        else:
            self._clean_short_answers(cleaned.get("options_text", ""))
        return cleaned

    def _clean_choice_options(self, raw, question_type):
        items = parse_option_lines(raw)
        if not MIN_CHOICES <= len(items) <= MAX_CHOICES:
            return self.add_error("options_text", f"Enter between {MIN_CHOICES} and {MAX_CHOICES} options, one per line.")
        if any(len(text) > MAX_OPTION_LENGTH for text, _ in items):
            return self.add_error("options_text", f"Each option must be {MAX_OPTION_LENGTH} characters or fewer.")
        normalized = [normalize_answer(text) for text, _ in items]
        if len(set(normalized)) != len(normalized):
            return self.add_error("options_text", "Options must be different from each other.")
        correct_count = sum(1 for _, is_correct in items if is_correct)
        if question_type == Question.Type.SINGLE and correct_count != 1:
            return self.add_error("options_text", "Mark exactly ONE correct option by starting its line with *")
        if question_type == Question.Type.MULTIPLE and correct_count < 1:
            return self.add_error("options_text", "Mark at least one correct option by starting its line with *")
        self._parsed_options = items

    def _clean_short_answers(self, raw):
        accepted, seen = [], set()
        for text, _ in parse_option_lines(raw):  # leading * yahan ignore: sab accepted answers hain
            key = normalize_answer(text)
            if key not in seen:
                seen.add(key)
                accepted.append((text, True))
        if not accepted:
            return self.add_error("options_text", "Enter at least one accepted answer.")
        if len(accepted) > MAX_ACCEPTED_ANSWERS:
            return self.add_error("options_text", f"Use at most {MAX_ACCEPTED_ANSWERS} accepted answers.")
        if any(len(text) > MAX_OPTION_LENGTH for text, _ in accepted):
            return self.add_error("options_text", f"Each answer must be {MAX_OPTION_LENGTH} characters or fewer.")
        self._parsed_options = accepted

    def save(self, commit=True):
        """Question + uske options ek transaction mein. (commit argument ignore hota hai: hamesha save.)"""
        question = super().save(commit=False)
        question.owner = self.owner
        question.quiz = self.quiz
        if question.pk is None:
            question.order = (self.quiz.questions.aggregate(highest=Max("order"))["highest"] or 0) + 1
        with transaction.atomic():
            question.save()
            question.options.all().delete()
            AnswerOption.objects.bulk_create(
                [
                    AnswerOption(owner=self.owner, question=question, text=text, is_correct=is_correct, order=position)
                    for position, (text, is_correct) in enumerate(self._parsed_options, start=1)
                ]
            )
        return question