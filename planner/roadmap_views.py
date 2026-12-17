from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from learning.mixins import ListFilterContextMixin, OwnerFormKwargsMixin, OwnerQuerysetMixin

from .forms import RoadmapForm, RoadmapStepForm, StepLinesForm
from .models import Roadmap, RoadmapStep
from .services.roadmaps import (
    add_steps,
    annotate_roadmap_progress,
    attach_step_percent,
    create_task_from_step,
    move_step,
    toggle_step,
)


# --------------------------------------------------------------------------- Roadmaps
class RoadmapListView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = Roadmap
    template_name = "planner/roadmap_list.html"
    paginate_by = 12

    def get_queryset(self):
        queryset = annotate_roadmap_progress(super().get_queryset().select_related("subject"))
        q = self.request.GET.get("q", "").strip()
        if q:
            queryset = queryset.filter(Q(title__icontains=q) | Q(description__icontains=q))
        return queryset.order_by("-created_at", "-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["roadmaps"] = attach_step_percent(context["page_obj"].object_list)
        return context


class RoadmapDetailView(OwnerQuerysetMixin, DetailView):
    model = Roadmap
    template_name = "planner/roadmap_detail.html"
    context_object_name = "roadmap"

    def get_queryset(self):
        return annotate_roadmap_progress(super().get_queryset().select_related("subject"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        roadmap = attach_step_percent([self.object])[0]
        context.update(
            roadmap=roadmap,
            steps=RoadmapStep.objects.filter(owner=self.request.user, roadmap=roadmap)
            .select_related("task")
            .order_by("order", "id"),
            steps_form=StepLinesForm(),
        )
        return context


class RoadmapCreateView(LoginRequiredMixin, OwnerFormKwargsMixin, CreateView):
    model = Roadmap
    form_class = RoadmapForm
    template_name = "planner/form.html"
    extra_context = {"heading": "New roadmap", "submit_label": "Create roadmap"}

    def form_valid(self, form):
        with transaction.atomic():
            self.object = form.save()
            add_steps(self.object, form.cleaned_data["steps_text"])
        messages.success(self.request, "Roadmap created.")
        return redirect("planner:roadmap_detail", pk=self.object.pk)


class RoadmapUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, SuccessMessageMixin, UpdateView):
    model = Roadmap
    form_class = RoadmapForm
    template_name = "planner/form.html"
    extra_context = {"heading": "Edit roadmap", "submit_label": "Save changes"}
    success_message = "Roadmap updated."

    def get_success_url(self):
        return reverse("planner:roadmap_detail", args=[self.object.pk])


class RoadmapDeleteView(OwnerQuerysetMixin, SuccessMessageMixin, DeleteView):
    model = Roadmap
    template_name = "learning/confirm_delete.html"
    success_url = reverse_lazy("planner:roadmap_list")
    extra_context = {
        "heading": "Delete roadmap",
        "warning": "All steps will be deleted. Tasks you created from steps stay in your planner.",
    }
    success_message = "Roadmap deleted."


# --------------------------------------------------------------------------- Steps
@login_required
@require_POST
def step_add(request, pk):
    roadmap = get_object_or_404(Roadmap, pk=pk, owner=request.user)
    form = StepLinesForm(request.POST, roadmap=roadmap)
    if form.is_valid():
        count = add_steps(roadmap, form.cleaned_data["steps_text"])
        messages.success(request, f"Added {count} step{'s' if count != 1 else ''}.")
    else:
        messages.error(request, " ".join(error for errors in form.errors.values() for error in errors))
    return redirect("planner:roadmap_detail", pk=roadmap.pk)


def _get_step(request, pk):
    return get_object_or_404(RoadmapStep.objects.select_related("roadmap"), pk=pk, owner=request.user)


@login_required
@require_POST
def step_toggle(request, pk):
    step = _get_step(request, pk)
    toggle_step(step)
    return redirect("planner:roadmap_detail", pk=step.roadmap_id)


@login_required
@require_POST
def step_move(request, pk):
    step = _get_step(request, pk)
    direction = request.POST.get("direction")
    if direction not in {"up", "down"}:
        return HttpResponseBadRequest("Invalid direction.")
    move_step(step, direction)
    return redirect("planner:roadmap_detail", pk=step.roadmap_id)


@login_required
@require_POST
def step_to_task(request, pk):
    step = _get_step(request, pk)
    _, created = create_task_from_step(step)
    if created:
        messages.success(request, "Added to your planner as a task.")
    else:
        messages.info(request, "This step is already in your planner.")
    return redirect("planner:roadmap_detail", pk=step.roadmap_id)


class StepUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, SuccessMessageMixin, UpdateView):
    model = RoadmapStep
    form_class = RoadmapStepForm
    template_name = "planner/form.html"
    extra_context = {"heading": "Edit step", "submit_label": "Save changes"}
    success_message = "Step updated."

    def get_success_url(self):
        return reverse("planner:roadmap_detail", args=[self.object.roadmap_id])


class StepDeleteView(OwnerQuerysetMixin, SuccessMessageMixin, DeleteView):
    model = RoadmapStep
    template_name = "learning/confirm_delete.html"
    extra_context = {
        "heading": "Delete step",
        "warning": "If you created a task from this step, the task stays in your planner.",
    }
    success_message = "Step deleted."

    def get_success_url(self):
        return reverse("planner:roadmap_detail", args=[self.object.roadmap_id])