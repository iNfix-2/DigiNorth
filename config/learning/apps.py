from django.apps import AppConfig


class LearningConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "config.learning"
    label = "learning"
    verbose_name = "Learning and mentoring"
