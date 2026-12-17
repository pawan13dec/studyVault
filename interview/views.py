from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from learning.mixins import ListFilterContextMixin, OwnerFormKwargsMixin, OwnerQuerysetMixin
from resources.material_views import LearningPrefillMixin
from resources.models import Tag
from resources.services.notes import set_object_tags
from resources.views import redirect_back

from .forms import AnswerForm, InterviewQuestionForm
from .models import InterviewAnswer, InterviewQuestion
from .services.answers import set_answer
from .services.readiness import percent
from .services.starter import import_starter_questions

Status = InterviewQuestion.Status


# --------------------------------------------------------------------------- Question bank
class QuestionListView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = InterviewQuestion
    template_name = "interview/question_list.html"
    context_object_name = "questions"
    paginate_by = 15
    MODES = {"all", "new", "learning", "needs_revision", "mastered", "saved"}

    def get_mode(self) -> str:
        mode = self.request.GET.get("view", "all")
        return mode if mode in self.MODES else "all"

    def get_queryset(self):
        queryset = (
            super()
            .get_queryset()
            .select_related("subject")
            .prefetch_related("tags")
            .annotate(has_answer=Exists(InterviewAnswer.objects.filter(question=OuterRef("pk"))))
        )
        mode = self.get_mode()
        if mode == "saved":
            queryset = queryset.filter(is_saved=True)
        elif mode != "all":
            queryset = queryset.filter(status=mode)

        params = self.request.GET
        q = params.get("q", "").strip()
        if q:
            queryset = queryset.filter(
                Q(text__icontains=q) | Q(explanation__icontains=q) | Q(answer__text__icontains=q)
            )
        category = params.get("category", "")
        if category in InterviewQuestion.Category.values:
            queryset = queryset.filter(category=category)
        difficulty = params.get("difficulty", "")
        if difficulty in InterviewQuestion.Difficulty.values:
            queryset = queryset.filter(difficulty=difficulty)
        tag = params.get("tag", "")
        if tag.isdigit():
            queryset = queryset.filter(tags__pk=int(tag))
        return queryset.order_by("-created_at", "-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        params = self.request.GET
        counts = InterviewQuestion.objects.filter(owner=user).aggregate(
            total=Count("pk"),
            new=Count("pk", filter=Q(status=Status.NEW)),
            learning=Count("pk", filter=Q(status=Status.LEARNING)),
            needs_revision=Count("pk", filter=Q(status=Status.NEEDS_REVISION)),
            mastered=Count("pk", filter=Q(status=Status.MASTERED)),
            saved=Count("pk", filter=Q(is_saved=True)),
        )
        context.update(
            {
                "mode": self.get_mode(),
                "counts": counts,
                "readiness_percent": percent(counts["mastered"], counts["total"]),
                "filter_tags": Tag.objects.filter(owner=user)
                .annotate(question_count=Count("interview_questions"))
                .filter(question_count__gt=0),
                "category_choices": InterviewQuestion.Category.choices,
                "difficulty_choices": InterviewQuestion.Difficulty.choices,
                "selected_category": params.get("category", ""),
                "selected_difficulty": params.get("difficulty", ""),
                "selected_tag": params.get("tag", ""),
            }
        )
        return context


class QuestionDetailView(OwnerQuerysetMixin, DetailView):
    model = InterviewQuestion
    template_name = "interview/question_detail.html"
    context_object_name = "question"

    def get_queryset(self):
        return super().get_queryset().select_related("subject", "course", "topic").prefetch_related("tags")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        question = context["question"]
        answer = getattr(question, "answer", None)
        context.update(
            {
                "answer": answer,
                "answer_form": AnswerForm(initial={"my_answer": answer.text if answer else ""}),
                "history": question.practice_records.all()[:10],
                "status_choices": InterviewQuestion.Status.choices,
            }
        )
        return context


class QuestionCreateView(LoginRequiredMixin, LearningPrefillMixin, OwnerFormKwargsMixin, CreateView):
    model = InterviewQuestion
    form_class = InterviewQuestionForm
    template_name = "interview/question_form.html"
    extra_context = {"heading": "Add question", "submit_label": "Save question"}

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save()
            set_object_tags(self.object, form.cleaned_data["tags_text"])
            set_answer(self.object, form.cleaned_data["my_answer"])
        messages.success(self.request, "Question added.")
        return redirect("interview:question_detail", pk=self.object.pk)


class QuestionUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, UpdateView):
    model = InterviewQuestion
    form_class = InterviewQuestionForm
    template_name = "interview/question_form.html"
    extra_context = {"heading": "Edit question", "submit_label": "Save changes"}

    def get_queryset(self):
        return super().get_queryset().prefetch_related("tags")

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save()
            set_object_tags(self.object, form.cleaned_data["tags_text"])
            set_answer(self.object, form.cleaned_data["my_answer"])
        messages.success(self.request, "Question updated.")
        return redirect("interview:question_detail", pk=self.object.pk)


class QuestionDeleteView(OwnerQuerysetMixin, SuccessMessageMixin, DeleteView):
    model = InterviewQuestion
    template_name = "learning/confirm_delete.html"  # Phase 2 ka generic template
    success_url = reverse_lazy("interview:question_list")
    extra_context = {
        "heading": "Delete question",
        "warning": "Your answer and practice history for this question will also be deleted.",
    }
    success_message = "Question deleted."


# --------------------------------------------------------------------------- Quick actions (POST only)
@login_required
@require_POST
def question_status(request, pk):
    question = get_object_or_404(InterviewQuestion, pk=pk, owner=request.user)
    status = request.POST.get("status")
    if status not in Status.values:
        return HttpResponseBadRequest("Invalid status.")
    question.status = status
    question.save(update_fields=["status", "updated_at"])  # practice record nahi banta (sirf practice mode banata hai)
    messages.success(request, f"Marked as {question.get_status_display().lower()}.")
    return redirect_back(request, "interview:question_detail", question.pk)


@login_required
@require_POST
def question_save_toggle(request, pk):
    question = get_object_or_404(InterviewQuestion, pk=pk, owner=request.user)
    question.is_saved = not question.is_saved
    question.save(update_fields=["is_saved"])
    return redirect_back(request, "interview:question_detail", question.pk)


@login_required
@require_POST
def question_answer(request, pk):
    question = get_object_or_404(InterviewQuestion, pk=pk, owner=request.user)
    form = AnswerForm(request.POST)
    if form.is_valid():
        text = form.cleaned_data["my_answer"]
        set_answer(question, text)
        messages.success(request, "Your answer was saved." if text else "Your answer was removed.")
    else:
        messages.error(request, " ".join(form.errors["my_answer"]))
    return redirect_back(request, "interview:question_detail", question.pk)


@login_required
@require_POST
def import_starter(request):
    created, skipped = import_starter_questions(request.user)
    if created:
        note = f" {skipped} were already in your bank." if skipped else ""
        messages.success(request, f"Added {created} starter question{'s' if created != 1 else ''}.{note}")
    else:
        messages.info(request, "All starter questions are already in your bank.")
    return redirect("interview:question_list")