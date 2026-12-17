from django.db import models
from django.urls import reverse
from django.utils import timezone
from resources.models import material_storage
from core.models import OwnedModel
from learning.models import Subject, Topic


class MLRecommendation(OwnedModel):
    """Ek area (topic ya subject) ke liye ek salah. (Naam purane plan se hai; 10B mein ye rule-based hain.)"""

    class Kind(models.TextChoices):
        WEAK_TOPIC = "weak_topic", "Weak area"
        REVISE = "revise", "Revise next"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        DISMISSED = "dismissed", "Dismissed"
        EXPIRED = "expired", "Expired"  # wajah khatam ho gayi

    class Confidence(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"

    kind = models.CharField(max_length=12, choices=Kind.choices)
    area_key = models.CharField(max_length=24)  # "topic:12" / "subject:3"
    area_kind = models.CharField(max_length=8)
    area_name = models.CharField(max_length=200)  # snapshot: topic delete ho jaye tab bhi naam bacha rahe
    subject_name = models.CharField(max_length=200, blank=True)
    topic = models.ForeignKey(Topic, null=True, blank=True, on_delete=models.SET_NULL, related_name="recommendations")
    subject = models.ForeignKey(Subject, null=True, blank=True, on_delete=models.SET_NULL, related_name="recommendations")

    score = models.FloatField()  # weak score / revision priority (0-100)
    confidence = models.CharField(max_length=8, choices=Confidence.choices)
    reasons = models.JSONField(default=list)
    algorithm_version = models.CharField(max_length=30)

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    status_changed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-score", "pk"]
        indexes = [models.Index(fields=["owner", "status", "kind"], name="rec_owner_status_kind_idx")]
        constraints = [
            models.UniqueConstraint(fields=["owner", "kind", "area_key"], name="unique_recommendation_per_area"),
        ]

    @property
    def score_rounded(self) -> int:
        return int(round(self.score))

    @property
    def confidence_color(self) -> str:
        return {"high": "success", "medium": "info", "low": "secondary"}.get(self.confidence, "secondary")

    def action_links(self) -> list:
        """(label, url) list: user seedha kaam shuru kar sake."""
        links = []
        if self.topic_id:
            links.append(("Open course", reverse("learning:course_detail", args=[self.topic.course_id])))
        if self.subject_id:
            subject = self.subject_id
            links += [
                ("Take a quiz", f"{reverse('assessments:quiz_list')}?subject={subject}"),
                ("Revise flashcards", f"{reverse('revision:study')}?subject={subject}"),
                ("Review notes", f"{reverse('resources:note_list')}?subject={subject}"),
            ]
        return links

    def __str__(self):
        return f"{self.get_kind_display()}: {self.area_name}"


class GuidanceRun(OwnedModel):
    """Har refresh ka record: kab, kaun sa algorithm version, kitna data."""

    algorithm_version = models.CharField(max_length=30)
    areas_evaluated = models.PositiveIntegerField(default=0)
    weak_count = models.PositiveIntegerField(default=0)
    revise_count = models.PositiveIntegerField(default=0)
    coverage = models.JSONField(default=dict)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["owner", "-created_at"], name="guidance_run_owner_idx")]

    def __str__(self):
        return f"Run {self.pk} ({self.algorithm_version})"
    

def model_upload_to(instance, filename):
    """Private storage mein user-wise folder. Naam server banata hai, user nahi."""
    return f"ml_models/user_{instance.owner_id}/{instance.name}_v{instance.version}.joblib"


class ModelVersion(OwnedModel):
    """Har training ek version. Active version se predictions bante hain."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        RETIRED = "retired", "Retired"
        REJECTED = "rejected", "Rejected (not reliable enough)"

    name = models.CharField(max_length=40)
    version = models.PositiveIntegerField()
    algorithm = models.CharField(max_length=40)
    feature_version = models.CharField(max_length=20)
    feature_names = models.JSONField(default=list)
    status = models.CharField(max_length=10, choices=Status.choices)
    trained_at = models.DateTimeField(default=timezone.now)

    n_rows = models.PositiveIntegerField(default=0)
    n_train = models.PositiveIntegerField(default=0)
    n_test = models.PositiveIntegerField(default=0)
    metrics = models.JSONField(default=dict)
    notes = models.JSONField(default=list)  # rejected hone ki wajah

    file = models.FileField(upload_to=model_upload_to, storage=material_storage, max_length=255, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-version"]
        indexes = [models.Index(fields=["owner", "name", "status"], name="modelver_owner_name_idx")]
        constraints = [
            models.UniqueConstraint(fields=["owner", "name", "version"], name="unique_model_version"),
            models.UniqueConstraint(
                fields=["owner", "name"], condition=models.Q(status="active"), name="one_active_model_per_name"
            ),
        ]

    def _percent(self, key):
        value = self.metrics.get(key)
        return None if value is None else round(value * 100)

    @property
    def accuracy_percent(self):
        return self._percent("accuracy")

    @property
    def majority_percent(self):
        return self._percent("baseline_majority_accuracy")

    @property
    def rule_percent(self):
        return self._percent("baseline_rule_accuracy")

    @property
    def auc_display(self):
        value = self.metrics.get("roc_auc")
        return None if value is None else round(value, 2)

    @property
    def brier_display(self):
        value = self.metrics.get("brier")
        return None if value is None else round(value, 3)

    @property
    def baseline_brier_display(self):
        value = self.metrics.get("baseline_brier")
        return None if value is None else round(value, 3)

    def __str__(self):
        return f"{self.name} v{self.version} ({self.get_status_display()})"