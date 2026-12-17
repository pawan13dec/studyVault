from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe
from django.views.generic import ListView, TemplateView
from django.contrib.auth.mixins import LoginRequiredMixin

from learning.mixins import ListFilterContextMixin, OwnerQuerysetMixin
from learning.models import Subject

from .models import Quiz, QuizAttempt
from .services import analytics
from .services.attempts import (
    QuizNotReady,
    finalize_if_expired,
    save_progress,
    start_attempt,
    submit_attempt,
)

Status = QuizAttempt.Status
TIME_UP_MESSAGE = "Time is up, so your quiz was submitted automatically."


@login_required
@require_POST
def quiz_start(request, pk):
    quiz = get_object_or_404(Quiz, pk=pk, owner=request.user)
    if quiz.is_archived:
        messages.error(request, "Restore this quiz from the archive before starting it.")
        return redirect("assessments:quiz_detail", pk=quiz.pk)
    try:
        attempt = start_attempt(quiz, request.user)
    except QuizNotReady as error:
        messages.error(request, str(error))
        return redirect("assessments:quiz_detail", pk=quiz.pk)
    return redirect("assessments:attempt_take", pk=attempt.pk)


@login_required
@require_safe
def attempt_take(request, pk):
    attempt = get_object_or_404(QuizAttempt, pk=pk, owner=request.user)
    if attempt.status == Status.SUBMITTED:
        return redirect("assessments:attempt_result", pk=attempt.pk)
    if finalize_if_expired(attempt):
        messages.warning(request, TIME_UP_MESSAGE)
        return redirect("assessments:attempt_result", pk=attempt.pk)

    # Template ko sirf dicts dete hain: poora snapshot (is_correct ke saath) kabhi nahi.
    items = [
        {
            "id": answer.pk,
            "type": answer.question_type,
            "text": answer.question_text,
            "points": answer.points,
            "hint": answer.type_hint,
            "options": answer.public_options(),
            "selected": answer.selected_option_ids,
            "text_answer": answer.text_answer,
            "marked": answer.marked_for_review,
        }
        for answer in attempt.answers.all()
    ]
    return redirect_or_render(request, attempt, items)


def redirect_or_render(request, attempt, items):
    from django.shortcuts import render

    return render(
        request,
        "assessments/attempt_take.html",
        {
            "attempt": attempt,
            "items": items,
            "total": len(items),
            "remaining_seconds": attempt.seconds_remaining(),
        },
    )


@login_required
@require_POST
def attempt_save(request, pk):
    """Browser yahan answers auto-save karta hai (JSON response)."""
    attempt = get_object_or_404(QuizAttempt, pk=pk, owner=request.user)
    if save_progress(attempt, request.POST):
        return JsonResponse({"saved": True})
    return JsonResponse(
        {"finished": True, "redirect": reverse("assessments:attempt_result", args=[attempt.pk])},
        status=409,
    )


@login_required
@require_POST
def attempt_submit(request, pk):
    attempt = get_object_or_404(QuizAttempt, pk=pk, owner=request.user)
    already_done = attempt.status == Status.SUBMITTED
    attempt = submit_attempt(attempt, request.POST)
    if attempt.auto_submitted and not already_done:
        messages.warning(request, TIME_UP_MESSAGE)
    return redirect("assessments:attempt_result", pk=attempt.pk)


@login_required
@require_safe
def attempt_result(request, pk):
    from django.shortcuts import render

    attempt = get_object_or_404(
        QuizAttempt.objects.select_related("quiz", "subject", "topic"), pk=pk, owner=request.user
    )
    if attempt.status != Status.SUBMITTED:
        return redirect("assessments:attempt_take", pk=attempt.pk)  # submit se pehle answers nahi dikhte
    review = [
        {"answer": answer, "options": answer.option_rows(), "accepted": answer.accepted_answers()}
        for answer in attempt.answers.all()
    ]
    return render(request, "assessments/attempt_result.html", {"attempt": attempt, "review": review})


class AttemptHistoryView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = QuizAttempt
    template_name = "assessments/attempt_history.html"
    context_object_name = "attempts"
    paginate_by = 15

    def get_queryset(self):
        queryset = super().get_queryset().filter(status=Status.SUBMITTED).select_related("subject", "topic")
        params = self.request.GET
        q = params.get("q", "").strip()
        if q:
            queryset = queryset.filter(quiz_title__icontains=q)
        subject = params.get("subject", "")
        if subject.isdigit():
            queryset = queryset.filter(subject_id=int(subject))
        result = params.get("result", "")
        if result == "passed":
            queryset = queryset.filter(passed=True)
        elif result == "failed":
            queryset = queryset.filter(passed=False)
        return queryset.order_by("-submitted_at", "-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filter_subjects"] = Subject.objects.filter(owner=self.request.user)
        context["selected_subject"] = self.request.GET.get("subject", "")
        context["selected_result"] = self.request.GET.get("result", "")
        return context


class QuizAnalyticsView(LoginRequiredMixin, TemplateView):
    template_name = "assessments/quiz_analytics.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context.update(
            {
                "overall": analytics.overall_stats(user),
                "subjects": analytics.subject_breakdown(user),
                "topics": analytics.topic_breakdown(user),
                "weak_topics": analytics.weak_topics(user),
                "trend": analytics.recent_trend(user),
                "improvement": analytics.improvement(user),
                "weak_threshold": analytics.WEAK_TOPIC_THRESHOLD,
                "weak_min_attempts": analytics.WEAK_TOPIC_MIN_ATTEMPTS,
            }
        )
        return context