from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView

from analytics.services.sessions import running_session
from core.services.dashboard import (
    get_current_goals,
    get_dashboard_stats,
    get_guidance_widget,
    get_plan_widget,
    get_recent_notes,
    get_recent_subjects,
    get_revision_widget,
)
from planner.services.tasks import active_reminders


class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = "core/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context["stats"] = get_dashboard_stats(user)
        context["recent_subjects"] = get_recent_subjects(user)
        context["recent_notes"] = get_recent_notes(user)
        context["plan"] = get_plan_widget(user)
        context["reminders"] = list(active_reminders(user)[:5])
        context["current_goals"] = get_current_goals(user)
        context["revision"] = get_revision_widget(user)
        context["running_timer"] = running_session(user)
        context["guidance"] = get_guidance_widget(user)
        return context