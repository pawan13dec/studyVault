from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Count, F, Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, ListView, TemplateView, UpdateView

from learning.mixins import ListFilterContextMixin, OwnerFormKwargsMixin, OwnerQuerysetMixin
from learning.models import Subject
from resources.material_views import LearningPrefillMixin
from resources.views import redirect_back

from .forms import QuickTaskForm, TaskForm
from .models import StudyGoal, StudyTask
from .services.goals import annotate_goal_progress, attach_progress, current_goal_q
from .services.month_view import build_month, parse_month
from .services.overview import get_plan
from .services.periods import parse_iso_date
from .services.tasks import active_reminders, dismiss_reminder, set_task_status

Status = StudyTask.Status


def safe_next(request, default_url):
    """?next= ya POST next sirf apni site ke URL par (open redirect se bachav)."""
    candidate = request.POST.get("next") or request.GET.get("next") or ""
    if candidate and url_has_allowed_host_and_scheme(
        candidate, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return candidate
    return default_url


class NextUrlMixin:
    def get_success_url(self):
        return safe_next(self.request, reverse("planner:task_list"))


# --------------------------------------------------------------------------- Planner home
class PlannerHomeView(LoginRequiredMixin, TemplateView):
    template_name = "planner/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        goals = annotate_goal_progress(
            StudyGoal.objects.filter(owner=user).filter(current_goal_q(timezone.localdate()))
        ).order_by("title")
        context.update(
            plan=get_plan(user, overdue_limit=10, today_limit=20, upcoming_limit=20),
            reminders=list(active_reminders(user)[:10]),
            current_goals=attach_progress(goals[:6]),
            quick_form=QuickTaskForm(owner=user),
        )
        return context


# --------------------------------------------------------------------------- Tasks
class TaskListView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = StudyTask
    template_name = "planner/task_list.html"
    context_object_name = "tasks"
    paginate_by = 20
    MODES = {"open", "overdue", "today", "done", "all"}

    def get_mode(self) -> str:
        mode = self.request.GET.get("view", "open")
        return mode if mode in self.MODES else "open"

    def get_queryset(self):
        today = timezone.localdate()
        queryset = super().get_queryset().select_related("goal", "subject")
        mode = self.get_mode()
        if mode == "done":
            queryset = queryset.filter(status=Status.DONE)
        elif mode == "overdue":
            queryset = queryset.exclude(status=Status.DONE).filter(due_date__lt=today)
        elif mode == "today":
            queryset = queryset.exclude(status=Status.DONE).filter(due_date=today)
        elif mode == "open":
            queryset = queryset.exclude(status=Status.DONE)

        params = self.request.GET
        q = params.get("q", "").strip()
        if q:
            queryset = queryset.filter(Q(title__icontains=q) | Q(notes__icontains=q))
        priority = params.get("priority", "")
        if priority.isdigit() and int(priority) in StudyTask.Priority.values:
            queryset = queryset.filter(priority=int(priority))
        subject = params.get("subject", "")
        if subject.isdigit():
            queryset = queryset.filter(subject_id=int(subject))
        goal = params.get("goal", "")
        if goal.isdigit():
            queryset = queryset.filter(goal_id=int(goal))
        due = parse_iso_date(params.get("due", ""))
        if due:
            queryset = queryset.filter(due_date=due)

        if mode == "done":
            return queryset.order_by("-completed_at", "-pk")
        return queryset.order_by(F("due_date").asc(nulls_last=True), "-priority", "pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        params = self.request.GET
        today = timezone.localdate()
        not_done = ~Q(status=Status.DONE)
        context.update(
            {
                "mode": self.get_mode(),
                "today": today,
                "counts": StudyTask.objects.filter(owner=user).aggregate(
                    open=Count("pk", filter=not_done),
                    overdue=Count("pk", filter=not_done & Q(due_date__lt=today)),
                    today=Count("pk", filter=not_done & Q(due_date=today)),
                    done=Count("pk", filter=Q(status=Status.DONE)),
                    total=Count("pk"),
                ),
                "filter_subjects": Subject.objects.filter(owner=user),
                "filter_goals": StudyGoal.objects.filter(owner=user),
                "priority_choices": StudyTask.Priority.choices,
                "selected_priority": params.get("priority", ""),
                "selected_subject": params.get("subject", ""),
                "selected_goal": params.get("goal", ""),
                "selected_due": params.get("due", ""),
            }
        )
        return context


class TaskCreateView(
    LoginRequiredMixin, LearningPrefillMixin, OwnerFormKwargsMixin, NextUrlMixin, SuccessMessageMixin, CreateView
):
    model = StudyTask
    form_class = TaskForm
    template_name = "planner/form.html"
    extra_context = {"heading": "New task", "submit_label": "Create task"}
    success_message = "Task created."

    def get_initial(self):
        initial = super().get_initial()
        goal = self.request.GET.get("goal", "")
        if goal.isdigit() and StudyGoal.objects.filter(owner=self.request.user, pk=int(goal)).exists():
            initial["goal"] = int(goal)
        due = parse_iso_date(self.request.GET.get("due", ""))
        if due:
            initial["due_date"] = due
        return initial


class TaskUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, NextUrlMixin, SuccessMessageMixin, UpdateView):
    model = StudyTask
    form_class = TaskForm
    template_name = "planner/form.html"
    extra_context = {"heading": "Edit task", "submit_label": "Save changes"}
    success_message = "Task updated."


class TaskDeleteView(OwnerQuerysetMixin, NextUrlMixin, SuccessMessageMixin, DeleteView):
    model = StudyTask
    template_name = "learning/confirm_delete.html"  # Phase 2 ka generic template
    extra_context = {"heading": "Delete task", "warning": "This cannot be undone."}
    success_message = "Task deleted."


@login_required
@require_POST
def task_quick_add(request):
    form = QuickTaskForm(request.POST, owner=request.user)
    if form.is_valid():
        form.save()
        messages.success(request, "Task added.")
    else:
        messages.error(request, " ".join(error for errors in form.errors.values() for error in errors))
    return redirect_back(request, "planner:home")


@login_required
@require_POST
def task_complete(request, pk):
    task = get_object_or_404(StudyTask.objects.select_related("roadmap_step"), pk=pk, owner=request.user)
    set_task_status(task, Status.TODO if task.status == Status.DONE else Status.DONE)
    return redirect_back(request, "planner:task_list")


@login_required
@require_POST
def task_status(request, pk):
    task = get_object_or_404(StudyTask.objects.select_related("roadmap_step"), pk=pk, owner=request.user)
    status = request.POST.get("status")
    if status not in Status.values:
        return HttpResponseBadRequest("Invalid status.")
    set_task_status(task, status)
    return redirect_back(request, "planner:task_list")


@login_required
@require_POST
def task_dismiss_reminder(request, pk):
    task = get_object_or_404(StudyTask, pk=pk, owner=request.user)
    dismiss_reminder(task)
    return redirect_back(request, "planner:home")


# --------------------------------------------------------------------------- Calendar
class CalendarView(LoginRequiredMixin, TemplateView):
    template_name = "planner/calendar.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        year, month = parse_month(self.request.GET.get("month"), today)
        context["calendar"] = build_month(self.request.user, year, month, today)
        return context