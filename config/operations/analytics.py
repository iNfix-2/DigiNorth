from django.db.models import Count, Q
from django.utils import timezone

from config.accounts.models import Role
from config.people.access import memberships

from . import models as m, policies as p


def snapshot(workspace, start=None, end=None):
    """Return scoped, database-derived operational metrics for dashboards and exports."""
    now = timezone.now()
    tasks = p.records(workspace, "task")
    meetings = p.records(workspace, "meeting")
    if workspace.role != Role.MANAGEMENT:
        tasks = tasks.filter(assignee=workspace)
    if start:
        tasks = tasks.filter(created__date__gte=start)
        meetings = meetings.filter(starts__date__gte=start)
    if end:
        tasks = tasks.filter(created__date__lte=end)
        meetings = meetings.filter(starts__date__lte=end)
    open_tasks = tasks.filter(m.Task.COUNTABLE)
    completed = tasks.filter(m.Task.COMPLETED)
    registrations = m.Registration.objects.filter(meeting__in=meetings, expected=True)
    if workspace.role != Role.MANAGEMENT:
        registrations = registrations.filter(participant=workspace)
    return {
        "members": memberships(workspace).count() if workspace.role == Role.MANAGEMENT else 1,
        "tasks": tasks.count(),
        "published_tasks": open_tasks.count(),
        "in_progress": tasks.filter(status=m.Task.Status.PROGRESS).count(),
        "pending_reviews": tasks.filter(status__in=(m.Task.Status.SUBMITTED, m.Task.Status.REVIEW)).count(),
        "completed_tasks": completed.count(),
        "overdue_tasks": open_tasks.filter(due__lt=now).exclude(m.Task.COMPLETED).count(),
        "unresolved_blockers": m.Blocker.objects.filter(task__in=tasks, resolved__isnull=True).count(),
        "meetings": meetings.count(),
        "upcoming_meetings": meetings.filter(starts__gte=now, cancelled=False).count(),
        "pending_responses": registrations.filter(response=m.Registration.Response.PENDING).count(),
        "attendance_recorded": registrations.filter(attendance__isnull=False).count(),
        "active_programs": p.records(workspace, "version").filter(active=True).count(),
        "active_projects": p.records(workspace, "project").filter(stage__completed=False).count(),
        "published_announcements": p.records(workspace, "publication").filter(
            kind=m.Publication.Kind.ANNOUNCEMENT, published__lte=now, archived=False).count(),
        "active_campaigns": p.records(workspace, "campaign").filter(status="active").count(),
    }
