from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView

from core.services.dashboard import get_dashboard_stats, get_recent_notes, get_recent_subjects


class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = "core/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["stats"] = get_dashboard_stats(self.request.user)
        context["recent_subjects"] = get_recent_subjects(self.request.user)
        context["recent_notes"] = get_recent_notes(self.request.user)
        return context