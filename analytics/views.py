from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView

from .services.exports import REPORTS
from .services.overview import build_overview


class OverviewView(LoginRequiredMixin, TemplateView):
    template_name = "analytics/overview.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["data"] = build_overview(self.request.user)
        context["reports"] = [(slug, report.title) for slug, report in REPORTS.items()]
        return context