from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from ..models import GuidanceRun, MLRecommendation
from .config import DEFAULT_CONFIG, GuidanceConfig
from .pipeline import build_insights

Kind = MLRecommendation.Kind
Status = MLRecommendation.Status


@dataclass(frozen=True)
class RefreshResult:
    weak: int
    revise: int
    created: int
    updated: int
    expired: int


def _values(features, score, confidence, reasons) -> dict:
    return {
        "area_kind": features.kind,
        "area_name": features.name[:200],
        "subject_name": (features.subject_name or "")[:200],
        "topic_id": features.id if features.kind == "topic" else None,
        "subject_id": features.subject_id,
        "score": float(score),
        "confidence": confidence,
        "reasons": list(reasons),
    }


def _wanted(insights) -> dict:
    wanted = {}
    for item in insights.weak:
        f = item.features
        wanted[(Kind.WEAK_TOPIC, f"{f.kind}:{f.id}")] = _values(f, item.score, item.confidence, item.reasons)
    for item in insights.revise:
        f = item.features
        wanted[(Kind.REVISE, f"{f.kind}:{f.id}")] = _values(f, item.priority, item.confidence, item.reasons)
    return wanted


@transaction.atomic
def refresh_recommendations(user, now=None, config: GuidanceConfig = DEFAULT_CONFIG) -> RefreshResult:
    """Insights dobara banao aur recommendations sync karo.

    - nayi wajah: nayi row; purani row: update
    - expired wali agar wajah wapas aa gayi: dobara active
    - dismissed wali: cooldown (14 din) ke baad hi dobara active (agar wajah ab bhi ho)
    - wajah khatam: active wali "expired"
    """
    now = now or timezone.now()
    insights = build_insights(user, now, config)
    wanted = _wanted(insights)
    existing = {
        (rec.kind, rec.area_key): rec
        for rec in MLRecommendation.objects.select_for_update().filter(owner=user)
    }
    cooldown = timedelta(days=config.dismiss_cooldown_days)
    created = updated = expired = 0

    for (kind, area_key), values in wanted.items():
        rec = existing.get((kind, area_key))
        if rec is None:
            MLRecommendation.objects.create(
                owner=user, kind=kind, area_key=area_key, algorithm_version=config.algorithm_version,
                status=Status.ACTIVE, status_changed_at=now, **values,
            )
            created += 1
            continue
        for name, value in values.items():
            setattr(rec, name, value)
        rec.algorithm_version = config.algorithm_version
        if rec.status == Status.EXPIRED or (rec.status == Status.DISMISSED and now - rec.status_changed_at >= cooldown):
            rec.status = Status.ACTIVE
            rec.status_changed_at = now
        rec.save()
        updated += 1

    for key, rec in existing.items():
        if key not in wanted and rec.status == Status.ACTIVE:
            rec.status = Status.EXPIRED
            rec.status_changed_at = now
            rec.save(update_fields=["status", "status_changed_at", "updated_at"])
            expired += 1

    GuidanceRun.objects.create(
        owner=user,
        algorithm_version=config.algorithm_version,
        areas_evaluated=insights.areas_evaluated,
        weak_count=len(insights.weak),
        revise_count=len(insights.revise),
        coverage=insights.coverage,
    )
    keep = list(GuidanceRun.objects.filter(owner=user).values_list("pk", flat=True)[: config.keep_runs])
    GuidanceRun.objects.filter(owner=user).exclude(pk__in=keep).delete()

    return RefreshResult(
        weak=len(insights.weak), revise=len(insights.revise), created=created, updated=updated, expired=expired
    )