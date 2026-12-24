from calendar import Calendar
from datetime import date, timedelta

from django.db.models import Case, Count, Q, Sum, Value, When
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role
from . import models as m, policies as p
from .templatetags.ui import due, said, when

DESCRIPTIONS = {
    "work": ("Your tasks, what is due and the work you have sent in.", "Your own tasks, the work you review and the tasks you manage.",
             "Assign work, review what people send in and clear anything that is blocked."),
    "meetings": ("See what is coming up and reply to invitations.", "See what is coming up, run your meetings and record who came.",
                 "Plan meetings, record who came and turn decisions into tasks."),
    "programs": ("Your programs, your cohort and how far you have come.", "Your cohorts and how each participant is doing.",
                 "Set up programs and cohorts, enroll members and approve their progress."),
    "innovation": ("Share ideas, work on projects and follow their milestones.", "The projects you support and their milestones.",
                   "Review ideas, run project teams and see where each project stands."),
    "community": ("News from DigiNorth and opportunities for you.", "Your campaigns and the people you reach.",
                  "Run campaigns and partnerships, and post announcements and opportunities."),
    "insights": ("Your learning, your meetings and your approved work.", "Your outreach, your members and your approved reports.",
                 "How members, work and meetings are going, and who changed what."),
}
DESCRIPTIONS = {module: dict(zip(Role.values, descriptions)) for module, descriptions in DESCRIPTIONS.items()}


def row_link(kind, row):
    return reverse("operations:detail", args=[kind, row.pk])


def action_link(label, kind, op, pk=0):
    return label, reverse("operations:action", args=[kind, op, pk])


def summary(label, value, icon, module, **query):
    url = reverse("people:index") if module == "people" else reverse("operations:index", args=[module], query=query)
    return label, value, icon, url


def metric_ratio(top, bottom):
    return f"{100 * top // bottom}%" if bottom else "Not measured"


# What each kind of record is called above its title.
KIND_NAMES = {"version": "Program version", "catalog": "Program", "stage": "Project stage", "publication": "Community update"}


def share(label, part, whole, noun):
    """One part of a whole, for a progress line. None when there is nothing to measure yet."""
    if not whole:
        return None
    return label, 100 * part // whole, f"{part} of {whole} {noun}{'' if whole == 1 else 's'}"


ICONS = {"task": "clipboard-list", "meeting": "calendar-days", "cohort": "layers", "enrollment": "graduation-cap",
         "version": "book-open", "catalog": "graduation-cap", "program": "graduation-cap", "stage": "flag", "idea": "lightbulb",
         "project": "folder-kanban", "campaign": "megaphone", "partnership": "handshake", "publication": "megaphone", "resource": "file-text"}


def meeting_state(item):
    now = timezone.now()
    if item.cancelled:
        return "Cancelled"
    if item.status == m.Meeting.Status.DRAFT:
        return "Draft"
    return "Upcoming" if item.starts > now else "Happening now" if item.ends > now else "Past"


def record_title(kind, item, viewer=None):
    """A member knows an enrollment by its program. Everyone else knows it by the person."""
    if kind == "enrollment" and viewer:
        return str(item.cohort.version.program if viewer.role == Role.MEMBER else item.member)
    return str(item)


def record_row(kind, item, viewer=None, brief=False):
    """One line in a list: an icon or date, a title, a few facts, and a status. Brief rows leave out what the page already says."""
    description, status, facts, progress, day = "", "", [], None, None
    if kind == "task":
        facts = [("", "" if brief else item.reference), ("circle-check" if item.completed else "circle-alert" if item.overdue else "calendar-days", due(item))]
        if not viewer or item.assignee_id != viewer.pk:
            facts.append(("user-round", p.actor_name(item.assignee)))
        if item.priority != "normal":
            facts.append(("flag", f"{item.get_priority_display()} priority"))
        progress = item.progress if 0 < item.progress < 100 else None
        status = item.get_status_display()
    elif kind == "meeting":
        day = timezone.localtime(item.starts)
        facts = [("clock", when(item.starts)), ("map-pin" if item.location else "video", item.location or item.get_format_display()),
                 ("user-round", "" if brief else p.actor_name(item.created_by))]
        status = meeting_state(item)
    elif kind == "enrollment":
        facts = [("layers", "" if brief else item.cohort.title), ("compass", item.track.name if item.track else "")]
        status = "Complete" if item.completed else "Enrolled"
    elif kind == "cohort":
        facts = [("graduation-cap", str(item.version)), ("calendar-days", f"Starts {item.starts:%d %b %Y}")]
        status = item.get_status_display()
    elif kind == "idea":
        description, status = item.problem[:130], item.get_status_display()
    elif kind == "project":
        facts, status = [("user-round", f"Led by {p.actor_name(item.lead)}")], item.stage.name
    elif kind == "campaign":
        facts = [("calendar-days", f"{item.starts:%d %b} to {item.ends:%d %b}"), ("map-pin", item.location or item.audience)]
        status = item.get_status_display()
    elif kind == "publication":
        description = item.organisation or item.body[:120]
        if item.deadline:
            facts = [("calendar-days", said(item.deadline, "Closes"))]
        status = "Archived" if item.archived else "Published" if item.published and item.published <= timezone.now() else "Scheduled" if item.published else "Draft"
    else:
        description = getattr(item, "purpose", "") or getattr(item, "objectives", "")
    icon = "compass" if kind == "publication" and item.kind == m.Publication.Kind.OPPORTUNITY else ICONS.get(kind, "file-text")
    return {"title": record_title(kind, item, viewer), "description": description[:160], "status": status, "url": row_link(kind, item),
            "icon": icon, "person": kind == "enrollment" and viewer and viewer.role != Role.MEMBER,
            "facts": [(name, text) for name, text in facts if text], "progress": progress, "day": day}


def work(workspace):
    management = workspace.role == Role.MANAGEMENT
    visible_tasks = p.records(workspace, "task")
    tasks = visible_tasks if management else visible_tasks.filter(assignee=workspace)
    pending = tasks.filter(status__in=[m.Task.Status.ASSIGNED, m.Task.Status.REVISION])
    progress = tasks.filter(status=m.Task.Status.PROGRESS)
    approved = tasks.filter(m.Task.COMPLETED).count()
    eligible = tasks.filter(m.Task.COUNTABLE)
    review = tasks.filter(status__in=[m.Task.Status.SUBMITTED, m.Task.Status.REVIEW])
    open_tasks = tasks.exclude(status__in=m.Task.INACTIVE)
    overdue = open_tasks.filter(due__lt=timezone.now())
    primary = "Task assignments" if management else "Assigned tasks" if workspace.role == Role.AMBASSADOR else "My tasks"
    tabs = {"tasks": (primary, "task", tasks),
            "submissions": ("Submissions", "task", tasks.filter(submissions__isnull=False).distinct())}
    metrics = [summary("Total tasks" if management else "Assigned tasks", tasks.count(), "clipboard-list", "work"),
               summary("In progress", progress.count(), "loader", "work", status="progress"),
               summary("Approved", approved, "circle-check", "work", status="approved")]
    if management:
        blockers = tasks.filter(blockers__resolved__isnull=True, blockers__isnull=False).distinct()
        tabs.update(review=("Review queue", "task", review), blockers=("Blockers", "task", blockers),
                    reports=("Activity reports", "task", tasks.filter(report=True)))
        metrics += [summary("Assigned", tasks.filter(status=m.Task.Status.ASSIGNED).count(), "clipboard-list", "work", status="assigned"),
                    summary("Revision required", tasks.filter(status=m.Task.Status.REVISION).count(), "file-check", "work", status="revision"),
                    summary("Pending reports", review.filter(report=True).count(), "file-check", "work", tab="reports", status="awaiting"),
                    summary("Pending review", review.count(), "file-check", "work", tab="review"),
                    summary("Overdue", overdue.count(), "timer", "work", status="overdue"),
                    summary("Outstanding blockers", blockers.count(), "circle-alert", "work", tab="blockers")]
    else:
        metrics.append(summary("Pending", pending.count(), "clock", "work", status="pending"))
        tabs["team"] = ("Shared team tasks", "task", visible_tasks.filter(team_visible=True).exclude(assignee=workspace))
        tabs["feedback"] = ("Feedback", "task", tasks.filter(submissions__reviews__isnull=False).distinct())
        if workspace.role == Role.AMBASSADOR:
            tabs["oversight"] = ("Work to review", "task", visible_tasks.filter(reviewer=workspace).exclude(assignee=workspace))
            tabs["reports"] = ("Reports", "task", tasks.filter(report=True))
            if p.can_manage(workspace, "work"):
                tabs["created"] = ("Tasks I manage", "task", visible_tasks.filter(created_by=workspace))
    side = {"title": "Task progress", "meter": share("Approved", approved, eligible.count(), "task"),
            "links": [record_row("task", item, workspace, brief=True) for item in open_tasks.order_by("due")[:5]],
            "link_title": "Open deadlines"}
    if management:
        today = timezone.localdate()
        first = today - timedelta(days=27)
        counts = dict(tasks.filter(completed__date__range=(first, today)).order_by().values("completed__date")
                      .annotate(count=Count("pk")).values_list("completed__date", "count"))
        if counts:
            side["trend"] = [
                ((first + timedelta(days=start)).strftime("%d %b"),
                 sum(counts.get(first + timedelta(days=offset), 0) for offset in range(start, start + 7)))
                for start in range(0, 28, 7)
            ]
    return tabs, metrics, side, [action_link("Create task", "task", "create")] if p.can_manage(workspace, "work") else []


def meetings(workspace):
    now = timezone.now()
    rows = p.records(workspace, "meeting")
    upcoming = rows.filter(starts__gte=now, cancelled=False)
    past = rows.filter(starts__lt=now, cancelled=False)
    expected = m.Registration.objects.filter(meeting__in=past, expected=True)
    if workspace.role != Role.MANAGEMENT:
        expected = expected.filter(Q(participant=workspace) | Q(meeting__coordinators=workspace)).distinct()
    tabs = {"upcoming": ("Upcoming meetings", "meeting", upcoming), "past": ("Past meetings", "meeting", past),
            "all": ("All meetings", "meeting", rows)}
    if workspace.role == Role.AMBASSADOR:
        tabs["assigned"] = ("Assigned events", "meeting", rows.filter(coordinators=workspace))
    if workspace.role == Role.MANAGEMENT:
        tabs["decisions"] = ("Meetings with decisions", "meeting", rows.filter(decisions__isnull=False).distinct())
    today = timezone.localdate()
    metrics = [summary("Total meetings", rows.count(), "calendar-days", "meetings", tab="all"),
               summary("This month", rows.filter(starts__year=today.year, starts__month=today.month).count(), "calendar-range", "meetings", tab="all"),
               summary("Upcoming", upcoming.count(), "calendar-clock", "meetings"),
               summary("Attendance rate", metric_ratio(expected.filter(attendance__present=True).count(), expected.count()), "circle-check", "meetings", tab="past")]
    return tabs, metrics, {"title": "Meeting calendar"}, [action_link("Schedule meeting", "meeting", "create")] if p.can_manage(workspace, "meetings") else []


def programs(workspace):
    manager = workspace.role == Role.MANAGEMENT
    cohorts, enrolled, versions = (p.records(workspace, kind) for kind in ("cohort", "enrollment", "version"))
    complete, total = enrolled.filter(completed__isnull=False).count(), enrolled.count()
    tabs = {"enrollment": ("My programs", "enrollment", enrolled),
            "catalog": ("Available programs", "catalog", p.records(workspace, "catalog"))} if workspace.role == Role.MEMBER else {
        "cohorts": ("Cohorts" if manager else "Assigned cohorts", "cohort", cohorts),
        "enrollment": ("Progression reviews" if manager else "Participants", "enrollment", enrolled),
    }
    if manager:
        tabs = {"programs": ("Programs", "program", p.records(workspace, "program")), "versions": ("Versions", "version", versions),
                "resources": ("Resources", "resource", p.records(workspace, "resource")), **tabs}
    metrics = [summary("Programs", versions.values("program").distinct().count(), "graduation-cap", "programs"),
               summary("Active cohorts", cohorts.filter(status="active").count(), "layers", "programs"),
               summary("Participants", total, "users", "programs", tab="enrollment"),
               summary("Approved completion", metric_ratio(complete, total), "circle-check", "programs", tab="enrollment")]
    actions = [action_link("New program", "program", "create"), action_link("New version", "version", "create"), action_link("New cohort", "cohort", "create")]
    if manager:
        actions.append(action_link("New resource", "resource", "create"))
    side = {"title": "Program progress" if workspace.role == Role.MEMBER else "Cohort progress",
            "meter": share("Completed", complete, total, "enrollment")}
    return tabs, metrics, side, actions if p.can_manage(workspace, "programs") else []


def milestone_row(item):
    late = [("circle-alert", said(item.due, "Was due"))] if item.due < timezone.now() else []
    return {"title": item.title, "url": row_link("project", item.project), "day": timezone.localtime(item.due),
            "facts": [("folder-kanban", str(item.project)), *late]}


def innovation(workspace):
    manager = workspace.role == Role.MANAGEMENT
    ideas, projects = p.records(workspace, "idea"), p.records(workspace, "project")
    awaiting = ideas.filter(status__in=[m.Idea.Status.SUBMITTED, m.Idea.Status.REVIEW, m.Idea.Status.SHORTLISTED])
    tabs = {"ideas": ("Idea review queue" if manager else "My ideas", "idea", ideas),
            "projects": ("Projects" if manager else "Assigned projects", "project", projects)}
    if workspace.role == Role.AMBASSADOR:
        tabs = {"projects": tabs["projects"], "ideas": tabs["ideas"]}
    metrics = [summary("Ideas", ideas.count(), "lightbulb", "innovation", tab="ideas"),
               summary("Awaiting review", awaiting.count(), "clipboard-list", "innovation", tab="ideas", status="awaiting"),
               summary("Active projects", projects.filter(stage__completed=False).count(), "folder-kanban", "innovation", tab="projects"),
               summary("Completed projects", projects.filter(stage__completed=True).count(), "flag", "innovation", tab="projects")]
    if manager:
        tabs["stages"] = ("Project stages", "stage", p.records(workspace, "stage"))
    # A project can match once per person in its team, so each one is counted once.
    pipeline = list(projects.order_by("stage__position").values("stage__position", "stage__name")
                    .annotate(total=Count("pk", distinct=True)).values_list("stage__name", "total"))
    milestones = m.Milestone.objects.filter(project__in=projects.filter(stage__completed=False), approved=False)
    side = {"title": "Project pipeline", "bars": pipeline if len(pipeline) > 1 else None, "link_title": "Next milestones",
            "links": [milestone_row(item) for item in milestones.select_related("project").order_by("due", "pk")[:5]]}
    actions = [action_link("New project", "project", "create"), action_link("New project stage", "stage", "create")] if p.can_manage(workspace, "innovation") else (
        [action_link("Share an idea", "idea", "create")] if not manager else [])
    return tabs, metrics, side, actions


def community(workspace):
    manager = workspace.role == Role.MANAGEMENT
    campaigns, publications = p.records(workspace, "campaign"), p.records(workspace, "publication")
    announcements = publications.filter(kind=m.Publication.Kind.ANNOUNCEMENT)
    opportunities = publications.filter(kind=m.Publication.Kind.OPPORTUNITY)
    tabs = {"announcements": ("Announcements", "publication", announcements),
            "opportunities": ("Opportunities", "publication", opportunities)}
    metrics = [summary("Announcements", announcements.count(), "megaphone", "community", tab="announcements"),
               summary("Opportunities", opportunities.count(), "compass", "community", tab="opportunities")]
    if workspace.role != Role.MEMBER:
        tabs = {"campaigns": ("Campaigns" if manager else "My campaigns", "campaign", campaigns), **tabs}
        activities = m.Outreach.objects.filter(campaign__in=campaigns)
        if not manager:
            activities = activities.filter(ambassador=workspace)
        metrics = [summary("Active campaigns", campaigns.filter(status="active").count(), "megaphone", "community"),
                   summary("Outreach activities", activities.count(), "calendar-check", "community"),
                   summary("Verified engagement", activities.filter(verified=True).aggregate(total=Sum("engagements"))["total"] or 0, "users", "community")]
        if manager:
            partners = p.records(workspace, "partnership")
            tabs["partnerships"] = ("Partnerships", "partnership", partners)
            metrics.append(summary("Active partnerships", partners.filter(active=True).count(), "handshake", "community", tab="partnerships"))
    actions = [action_link("New campaign", "campaign", "create"), action_link("New publication", "publication", "create"),
               action_link("New partnership", "partnership", "create")]
    return tabs, metrics, {"title": "From our visits", "photo": True}, actions if p.can_manage(workspace, "community") else []


def in_order(kind, tab, rows):
    """Most useful first: open work by deadline, meetings by date, everything else newest first."""
    if kind == "task":
        still_open = ~Q(status__in=m.Task.INACTIVE)
        return rows.annotate(
            closed=Case(When(still_open, then=Value(0)), When(status=m.Task.Status.DRAFT, then=Value(1)), default=Value(2)),
            undated=Case(When(still_open & Q(due__isnull=True), then=Value(1)), default=Value(0)),
            open_due=Case(When(still_open, then="due")),
        ).order_by("closed", "undated", "open_due", "-pk")
    if kind == "meeting":
        return rows.order_by("starts" if tab == "upcoming" else "-starts", "pk")
    return rows.order_by("-pk")


# Shown when a list is empty: what will appear here, why it is empty and a useful thing to do instead.
NOTHING_YET = {"task": ("No tasks here yet.", "Tasks are pieces of work with a deadline and a reviewer."),
               "meeting": ("No meetings here yet.", "Meetings you are invited to show here with their time, place and joining link."),
               "enrollment": ("No one is enrolled yet.", "People appear here once they join a cohort."),
               "catalog": ("No programs are open for applications right now.", "New programs are announced under Community. Check back soon."),
               "idea": ("No ideas here yet.", "Ideas are suggestions members send in. Good ones become projects."),
               "project": ("No projects here yet.", "Projects are where members build something together."),
               "publication": ("Nothing published here yet.", "Announcements and opportunities for the community show here."),
               "campaign": ("No campaigns here yet.", "Campaigns record outreach to bring new people into DigiNorth."),
               "cohort": ("No cohorts here yet.", "A cohort is a group of members who learn together."),
               "program": ("No programs yet.", "A program is a course of learning with phases and requirements."),
               "resource": ("No resources yet.", "Resources are the reading, videos and files a program uses."),
               "partnership": ("No partnerships recorded yet.", "Record the organisations DigiNorth works with.")}


TASK_TABS = {"submissions": ("No work has been handed in yet.", "Submitted work shows here with its review and feedback."),
             "review": ("Nothing is waiting for review.", "Work shows here when someone submits it for review."),
             "blockers": ("No one is stuck right now.", "When someone reports a blocker on a task, it shows here until it is resolved."),
             "reports": ("No activity reports yet.", "Activity reports are tasks where someone reports on a period of their work.")}


def nothing_yet(workspace, kind, tab=""):
    """An empty list says what would be here, why it is empty and a useful place to go next."""
    member = workspace.role == Role.MEMBER
    manages = kind in p.KINDS and p.can_manage(workspace, p.KINDS[kind])
    text, why = NOTHING_YET.get(kind, ("Nothing here yet.", ""))
    link = None
    if kind == "task" and tab in TASK_TABS:
        text, why = TASK_TABS[tab]
        if tab == "submissions" and not manages:
            text, link = "You haven't handed in any work yet.", ("See my tasks", "?tab=tasks")
    elif kind == "task" and not manages and tab in ("tasks", ""):
        text, why = ("You don't have any assignments yet.",
                     "When a coordinator gives you work, it shows here and on your home page. Meanwhile, the learning resources are a good place to start.")
        link = ("Explore learning resources", reverse("operations:index", args=["programs"]))
    elif kind == "task" and manages:
        link = action_link("Assign a task", "task", "create")
    elif kind == "meeting" and manages:
        link = action_link("Schedule a meeting", "meeting", "create")
    elif kind == "meeting" and tab == "upcoming":
        text, link = "There are no upcoming meetings.", ("See past meetings", "?tab=past")
    elif kind == "enrollment" and member:
        text, why = "You have not joined a program yet.", "Join a program to be placed in a cohort with other members."
        link = ("See available programs", "?tab=catalog")
    elif kind == "idea" and workspace.role != Role.MANAGEMENT:
        text, link = "You have not shared an idea yet.", action_link("Share an idea", "idea", "create")
    elif kind == "project" and not manages:
        text, why = "You haven't joined a project yet.", "Ask to join a project that's looking for people, or share your own idea."
        link = ("See projects to join", reverse("open-projects"))
    elif kind == "cohort" and manages:
        link = action_link("New cohort", "cohort", "create")
    elif kind == "cohort":
        text, why = "No cohorts are assigned to you yet.", "Management assigns cohorts. Ask them if you expected one."
    elif kind == "program" and manages:
        link = action_link("New program", "program", "create")
    elif kind == "resource" and manages:
        link = action_link("New resource", "resource", "create")
    elif kind == "campaign" and manages:
        link = action_link("New campaign", "campaign", "create")
    elif kind == "publication" and manages:
        link = action_link("Post an announcement", "publication", "create")
    return text, link, why


LISTS = {"work": work, "meetings": meetings, "programs": programs, "innovation": innovation, "community": community}


def listings(workspace, module):
    return LISTS[module](workspace)


def calendar_grid(request, query):
    today = timezone.localdate()
    try:
        selected = date.fromisoformat(request.GET.get("month", "") + "-01")
    except ValueError:
        selected = today.replace(day=1)
    if not 1900 <= selected.year < 9999:
        selected = today.replace(day=1)
    prev = (selected - timedelta(days=1)).replace(day=1)
    following = (selected + timedelta(days=32)).replace(day=1)
    meetings = {}
    for row in query.filter(starts__date__gte=selected, starts__date__lt=following, cancelled=False):
        meetings.setdefault(timezone.localtime(row.starts).date(), []).append(row.title)
    return {"title": selected.strftime("%B %Y"), "month": selected.strftime("%Y-%m"), "previous": prev.strftime("%Y-%m"),
            "next": following.strftime("%Y-%m"), "today": today, "weeks": [
                [(day if day.month == selected.month else None, meetings.get(day, ())) for day in week]
                for week in Calendar().monthdatescalendar(selected.year, selected.month)]}

