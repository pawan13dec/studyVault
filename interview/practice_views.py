from urllib.parse import parse_qsl, urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe
from django.views.generic import ListView, TemplateView

from learning.mixins import ListFilterContextMixin, OwnerQuerysetMixin

from .forms import AnswerForm
from .models import InterviewQuestion, PracticeRecord
from .services import readiness
from .services.practice import (
    PRACTICE_RESULTS,
    candidates,
    pick_next_question,
    practiced_today_count,
    record_practice,
)

RESULT_LABELS = {"mastered": "mastered", "learning": "still learning", "needs_revision": "needs revision"}


def practice_filters(params) -> dict:
    """GET ya POST se sirf valid filters nikalo (baaki sab ignore)."""
    category = params.get("category", "")
    difficulty = params.get("difficulty", "")
    return {
        "category": category if category in InterviewQuestion.Category.values else "",
        "difficulty": difficulty if difficulty in InterviewQuestion.Difficulty.values else "",
        "include_mastered": params.get("include_mastered", "") in {"1", "on", "true"},
    }


def filter_params(filters: dict) -> dict:
    params = {}
    if filters["category"]:
        params["category"] = filters["category"]
    if filters["difficulty"]:
        params["difficulty"] = filters["difficulty"]
    if filters["include_mastered"]:
        params["include_mastered"] = "1"
    return params


def practice_url(filters: dict, **extra) -> str:
    """Hamesha apni hi practice page ka URL (user ka diya hua URL kabhi nahi: open redirect nahi)."""
    params = filter_params(filters)
    params.update({key: value for key, value in extra.items() if value is not None})
    query = urlencode(params)
    base = reverse("interview:practice")
    return f"{base}?{query}" if query else base


def _int_param(params, key):
    value = params.get(key, "")
    return int(value) if value.isdigit() else None


@login_required
@require_safe
def practice(request):
    user = request.user
    filters = practice_filters(request.GET)
    question = pick_next_question(
        user,
        **filters,
        question_pk=_int_param(request.GET, "question"),
        exclude_pk=_int_param(request.GET, "exclude"),
    )
    context = {
        "question": question,
        "filters": filters,
        "filter_query": urlencode(filter_params(filters)),
        "category_choices": InterviewQuestion.Category.choices,
        "difficulty_choices": InterviewQuestion.Difficulty.choices,
        "practiced_today": practiced_today_count(user),
        "queue_size": candidates(user, **filters).count(),
        "has_any_questions": InterviewQuestion.objects.filter(owner=user).exists(),
    }
    if question is not None:
        answer = getattr(question, "answer", None)
        context["answer_form"] = AnswerForm(initial={"my_answer": answer.text if answer else ""})
    return render(request, "interview/practice.html", context)


@login_required
@require_POST
def practice_rate(request, pk):
    question = get_object_or_404(InterviewQuestion, pk=pk, owner=request.user)
    result = request.POST.get("result")
    if result not in PRACTICE_RESULTS:
        return HttpResponseBadRequest("Invalid result.")
    filters = practice_filters(request.POST)

    form = AnswerForm(request.POST)
    if not form.is_valid():
        messages.error(request, " ".join(form.errors["my_answer"]))
        return redirect(practice_url(filters, question=question.pk))

    record_practice(question, result, form.cleaned_data["my_answer"])
    messages.success(request, f"Recorded: {RESULT_LABELS[result]}.")
    return redirect(practice_url(filters, exclude=question.pk))


class PracticeHistoryView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = PracticeRecord
    template_name = "interview/history.html"
    context_object_name = "records"
    paginate_by = 20

    def get_queryset(self):
        queryset = super().get_queryset().select_related("question")
        params = self.request.GET
        q = params.get("q", "").strip()
        if q:
            queryset = queryset.filter(question__text__icontains=q)
        result = params.get("result", "")
        if result in PRACTICE_RESULTS:
            queryset = queryset.filter(result=result)
        category = params.get("category", "")
        if category in InterviewQuestion.Category.values:
            queryset = queryset.filter(question__category=category)
        return queryset.order_by("-practiced_at", "-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET
        context.update(
            {
                "category_choices": InterviewQuestion.Category.choices,
                "selected_category": params.get("category", ""),
                "selected_result": params.get("result", ""),
            }
        )
        return context


class ReadinessView(LoginRequiredMixin, TemplateView):
    template_name = "interview/readiness.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        categories = readiness.by_category(user)
        context.update(
            {
                "overall": readiness.overall(user),
                "categories": categories,
                "focus": readiness.focus_categories(categories),
                "activity": readiness.recent_activity(user),
            }
        )
        return context