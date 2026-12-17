from django.apps import AppConfig


class GuidanceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "guidance"

    def ready(self):
        from . import signals  # noqa: F401  (model file delete hone par disk se bhi hatane ke liye)