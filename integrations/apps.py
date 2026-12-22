from django.apps import AppConfig


class IntegrationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "integrations"
    verbose_name = "Enterprise Integrations"

    def ready(self):
        # Register drf-spectacular auth scheme for partner API keys.
        from integrations.api import schema  # noqa: F401
