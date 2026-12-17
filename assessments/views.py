from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404
from django.urls import reverse, reverse_lazy
from django.utils.functional import cached_property
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from learning.mixins import ListFilterContextMixin, OwnerFormKwargsMixin, OwnerQuerysetMixin
from learning.models import Subject
from resources.views import redirect_back

from .forms import QuestionForm, QuizForm
from .models import Question, Quiz, QuizAttempt

Status = QuizAttempt.Status


# --------------------------------------------------------------------------- Quizzes
class QuizListView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = Quiz
    template_name = "assessments/quiz_list.html"
    context_object_name = "quizzes"
    paginate_by = 9

    def get_mode(self) -> str:
        return "archived" if self.request.GET.get("view") == "archived" else "active"

    def get_queryset(self):
        queryset = (
            super()
            .get_queryset()
            .select_related("subject", "topic")
            .filter(is_archived=self.get_mode() == "archived")
            .annotate(
                question_count=Count("questions", distinct=True),
                attempt_count=Count("attempts", filter=Q(attempts__status=Status.SUBMITTED), distinct=True),
                best_score=Max("attempts__score_percent", filter=Q(attempts__status=Status.SUBMITTED)),
                active_attempt_id=Max("attempts__pk", filter=Q(attempts__status=Status.IN_PROGRESS)),
            )
        )
        params = self.request.GET
        q = params.get("q", "").strip()
        if q:
            queryset = queryset.filter(Q(title__icontains=q) | Q(description__icontains=q))
        subject = params.get("subject", "")
        if subject.isdigit():
            queryset = queryset.filter(subject_id=int(subject))
        difficulty = params.get("difficulty", "")
        if difficulty in Quiz.Difficulty.values:
            queryset = queryset.filter(difficulty=difficulty)
        return queryset.order_by("-created_at", "-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        params = self.request.GET
        context.update(
            {
                "mode": self.get_mode(),
                "counts": Quiz.objects.filter(owner=user).aggregate(
                    active=Count("pk", filter=Q(is_archived=False)),
                    archived=Count("pk", filter=Q(is_archived=True)),
                ),
                "filter_subjects": Subject.objects.filter(owner=user),
                "difficulty_choices": Quiz.Difficulty.choices,
                "selected_subject": params.get("subject", ""),
                "selected_difficulty": params.get("difficulty", ""),
            }
        )
        return context


class QuizDetailView(OwnerQuerysetMixin, DetailView):
    model = Quiz
    template_name = "assessments/quiz_detail.html"
    context_object_name = "quiz"

    def get_queryset(self):
        return super().get_queryset().select_related("subject", "course", "topic")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        quiz, user = context["quiz"], self.request.user
        context["questions"] = quiz.questions.prefetch_related("options")
        context["recent_attempts"] = QuizAttempt.objects.filter(owner=user, quiz=quiz, status=Status.SUBMITTED)[:5]
        context["active_attempt"] = QuizAttempt.objects.filter(owner=user, quiz=quiz, status=Status.IN_PROGRESS).first()
        return context


class QuizCreateView(LoginRequiredMixin, OwnerFormKwargsMixin, SuccessMessageMixin, CreateView):
    model = Quiz
    form_class = QuizForm
    template_name = "assessments/quiz_form.html"
    extra_context = {"heading": "New quiz", "submit_label": "Create quiz"}
    success_message = "Quiz created. Now add some questions."

    def get_success_url(self):
        return reverse("assessments:quiz_detail", args=[self.object.pk])


class QuizUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, SuccessMessageMixin, UpdateView):
    model = Quiz
    form_class = QuizForm
    template_name = "assessments/quiz_form.html"
    extra_context = {"heading": "Edit quiz", "submit_label": "Save changes"}
    success_message = "Quiz updated."

    def get_success_url(self):
        return reverse("assessments:quiz_detail", args=[self.object.pk])


class QuizDeleteView(OwnerQuerysetMixin, SuccessMessageMixin, DeleteView):
    model = Quiz
    template_name = "learning/confirm_delete.html"  # Phase 2 ka generic template
    success_url = reverse_lazy("assessments:quiz_list")
    extra_context = {
        "heading": "Delete quiz",
        "warning": "All questions in this quiz will be deleted. Your past results stay in your history.",
    }
    success_message = "Quiz deleted."


@login_required
@require_POST
def quiz_archive(request, pk):
    quiz = get_object_or_404(Quiz, pk=pk, owner=request.user)
    quiz.is_archived = not quiz.is_archived
    quiz.save(update_fields=["is_archived", "updated_at"])
    messages.success(request, "Quiz archived." if quiz.is_archived else "Quiz restored.")
    return redirect_back(request, "assessments:quiz_detail", quiz.pk)


# --------------------------------------------------------------------------- Questions
class QuestionCreateView(LoginRequiredMixin, SuccessMessageMixin, CreateView):
    model = Question
    form_class = QuestionForm
    template_name = "assessments/question_form.html"
    success_message = "Question added."

    @cached_property
    def quiz(self):
        # Sirf user ka apna quiz; warna 404.
        return get_object_or_404(Quiz, pk=self.kwargs["quiz_pk"], owner=self.request.user)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update(owner=self.request.user, quiz=self.quiz)
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(quiz=self.quiz, heading="Add question", submit_label="Save question", show_add_another=True)
        return context

    def get_success_url(self):
        if "add_another" in self.request.POST:
            return reverse("assessments:question_create", args=[self.quiz.pk])
        return reverse("assessments:quiz_detail", args=[self.quiz.pk])


class QuestionUpdateView(OwnerQuerysetMixin, SuccessMessageMixin, UpdateView):
    model = Question
    form_class = QuestionForm
    template_name = "assessments/question_form.html"
    success_message = "Question updated."

    def get_queryset(self):
        return super().get_queryset().select_related("quiz").prefetch_related("options")

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update(owner=self.request.user, quiz=self.object.quiz)
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(quiz=self.object.quiz, heading="Edit question", submit_label="Save changes")
        return context

    def get_success_url(self):
        return reverse("assessments:quiz_detail", args=[self.object.quiz_id])


class QuestionDeleteView(OwnerQuerysetMixin, SuccessMessageMixin, DeleteView):
    model = Question
    template_name = "learning/confirm_delete.html"
    extra_context = {"heading": "Delete question", "warning": "This cannot be undone."}
    success_message = "Question deleted."

    def get_success_url(self):
        return reverse("assessments:quiz_detail", args=[self.object.quiz_id])