from django.apps import AppConfig


class PeopleConfig(AppConfig):
    name = "config.people"

    def ready(self):
        from . import signals  # noqa: F401

