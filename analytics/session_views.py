from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.messages.views import SuccessMessageMixin
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from learning.mixins import ListFilterContextMixin, OwnerFormKwargsMixin, OwnerQuerysetMixin
from learning.models import Subject
from resources.material_views import LearningPrefillMixin
from resources.views import redirect_back

from .forms import SessionForm, TimerStartForm
from .formatting import format_minutes
from .models import StudySession
from .services.sessions import running_session, start_timer, stop_timer
from .services.study_time import study_totals


class SessionListView(OwnerQuerysetMixin, ListFilterContextMixin, ListView):
    model = StudySession
    template_name = "analytics/session_list.html"
    context_object_name = "sessions"
    paginate_by = 20

    def get_queryset(self):
        queryset = super().get_queryset().filter(minutes__isnull=False).select_related("subject", "topic")
        q = self.request.GET.get("q", "").strip()
        if q:
            queryset = queryset.filter(note__icontains=q)
        subject = self.request.GET.get("subject", "")
        if subject.isdigit():
            queryset = queryset.filter(subject_id=int(subject))
        return queryset.order_by("-studied_on", "-pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context.update(
            running=running_session(user),
            timer_form=TimerStartForm(owner=user),
            totals=study_totals(user, timezone.localdate()),
            filter_subjects=Subject.objects.filter(owner=user),
            selected_subject=self.request.GET.get("subject", ""),
        )
        return context


class SessionCreateView(LoginRequiredMixin, LearningPrefillMixin, OwnerFormKwargsMixin, SuccessMessageMixin, CreateView):
    model = StudySession
    form_class = SessionForm
    template_name = "analytics/form.html"
    success_url = reverse_lazy("analytics:session_list")
    extra_context = {"heading": "Log study time", "submit_label": "Save"}
    success_message = "Study time logged."


class SessionUpdateView(OwnerQuerysetMixin, OwnerFormKwargsMixin, SuccessMessageMixin, UpdateView):
    model = StudySession
    form_class = SessionForm
    template_name = "analytics/form.html"
    success_url = reverse_lazy("analytics:session_list")
    extra_context = {"heading": "Edit study session", "submit_label": "Save changes"}
    success_message = "Session updated."

    def get_queryset(self):
        return super().get_queryset().filter(minutes__isnull=False)  # chalta hua timer pehle roko


class SessionDeleteView(OwnerQuerysetMixin, SuccessMessageMixin, DeleteView):
    model = StudySession
    template_name = "learning/confirm_delete.html"  # Phase 2 ka generic template
    success_url = reverse_lazy("analytics:session_list")
    extra_context = {"heading": "Delete study session", "warning": "This removes the time from your totals. It cannot be undone."}
    success_message = "Session deleted."


@login_required
@require_POST
def timer_start(request):
    form = TimerStartForm(request.POST, owner=request.user)
    if form.is_valid():
        _, created = start_timer(request.user, subject=form.cleaned_data["subject"], note=form.cleaned_data["note"])
        if created:
            messages.success(request, "Timer started. Happy studying!")
        else:
            messages.info(request, "A timer is already running.")
    else:
        messages.error(request, "Could not start the timer. Please check the subject and note.")
    return redirect_back(request, "analytics:session_list")


@login_required
@require_POST
def timer_stop(request):
    session = running_session(request.user)
    if session is None:
        messages.info(request, "No timer is running.")
    else:
        stopped, capped = stop_timer(session)
        text = f"Logged {format_minutes(stopped.minutes)} of study time."
        if capped:
            messages.warning(
                request, text + " The timer ran for more than 12 hours, so only 12 hours were recorded. You can edit the entry."
            )
        else:
            messages.success(request, text)
    return redirect_back(request, "analytics:session_list")