from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView

from resources.views import redirect_back

from .models import GuidanceRun, MLRecommendation, ModelVersion
from .services.config import DEFAULT_CONFIG
from .services.ml_config import DEFAULT_ML
from .services.model_registry import build_points, predict_areas, train_and_register
from .services.next_steps import area_steps, next_topics
from .services.patterns import study_patterns
from .services.performance_features import FEATURE_LABELS, build_training_rows
from .services.recommendations import refresh_recommendations
from .services.study_plan import apply_plan, build_plan

Status = MLRecommendation.Status


class GuidanceHomeView(LoginRequiredMixin, TemplateView):
    template_name = "guidance/home.html"

    def get(self, request, *args, **kwargs):
        # Sabse pehli baar page khulne par ek baar insights bana do (halka hisaab hai).
        if not GuidanceRun.objects.filter(owner=request.user).exists():
            refresh_recommendations(request.user)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        active = MLRecommendation.objects.filter(owner=user, status=Status.ACTIVE).select_related("topic", "subject")
        weak = list(active.filter(kind=MLRecommendation.Kind.WEAK_TOPIC))
        revise = list(active.filter(kind=MLRecommendation.Kind.REVISE))
        config = DEFAULT_CONFIG
        context.update(
            weak=weak,
            revise=revise,
            next_topics=next_topics(user),
            area_steps=area_steps(user, weak + revise),
            patterns=study_patterns(user),
            last_run=GuidanceRun.objects.filter(owner=user).first(),
            rules={
                "weak_threshold": int(config.weak_threshold),
                "revise_threshold": int(config.revise_threshold),
                "min_evidence_points": config.min_evidence_points,
                "window": config.review_window_days,
                "stale_days": config.stale_days,
                "cooldown": config.dismiss_cooldown_days,
                "version": config.algorithm_version,
            },
        )
        return context


@login_required
@require_POST
def refresh(request):
    result = refresh_recommendations(request.user)
    messages.success(
        request, f"Insights updated: {result.weak} weak area(s) and {result.revise} area(s) to revise."
    )
    return redirect_back(request, "guidance:home")


@login_required
@require_POST
def dismiss(request, pk):
    recommendation = get_object_or_404(MLRecommendation, pk=pk, owner=request.user)
    recommendation.status = Status.DISMISSED
    recommendation.status_changed_at = timezone.now()
    recommendation.save(update_fields=["status", "status_changed_at", "updated_at"])
    messages.info(
        request,
        f"Dismissed. It can come back after {DEFAULT_CONFIG.dismiss_cooldown_days} days if it still applies.",
    )
    return redirect_back(request, "guidance:home")


# --------------------------------------------------------------------------- Predictions
class PredictionsView(LoginRequiredMixin, TemplateView):
    template_name = "guidance/predictions.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        points = build_points(user, DEFAULT_CONFIG.max_quiz_rows)
        result = predict_areas(user, points=points)
        versions = list(ModelVersion.objects.filter(owner=user, name=DEFAULT_ML.model_name)[:6])
        active = result.version
        influences = []
        if active is not None:
            raw = active.metrics.get("coefficients", {})
            influences = sorted(
                ((FEATURE_LABELS.get(name, name), value) for name, value in raw.items()), key=lambda pair: -abs(pair[1])
            )
        rows_available = len(build_training_rows(points, DEFAULT_ML))
        context.update(
            predictions=result.predictions,
            skipped=result.skipped_areas,
            active=active,
            problem=result.problem,
            versions=versions,
            influences=influences,
            last_rejected=next((v for v in versions[:1] if v.status == ModelVersion.Status.REJECTED), None),
            rows_available=rows_available,
            min_rows=DEFAULT_ML.min_rows,
            readiness_percent=min(100, round(rows_available * 100 / DEFAULT_ML.min_rows)),
        )
        return context


@login_required
@require_POST
def train(request):
    report = train_and_register(request.user)
    if report.status == "insufficient_data":
        messages.info(request, report.reasons[0])
    elif report.status == "activated":
        messages.success(request, f"Model v{report.version.version} was trained and is now active.")
    else:
        messages.warning(
            request,
            "A model was trained but it is not reliable enough to use, so predictions keep using the simple trend "
            "estimate. " + " ".join(report.reasons),
        )
    return redirect("guidance:predictions")


# --------------------------------------------------------------------------- Study plan
class PlanView(LoginRequiredMixin, TemplateView):
    template_name = "guidance/plan.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["plan"] = build_plan(self.request.user)
        return context


@login_required
@require_POST
def plan_apply(request):
    plan = build_plan(request.user)  # server par dobara banta hai: browser par bharosa nahi
    created = apply_plan(request.user, plan)
    if created:
        messages.success(request, f"Added {created} task{'s' if created != 1 else ''} to your planner.")
    else:
        messages.info(request, "Nothing new to add. Your planner already has these tasks.")
    return redirect("guidance:plan")