from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Count, Q
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from learning.mixins import ListFilterContextMixin, OwnerFormKwargsMixin, OwnerQuerysetMixin

from .forms import GoalForm
from .models import StudyGoal, StudyTask
from .services.goals import annotate_goal_progress, attach_progress, current_goal_q, scope_filter
from .services.tasks import ordered


class GoalListView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = StudyGoal
    template_name = "planner/goal_list.html"
    paginate_by = 12
    SCOPES = {"current", "upcoming", "past", "all"}

    def get_scope(self) -> str:
        scope = self.request.GET.get("view", "current")
        return scope if scope in self.SCOPES else "current"

    def get_queryset(self):
        today = timezone.localdate()
        queryset = annotate_goal_progress(
            super().get_queryset().select_related("subject").filter(scope_filter(self.get_scope(), today))
        )
        q = self.request.GET.get("q", "").strip()
        if q:
            queryset = queryset.filter(Q(title__icontains=q) | Q(description__icontains=q))
        return queryset.order_by("-period_start", "title")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        current = current_goal_q(today)
        context["goals"] = attach_progress(context["page_obj"].object_list)
        context["scope"] = self.get_scope()
        context["counts"] = StudyGoal.objects.filter(owner=self.request.user).aggregate(
            current=Count("pk", filter=current),
            upcoming=Count("pk", filter=Q(period_start__gt=today)),
            past=Count("pk", filter=Q(period_start__lte=today) & ~current),
            all=Count("pk"),
        )
        return context


class GoalDetailView(OwnerQuerysetMixin, DetailView):
    model = StudyGoal
    template_name = "planner/goal_detail.html"
    context_object_name = "goal"

    def get_queryset(self):
        return annotate_goal_progress(super().get_queryset().select_related("subject"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        goal = attach_progress([self.object])[0]
        tasks = StudyTask.objects.filter(owner=self.request.user, goal=goal).select_related("subject")
        context.update(
            goal=goal,
            open_tasks=ordered(tasks.exclude(status=StudyTask.Status.DONE)),
            done_tasks=tasks.filter(status=StudyTask.Status.DONE).order_by("-completed_at"),
        )
        return context


class GoalCreateView(LoginRequiredMixin, OwnerFormKwargsMixin, SuccessMessageMixin, CreateView):
    model = StudyGoal
    form_class = GoalForm
    template_name = "planner/form.html"
    extra_context = {"heading": "New goal", "submit_label": "Create goal"}
    success_message = "Goal created."

    def get_success_url(self):
        return reverse("planner:goal_detail", args=[self.object.pk])


class GoalUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, SuccessMessageMixin, UpdateView):
    model = StudyGoal
    form_class = GoalForm
    template_name = "planner/form.html"
    extra_context = {"heading": "Edit goal", "submit_label": "Save changes"}
    success_message = "Goal updated."

    def get_success_url(self):
        return reverse("planner:goal_detail", args=[self.object.pk])


class GoalDeleteView(OwnerQuerysetMixin, SuccessMessageMixin, DeleteView):
    model = StudyGoal
    template_name = "learning/confirm_delete.html"
    success_url = reverse_lazy("planner:goal_list")
    extra_context = {
        "heading": "Delete goal",
        "warning": "Tasks linked to this goal stay in your planner; only the link is removed.",
    }
    success_message = "Goal deleted."