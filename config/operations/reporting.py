import csv
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django import forms
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from config.accounts.models import Role
from config.people.access import assignments, memberships
from config.people.models import AuditEvent

from . import models as m, policies as p, services as s
from .screens import metric_ratio, share, summary
from .analytics import snapshot
from .wording import change_name


def insights(request, context):
    workspace = context["workspace"]
    management = workspace.role == Role.MANAGEMENT
    options = {"7": 7, "30": 30, "90": 90}
    days = options.get(request.GET.get("period"), 30)
    today = timezone.localdate()
    first = today - timedelta(days=days - 1)
    tasks = p.records(workspace, "task").filter(created__date__range=(first, today))
    if not management:
        tasks = tasks.filter(assignee=workspace)
    projects = p.records(workspace, "project")
    enrollments = p.records(workspace, "enrollment")
    cohorts = p.records(workspace, "cohort")
    campaigns = p.records(workspace, "campaign")
    filters = forms.Form(request.GET)
    choices = {
        "program": p.records(workspace, "program"),
        "cohort": cohorts,
        "track": m.Track.objects.filter(version__in=p.records(workspace, "version")),
        "project": projects,
        "campaign": campaigns,
    }
    for name, query in choices.items():
        if query.exists():
            filters.fields[name] = forms.ModelChoiceField(queryset=query, required=False, empty_label="All")
    selected = filters.cleaned_data if filters.is_valid() else {}
    program, cohort, track, project, campaign = (selected.get(key) for key in choices)
    if program:
        tasks = tasks.filter(cohort__version__program=program)
        enrollments = enrollments.filter(cohort__version__program=program)
    if cohort:
        tasks = tasks.filter(cohort=cohort)
        enrollments = enrollments.filter(cohort=cohort)
    if track:
        tasks = tasks.filter(enrollment__track=track)
        enrollments = enrollments.filter(track=track)
    if project:
        projects = projects.filter(pk=project.pk)
        tasks = tasks.filter(project=project)
    if campaign:
        campaigns = campaigns.filter(pk=campaign.pk)
        tasks = tasks.filter(campaign=campaign)
    approved = tasks.filter(m.Task.COMPLETED)
    expected = tasks.filter(m.Task.COUNTABLE, required=True)
    meetings = p.records(workspace, "meeting").filter(starts__date__range=(first, today), starts__lte=timezone.now(), cancelled=False)
    if program or cohort or track:
        program_meetings = m.PhaseRequirement.objects.filter(
            phase__version__in=enrollments.values("cohort__version_id"), meeting__isnull=False,
        ).values("meeting_id")
        meetings = meetings.filter(pk__in=program_meetings)
    registrations = m.Registration.objects.filter(meeting__in=meetings, expected=True)
    if program or cohort or track:
        registrations = registrations.filter(participant__identity_id__in=enrollments.values("member__identity_id"))
    if not management:
        registrations = registrations.filter(participant=workspace)
    attended = registrations.filter(attendance__present=True)
    activities = m.Outreach.objects.filter(campaign__in=campaigns, occurred__date__range=(first, today))
    if not management:
        activities = activities.filter(ambassador=workspace)
    live = snapshot(workspace, first, today)
    if management:
        metrics = [summary("Total members", live["members"], "users", "people"),
                   summary("Approved required work", metric_ratio(expected.filter(m.Task.COMPLETED).count(), expected.count()), "clipboard-check", "work"),
                   summary("Active projects", projects.filter(stage__completed=False).count(), "folder-kanban", "innovation", tab="projects"),
                   summary("Attendance rate", metric_ratio(attended.count(), registrations.count()), "calendar-check", "meetings", tab="past"),
                   summary("Upcoming meetings", p.records(workspace, "meeting").filter(starts__gte=timezone.now(), cancelled=False).count(),
                           "calendar-clock", "meetings"),
                   summary("Active campaigns", live["active_campaigns"], "megaphone", "community")]
        title, series, field = "Participation trend", attended, "meeting__starts__date"
    elif workspace.role == Role.AMBASSADOR:
        metrics = [summary("Outreach activities", activities.count(), "megaphone", "community"),
                   summary("Members supported", assignments(workspace).values("member").distinct().count(), "users", "people"),
                   summary("Events coordinated", meetings.filter(coordinators=workspace).count(), "calendar-days", "meetings", tab="assigned"),
                   summary("Approved reports", approved.filter(report=True).count(), "file-check", "work", tab="reports")]
        title, series, field = "Outreach trend", activities, "occurred__date"
    else:
        learning = [percent for phase in m.PhaseEnrollment.objects.filter(enrollment__in=enrollments, approved__isnull=True)
                    if (percent := s.phase_progress(phase)[1]) is not None]
        metrics = [summary("Current learning progress", f"{sum(learning) // len(learning)}%" if learning else "Not measured", "graduation-cap", "programs"),
                   summary("Approved tasks", approved.count(), "clipboard-check", "work", status="approved"),
                   summary("Project participation", projects.count(), "folder-kanban", "innovation", tab="projects"),
                   summary("Meetings attended", attended.count(), "calendar-check", "meetings", tab="past")]
        title, series, field = "Participation trend", attended, "meeting__starts__date"
    counts = dict(series.order_by().values(field).annotate(total=Count("pk")).values_list(field, "total"))
    interval = 7 if days > 7 else 1
    buckets = [((first + timedelta(days=start)).strftime("%d %b"),
                sum(counts.get(first + timedelta(days=offset), 0) for offset in range(start, min(start + interval, days))))
               for start in range(0, days, interval)]
    can_report = p.can_manage(workspace, "reports")
    audit = AuditEvent.objects.none()
    if can_report:
        audit = AuditEvent.objects.filter(
            actor__scope=workspace.scope, actor__identity__development_only=workspace.identity.development_only,
            created__date__range=(first, today),
        ).select_related("actor__identity__user").order_by("-created", "-pk")
    query = request.GET.copy()
    query.pop("page", None)
    query.pop("export", None)
    query["period"] = str(days)
    if request.GET.get("export") == "csv":
        if not can_report:
            raise PermissionDenied
        response = HttpResponse(content_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="diginorth-insights.csv"'})
        writer = csv.writer(response)
        if filters.errors:
            return HttpResponse("Invalid report filter.", status=400)
        writer.writerow(["Metric", "Value", "Period start", "Period end"])
        for label, value, _, _ in metrics:
            writer.writerow([label, value, first.isoformat(), today.isoformat()])
        s.audit(workspace, "ops_insights_export", 0, after={"days": days})
        return response
    completion_rows = list(enrollments.order_by().values("cohort__version__program__name").annotate(
        total=Count("pk"), complete=Count("pk", filter=Q(completed__isnull=False)),
    ).order_by("cohort__version__program__name")[:12])
    everyone = share("All programs", enrollments.filter(completed__isnull=False).count(), enrollments.count(), "enrollment")
    audit_page = Paginator(audit, 15).get_page(request.GET.get("page"))
    from config.engage.teams import waiting_count
    return render(request, "operations/insights.html", {
        **context, "metrics": metrics, "period": str(days), "new_projects_waiting": waiting_count(), "period_label": f"{first.day} {first:%b} to {today.day} {today:%b %Y}",
        "chart_title": title, "trend_rows": buckets if counts else (),
        "trend_unit": "activities" if workspace.role == Role.AMBASSADOR else "attendances",
        "audit": audit_page, "audit_rows": [(event, change_name(event.action), plain_values(event.previous), plain_values(event.current))
                                            for event in audit_page], "can_report": can_report,
        "period_options": options.values(), "report_filters": filters, "narrowed": sum(1 for value in selected.values() if value),
        "report_query": query.urlencode(), "completion": everyone,
        "completion_rows": [share(row["cohort__version__program__name"], row["complete"], row["total"], "enrollment")
                            for row in completion_rows],
    })


def plain_values(values):
    """Recorded values as a short sentence: status: active, progress: 40."""
    return ", ".join(f"{key.replace('_', ' ')}: {value}" for key, value in (values or {}).items() if value not in (None, "", [], {}))

