from datetime import timedelta

from django.db.models import Count, Exists, OuterRef, Q
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role
from config.operations import models as m, policies as p, services as s
from config.operations.screens import record_row
from config.operations.templatetags.ui import due, when
from config.people.access import assignments, memberships
from config.people.models import Capability, Invitation, PortalApplication, Profile
from config.people.onboarding import next_for_member, onboarding, profile_progress
from config.guide.journey import members_without_cohort, suggestion


def rate(top, bottom, label):
    return (label, 100 * top // bottom, "blue") if bottom else None


def tile(title, value, description, icon, tone, module, **query):
    url = reverse("people:index") if module == "people" else reverse("operations:index", args=[module], query=query)
    return title, value, description, icon, tone, url


def module_url(module, **query):
    return reverse("operations:index", args=[module], query=query)


def step(title, detail, url, label):
    """The one thing the home page asks someone to do next."""
    return {"title": title, "detail": detail, "url": url, "label": label}


def task_step(task):
    return step(task.title, f"{task.get_status_display()} · {due(task)}", reverse("operations:detail", args=["task", task.pk]), "Open task")


def create(kind, op="create", pk=0):
    return reverse("operations:action", args=[kind, op, pk])


def counted(number, one, many):
    return f"{number} {one if number == 1 else many}"


def attention(workspace, tasks, applications):
    """Everything waiting on a manager, most urgent first. Empty queues stay out of the way."""
    now = timezone.now()
    blocked = tasks.filter(blockers__isnull=False, blockers__resolved__isnull=True).distinct().count()
    overdue = tasks.exclude(status__in=m.Task.INACTIVE).filter(due__lt=now).count()
    review = tasks.filter(status__in=[m.Task.Status.SUBMITTED, m.Task.Status.REVIEW]).count()
    ideas = p.records(workspace, "idea").filter(
        status__in=[m.Idea.Status.SUBMITTED, m.Idea.Status.REVIEW, m.Idea.Status.SHORTLISTED]).count()
    waiting = PortalApplication.objects.filter(status="Submitted").count() if applications else 0
    loose = members_without_cohort(workspace)
    mail = answers = 0
    if workspace.scope == "ecosystem" and not workspace.identity.development_only:
        mail = m.SharedMail.objects.filter(folder="inbox", unread=True).count()
        from config.people.followup_queue import waiting_messages
        answers = len(waiting_messages())
    rows = (
        (waiting, counted(waiting, "new application", "new applications"), "Read and assign a reviewer", "clipboard-list",
         reverse("portal-queue", query={"stage": "submitted", "status": "Submitted"}), "Review applications"),
        (review, counted(review, "task to review", "tasks to review"), "Submitted work is waiting for feedback", "clipboard-check",
         module_url("work", tab="review"), "Review work"),
        (overdue, counted(overdue, "overdue task", "overdue tasks"), "Past the deadline and still open", "timer",
         module_url("work", status="overdue"), "See overdue tasks"),
        (blocked, counted(blocked, "blocked task", "blocked tasks"), "Someone needs help to continue", "circle-alert",
         module_url("work", tab="blockers"), "See blockers"),
        (ideas, counted(ideas, "idea to evaluate", "ideas to evaluate"), "Waiting for a decision", "lightbulb",
         module_url("innovation", tab="ideas", status="awaiting"), "Evaluate ideas"),
        (loose, counted(loose, "member is not in a cohort", "members are not in a cohort"), "Active members who have not been enrolled yet", "layers",
         module_url("programs", tab="cohorts"), "See cohorts"),
        (answers, counted(answers, "message from a member is waiting", "messages from members are waiting"),
         "Replies and questions from members and registrants with no answer yet", "messages-square",
         reverse("admin-followups", query={"show": "waiting"}), "See messages"),
        (mail, counted(mail, "unread email", "unread emails"), "In the shared inbox", "mail", reverse("workspace-mail"), "Open mail"),
    )
    return [{"count": count, "title": title, "detail": detail, "icon": icon, "url": url, "label": label}
            for count, title, detail, icon, url, label in rows if count]


def shortcuts(workspace, campaigns=None):
    """Common jobs this person is allowed to start, as (label, icon, url)."""
    links = []
    if p.can_manage(workspace, "work"):
        links.append(("Create a task", "clipboard-list", create("task")))
    if workspace.role == Role.MEMBER:
        return [("Submit an idea", "lightbulb", create("idea")),
                ("Find a program", "graduation-cap", module_url("programs", tab="catalog")),
                ("See opportunities", "compass", module_url("community", tab="opportunities")),
                ("Update my profile", "user-round", reverse("people:action", args=["profile", 0]))]
    if workspace.role == Role.AMBASSADOR:
        campaigns = campaigns if campaigns is not None else p.records(workspace, "campaign")
        campaign = campaigns.filter(status="active").order_by("ends").first()
        if campaign:
            links.append(("Record outreach", "megaphone", create("campaign", "outreach", campaign.pk)))
        return [*links, ("My assigned members", "users", reverse("people:index")), ("Submit an idea", "lightbulb", create("idea"))]
    if p.can_manage(workspace, "meetings"):
        links.append(("Schedule a meeting", "calendar-plus", create("meeting")))
    if workspace.people_grants.filter(capability=Capability.INVITE).exists():
        links.append(("Invite a member", "user-round-plus", reverse("invitations:new")))
    if p.can_manage(workspace, "community"):
        links.append(("Post an announcement", "megaphone", create("publication")))
    return links


def overview(workspace, period, applications=False):
    now = timezone.now()
    tasks = p.records(workspace, "task")
    if workspace.role != Role.MANAGEMENT:
        tasks = tasks.filter(assignee=workspace)
    meetings = p.records(workspace, "meeting").filter(cancelled=False)
    upcoming = meetings.filter(starts__gte=now).order_by("starts")
    active = tasks.exclude(status__in=m.Task.INACTIVE)
    approvals = tasks.filter(m.Task.COMPLETED)
    coming_up = [record_row("meeting", item, workspace, brief=True) for item in upcoming[:4]]
    next_task = active.order_by("due").first()
    if workspace.role == Role.MEMBER:
        enrollments = p.records(workspace, "enrollment")
        enrollment = enrollments.filter(completed__isnull=True).order_by("-pk").first()
        phase = enrollment.phases.filter(approved__isnull=True).first() if enrollment else None
        percent = s.phase_progress(phase)[1] if phase else None
        profile = Profile.objects.filter(identity=workspace.identity).defer("photo").first() or Profile(identity=workspace.identity)
        member = memberships(workspace).filter(identity=workspace.identity).first()
        progress = onboarding(member, profile, workspace.scope, actor=workspace)
        next_requirement = progress["upcoming"]
        people_url = reverse("people:index", fragment="onboarding")
        mine = next_for_member(progress)
        urgent = active.filter(Q(status=m.Task.Status.REVISION) | Q(due__lt=now)).order_by("due").first()
        soon = upcoming.filter(starts__lte=now + timedelta(hours=24)).first()
        if mine:
            url = reverse("people:action", args=["profile", 0], query={"field": mine["field"]}) if mine["field"] else people_url
            next_step = step(mine["title"], mine["description"] or "Part of your onboarding", url, "Continue")
        elif profile_progress(profile)["percent"] < 100:
            next_step = suggestion("member-profile", reverse("people:action", args=["profile", 0]))
        elif urgent:
            next_step = task_step(urgent)
        elif soon:
            next_step = step(soon.title, f"Starts {when(soon.starts)}. Check the time, place and joining link.",
                             reverse("operations:detail", args=["meeting", soon.pk]), "View meeting details")
        elif next_task:
            next_step = task_step(next_task)
        elif not enrollment:
            next_step = suggestion("member-program", module_url("programs", tab="catalog"))
        else:
            next_step = suggestion("member-projects", module_url("innovation", tab="projects"))
        return {
            "metrics": [
                tile("Pending tasks", active.count(), "Assigned work remaining", "clipboard-list", "blue", "work"),
                tile("Upcoming meetings", upcoming.count(), "Scheduled meetings", "calendar-days", "sky", "meetings"),
                tile("Active programs", enrollments.filter(completed__isnull=True).count(), "Current enrollments", "graduation-cap", "violet", "programs"),
                tile("Approved tasks", approvals.count(), "Reviewer-approved work", "circle-check", "green", "work", status="approved"),
            ],
            "onboarding": progress,
            "next_step": next_step,
            "next_title": next_requirement["title"] if next_requirement else next_task.title if next_task else "View your profile",
            "next_url": people_url if next_requirement else reverse("operations:detail", args=["task", next_task.pk]) if next_task else reverse("people:index"),
            "quick": shortcuts(workspace),
            "tasks": [record_row("task", item, workspace, brief=True) for item in active.order_by("due")[:4]],
            "coming_up": coming_up,
            "program": str(enrollment.cohort.version.program) if enrollment else "No current enrollment",
            "program_url": reverse("operations:detail", args=["enrollment", enrollment.pk]) if enrollment else module_url("programs", tab="catalog"),
            "enrolled": bool(enrollment),
            "program_progress": [("Phase requirements", percent, "blue")] if percent is not None else [],
            "activities": [(item.title, item.starts, reverse("operations:detail", args=["meeting", item.pk])) for item in upcoming[:4]],
        }
    if workspace.role == Role.AMBASSADOR:
        campaigns = p.records(workspace, "campaign")
        outreach = m.Outreach.objects.filter(campaign__in=campaigns, ambassador=workspace)
        verified, total = outreach.filter(verified=True).count(), outreach.count()
        supported = assignments(workspace).count()
        if next_task:
            next_step = task_step(next_task)
        elif supported:
            next_step = {**suggestion("ambassador-members", reverse("people:index")), "detail": f"You support {counted(supported, 'member', 'members')}."}
        else:
            next_step = suggestion("ambassador-clear", module_url("community"))
        return {
            "metrics": [
                tile("Outreach activities", total, "Recorded activities", "megaphone", "blue", "community"),
                tile("Upcoming events", upcoming.count(), "Scheduled meetings", "calendar-days", "sky", "meetings"),
                tile("Assigned tasks", active.count(), "Work in this workspace", "clipboard-list", "violet", "work"),
                tile("Pending reports", active.filter(report=True).count(), "Activity reports in the work queue", "file-check", "green", "work", tab="reports"),
            ],
            "next_step": next_step, "quick": shortcuts(workspace, campaigns), "coming_up": coming_up,
            "tasks": [record_row("task", item, workspace, brief=True) for item in active.order_by("due")[:5]],
            "assignments": [(item.title, item.due, reverse("operations:detail", args=["task", item.pk])) for item in active.order_by("due")[:5]],
            "verified": verified, "outreach_total": total, "support_count": supported,
            "outreach_percent": 100 * verified // total if total else None,
            "outreach": {"labels": ["Verified", "Pending verification"], "values": [verified, total - verified]} if total else None,
        }
    today = timezone.localdate()
    start = today - timedelta(days=int(period) - 1)
    expected = m.Registration.objects.filter(meeting__in=meetings.filter(starts__lte=now, starts__date__gte=start), expected=True)
    present = expected.filter(attendance__present=True)
    counts = dict(present.order_by().values("meeting__starts__date").annotate(total=Count("pk")).values_list("meeting__starts__date", "total"))
    buckets = list(range(0, int(period), 7 if int(period) > 7 else 1))
    interval = 7 if int(period) > 7 else 1
    eligible = tasks.filter(m.Task.COUNTABLE, required=True, created__date__gte=start)
    enrollments = p.records(workspace, "enrollment")
    pending = tasks.filter(status__in=[m.Task.Status.SUBMITTED, m.Task.Status.REVIEW]).count()
    accepted_invitation = Invitation.objects.filter(
        scope=workspace.scope,
        status=Invitation.Status.ACCEPTED,
        person_id=OuterRef("pk"),
        account_id=OuterRef("identity_id"),
    )
    accepted_members = memberships(workspace).filter(Exists(accepted_invitation)).count()
    active_members = memberships(workspace).filter(status="active").count()
    waiting = attention(workspace, tasks, applications)
    trend = {
        "labels": [(start + timedelta(days=offset)).strftime("%d %b") for offset in buckets],
        "values": [sum(counts.get(start + timedelta(days=day), 0) for day in range(offset, min(offset + interval, int(period)))) for offset in buckets],
    } if counts else None
    return {
        "metrics": [
            ("Active members", active_members, "Members whose membership is active", "users", "blue",
             reverse("people:index", query={"tab": "members", "status": "active"})),
            ("Accepted invitations", accepted_members, "Members who joined by accepting an invitation", "user-round-plus", "sky",
             reverse("invitations:history")),
            tile("Active cohorts", p.records(workspace, "cohort").filter(status="active").count(), "Cohorts within scope", "layers", "sky", "programs", tab="cohorts"),
            tile("Active projects", p.records(workspace, "project").filter(stage__completed=False).count(), "Projects in development", "folder-kanban", "violet", "innovation", tab="projects"),
            tile("Pending reviews", pending, "Submitted tasks awaiting review", "clipboard-check", "amber", "work", tab="review"),
        ],
        "next_step": step(waiting[0]["title"], waiting[0]["detail"], waiting[0]["url"], waiting[0]["label"]) if waiting
        else suggestion("management-clear", module_url("insights")),
        "attention": waiting, "quick": shortcuts(workspace), "coming_up": coming_up,
        "trend": trend, "trend_rows": list(zip(trend["labels"], trend["values"])) if trend else [],
        "performance": [row for row in [
            rate(present.count(), expected.count(), "Attendance rate"),
            rate(eligible.filter(m.Task.COMPLETED).count(), eligible.count(), "Approved task completion"),
            rate(enrollments.filter(completed__isnull=False).count(), enrollments.count(), "Cohort completion"),
        ] if row],
    }
