import logging

from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import Diagram, NoteImage, StudyMaterial

logger = logging.getLogger(__name__)


def _remove_file_after_commit(field_file) -> None:
    """DB delete commit hone ke baad hi disk se file hatao (rollback hua to file safe rahe)."""
    if not field_file:
        return
    name, storage = field_file.name, field_file.storage

    def _delete():
        try:
            storage.delete(name)
        except OSError:
            logger.warning("Could not delete stored file %s", name)

    transaction.on_commit(_delete)


@receiver(post_delete, sender=StudyMaterial)
def delete_material_file(sender, instance, **kwargs):
    _remove_file_after_commit(instance.file)


@receiver(post_delete, sender=Diagram)
def delete_diagram_file(sender, instance, **kwargs):
    _remove_file_after_commit(instance.file)


@receiver(post_delete, sender=NoteImage)
def delete_note_image_file(sender, instance, **kwargs):
    _remove_file_after_commit(instance.image)