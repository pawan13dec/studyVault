from django.conf import settings
from django.db import models


class TimeStampedModel(models.Model):
    """Har model ko created_at / updated_at free mein milta hai."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class OwnedModel(TimeStampedModel):
    """Private resource jiska ek owner hota hai (ownership-based access control ka base)."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="%(app_label)s_%(class)s_set",
    )

    class Meta:
        abstract = True