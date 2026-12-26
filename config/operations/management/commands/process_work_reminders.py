from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from config.operations import models as m, policies as p, services as s


class Command(BaseCommand):
    help = "Generate due in-app reminders for active Work deadlines."

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=48)

    def handle(self, *args, **options):
        now = timezone.now()
        until = now + timedelta(hours=max(1, options["hours"]))
        total = 0
        for task in m.Task.objects.filter(due__gt=now, due__lte=until).exclude(status__in=m.Task.INACTIVE).select_related("assignee"):
            if not task.assignee.active or not task.assignee.identity.user.is_active:
                continue
            workspace = task.assignee
            if not p.records(workspace, "task").filter(pk=task.pk).exists():
                continue
            before = workspace.operations_notices.filter(event_key=f"reminder:task:{task.pk}:{task.due.isoformat()}").exists()
            if not before:
                s.inform(workspace, "task", task.pk, f"reminder:task:{task.pk}:{task.due.isoformat()}", "Work deadline approaching")
                total += 1
        self.stdout.write(self.style.SUCCESS(f"Generated {total} work deadline reminders."))
