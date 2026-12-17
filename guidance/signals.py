import logging

from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import ModelVersion

logger = logging.getLogger(__name__)


@receiver(post_delete, sender=ModelVersion)
def delete_model_file(sender, instance, **kwargs):
    """DB delete commit hone ke baad hi file hatao (rollback par file safe rahe)."""
    if not instance.file:
        return
    name, storage = instance.file.name, instance.file.storage

    def _delete():
        try:
            storage.delete(name)
        except OSError:
            logger.warning("Could not delete model file %s", name)

    transaction.on_commit(_delete)