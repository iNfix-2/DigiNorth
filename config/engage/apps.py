from django.apps import AppConfig


class EngageConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "config.engage"
    label = "engage"
    verbose_name = "Engagement"

    def ready(self):
        from . import participation, shares
        participation.connect()
        shares.connect()
