import csv
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef, Prefetch
from django.http import HttpResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from config.accounts.access import WORKSPACE_TIME_ZONE, available_roles
from config.accounts.models import Role
from config.dashboard.layout import workspace_context
from config.operations import models as operations
from config.operations.policies import records as operational_records, reviews_applications
from config.operations.templatetags.ui import said, when
from config.operations.wording import change_name

from . import models as m, selectors as s, services as service
from .access import active_support, assignments, eligible_ambassadors, memberships, require, visible_members
from .onboarding import STATUSES, filter_status, next_for_member
from .rows import directory_row, person_name as label


def people_view(view):
    @never_cache
    @login_required
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        context = workspace_context(request)
        if context is None:
            return render(request, "accounts/no_workspace.html", status=403)
        context.update(active_nav="People", people_page=True,
                       people_demo=context["workspace"].identity.development_only)
        with timezone.override(WORKSPACE_TIME_ZONE):
            return view(request, context, *args, **kwargs)
    return wrapped


def tab_url(tab, **query):
    return reverse("people:index", query={"tab": tab, **query})


TABS = {"members": "Members", "assigned": "My members", "appointments": "Appointments",
        "applications": "Applications", "cases": "Support cases", "followups": "Follow-ups"}
# What an empty list says, so nobody wonders whether something is broken.
NOTHING = {"members": "No members yet. Invite someone to begin.", "assigned": "Nobody is assigned to you yet.",
           "appointments": "No role appointments yet.", "applications": "No program applications yet.",
           "cases": "No support cases. Open a member to create one.", "followups": "No follow-ups. Open a member to plan one."}
MORE_FILTERS = ("role", "program", "ambassador", "onboarding", "joined_from", "joined_to")


def link(label, action, pk=None):
    return (label, reverse("people:action", args=[action, pk or 0]))


def profile_for(workspace):
    return m.Profile.objects.filter(identity=workspace.identity).defer("photo").first() or m.Profile(identity=workspace.identity)


def annotated_members(records, scope):
    return records.annotate(has_photo=Exists(m.Profile.objects.filter(
        identity_id=OuterRef("identity_id"), photo__isnull=False,
    ))).prefetch_related(Prefetch("identity__assignments", queryset=available_roles().filter(
        scope=scope,
    ), to_attr="scoped_roles"))


@people_view
@require_safe
def index(request, context):
    workspace = context["workspace"]
    if workspace.role == Role.MEMBER:
        profile = profile_for(workspace)
        member = memberships(workspace).filter(identity=workspace.identity).first()
        progress = service.onboarding(member, profile, workspace.scope, actor=workspace)
        facts = [("Member ID", member.reference if member else ""), ("Email", workspace.identity.email), ("Phone", profile.phone),
                 ("Area", workspace.get_scope_display()), ("Joined", member.joined if member else None)]
        # The last three suit students only, so they appear once filled in.
        about = [("Location", profile.location, True), ("Education", profile.education, True),
                 ("Occupation", profile.occupation, True), ("Skills", profile.skills, True),
                 ("Interests", profile.interests, True), ("About me", profile.biography, True),
                 ("Institution", profile.institution, False), ("Department", profile.department, False),
                 ("Academic level", profile.academic_level, False)]
        return render(request, "people/member.html", {
            **context, "heading": "My profile and onboarding",
            "intro": "Keep your details up to date and finish the steps to get started.",
            "profile": profile, "member": member, "onboarding": progress, "mine": next_for_member(progress),
            "missing": ", ".join(name.lower() for name, done in progress["profile"]["checks"] if not done),
            "facts": [(name, value) for name, value in facts if value],
            "about": [(name, value) for name, value, always in about if value or always],
            "member_support": active_support().filter(member=member, ambassador__scope=workspace.scope) if member else (),
            "member_applications": m.Application.objects.filter(applicant=workspace.identity, program__scope=workspace.scope)
            .exclude(status=m.ApplicationStatus.DRAFT).select_related("program").order_by("-submitted", "-pk"),
            "own_appointments": m.Appointment.objects.filter(
                assignment__identity=workspace.identity, assignment__scope=workspace.scope,
            ).select_related("assignment").order_by("-appointed"),
        })
    return directory(request, context)


def directory(request, context):
    workspace = context["workspace"]
    management = workspace.role == Role.MANAGEMENT
    if management:
        members, appointments, apps, grants = s.management_records(workspace)
        records = {"members": members, "appointments": appointments}
        if m.Capability.REVIEW in grants:
            records["applications"] = apps
        pending = apps.filter(status__in=[m.ApplicationStatus.SUBMITTED, m.ApplicationStatus.REVIEW,
                                          m.ApplicationStatus.CLARIFY, m.ApplicationStatus.WAITLISTED]).count()
        roles = available_roles().filter(scope=workspace.scope, identity__development_only=False)
        if workspace.identity.development_only:
            roles = roles.filter(identity__in=members.values("identity_id"))
        metrics = [
            ("Members", members.count(), "users", tab_url("members")),
            ("Academy students", members.filter(enrolled=True, program__academy=True, program__scope=workspace.scope).count(),
             "graduation-cap", tab_url("members", group="academy")),
            ("Ambassadors", roles.filter(role=Role.AMBASSADOR).count(), "users-round", ""),
            ("Management", roles.filter(role=Role.MANAGEMENT).count(), "shield-check", ""),
            ("Role appointments", appointments.count(), "calendar-days", tab_url("appointments")),
        ]
        if m.Capability.REVIEW in grants:
            metrics.append(("Applications to review", pending, "clipboard-list", tab_url("applications")))
        coming_up = []
        chart_total, chart = s.distribution(apps, [choice for choice in m.ApplicationStatus.choices
                                                   if choice[0] != m.ApplicationStatus.DRAFT])
        chart_title = "Applications by status"
        intro = "Find a member, give them support and see who needs attention."
        links = [("Invite member", "user-round-plus", reverse("invitations:new")),
                 ("Invitations", "mail", reverse("invitations:history"))] if m.Capability.INVITE in grants else []
        links.append(("Onboarding", "list-todo", reverse("people:onboarding_monitor")))
        if reviews_applications(workspace):
            links.append(("Registrations", "clipboard-list", reverse("portal-queue")))
    else:
        assigned, cases, followups = s.ambassador_records(workspace)
        records = {"assigned": assigned, "cases": cases, "followups": followups}
        grants = set(workspace.people_grants.values_list("capability", flat=True))
        upcoming = s.upcoming(followups)
        closed = [m.CaseStatus.RESOLVED, m.CaseStatus.CLOSED]
        metrics = [
            ("Members you support", assigned.count(), "users", tab_url("assigned")),
            ("Open support cases", cases.exclude(status__in=closed).count(), "life-buoy", tab_url("cases", group="active")),
            ("Upcoming follow-ups", upcoming.count(), "calendar-days", tab_url("followups", group="upcoming")),
            ("Resolved cases", cases.filter(status__in=closed).count(), "circle-check", tab_url("cases", group="resolved")),
        ]
        coming_up = [directory_row("followups", row) for row in upcoming[:4]]
        chart_total, chart = s.distribution(assigned, m.SupportStatus.choices)
        chart_title = "How your members are doing"
        intro = "See how your members are doing, record support and plan follow-ups."
        links = [("Onboarding", "list-todo", reverse("people:onboarding_monitor"))]

    tab = request.GET.get("tab", next(iter(records)))
    if tab not in records:
        raise Http404
    filtered, statuses = s.filter_records(workspace, tab, records[tab], request.GET)
    requirements = list(m.Requirement.objects.filter(scope=workspace.scope, role=Role.MEMBER))
    if tab == "members":
        filtered = filter_status(filtered, requirements, workspace.scope, request.GET.get("onboarding", ""))
    if request.GET.get("export") == "csv":
        if m.Capability.EXPORT not in grants or tab not in ("members", "assigned", "appointments", "applications"):
            raise PermissionDenied
        return export_csv(workspace, tab, filtered)
    if tab == "members":
        filtered = s.progress_records(annotated_members(filtered, workspace.scope)).prefetch_related(Prefetch(
            "support_assignments", queryset=active_support().filter(ambassador__scope=workspace.scope),
            to_attr="current_support",
        ))
    if tab == "assigned":
        filtered = filtered.annotate(member_photo=Exists(m.Profile.objects.filter(
            identity_id=OuterRef("member__identity_id"), photo__isnull=False,
        ))).prefetch_related(Prefetch("followups", queryset=s.upcoming(m.FollowUp.objects.all()), to_attr="upcoming"))
        filtered = s.progress_records(filtered, "member__")
    page = Paginator(filtered, 15).get_page(request.GET.get("page"))
    if tab in ("members", "assigned"):
        page.object_list = list(page.object_list)
        for row in page:
            member = row if tab == "members" else row.member
            row.progress = s.member_progress(member, workspace.scope, requirements)
    query = request.GET.copy()
    query.pop("page", None)
    query["tab"] = tab
    export_query = query.copy()
    export_query["export"] = "csv"
    more = sum(bool(request.GET.get(name)) for name in MORE_FILTERS)
    template = "people/directory_panel.html" if request.headers.get("X-People-Fragment") == "records" else "people/directory.html"
    response = render(request, template, {
        **context, "heading": "People", "intro": intro, "metrics": metrics, "links": links,
        "tabs": [(key, TABS[key], queryset.count()) for key, queryset in records.items()], "tab": tab, "tab_name": TABS[tab],
        "page": page, "rows": [directory_row(tab, row) for row in page], "none": NOTHING[tab],
        "statuses": statuses, "more_filters": more,
        "filtering": bool(more or any(request.GET.get(name) for name in ("q", "status", "group", "scope"))),
        "role_choices": Role.choices[1:], "onboarding_statuses": STATUSES,
        "ambassadors": eligible_ambassadors(workspace) if tab == "members" else (),
        "programs": m.ProgramReference.objects.filter(scope=workspace.scope).order_by("name"),
        "query": query.urlencode(), "export_query": export_query.urlencode(),
        "can_export": m.Capability.EXPORT in grants and tab in ("members", "assigned", "appointments", "applications"),
        "can_appoint": tab == "appointments" and bool(service.appointment_roles(workspace)),
        "management": management, "coming_up": coming_up, "chart_title": chart_title, "chart_total": chart_total,
        "chart": [(name, count) for name, count in chart if count],
    })
    response["Vary"] = "X-People-Fragment"
    return response


def export_csv(workspace, tab, records):
    fields = {
        "members": (("Member ID", "Name", "Program", "Status"), lambda r: (r.reference, r.name, r.program or "", r.get_status_display())),
        "assigned": (("Member ID", "Name", "Support status"), lambda r: (r.member.reference, r.member.name, r.get_status_display())),
        "appointments": (("Reference", "Person", "Role", "Status"), lambda r: (r.pk, label(r.assignment.identity), r.assignment.get_role_display(), r.get_status_display())),
        "applications": (("Reference", "Program", "Status"), lambda r: (r.pk, r.program, r.get_status_display())),
    }
    header, transform = fields[tab]
    response = HttpResponse(content_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="people-{tab}.csv"',
    })
    writer = csv.writer(response)
    writer.writerow(header)
    for item in records.iterator(chunk_size=500):
        row = []
        for value in transform(item):
            text = str(value)
            stripped = text.lstrip()
            dangerous = text[:1] in ("\t", "\r", "\n") or bool(stripped and stripped[0] in "=+-@＝＋－＠")
            row.append("'" + text if dangerous else text)
        writer.writerow(row)
    service.record(workspace, "export", 0, current={"tab": tab})
    return response


@people_view
@require_safe
def photo(request, context, pk=None):
    workspace = context["workspace"]
    identity = workspace.identity if pk is None else get_object_or_404(visible_members(workspace), pk=pk).identity
    raw = m.Profile.objects.filter(identity=identity, photo__isnull=False).values_list("photo", flat=True).first()
    if not raw:
        raise Http404
    return HttpResponse(bytes(raw), content_type="image/jpeg", headers={
        "X-Content-Type-Options": "nosniff", "Content-Disposition": "inline; filename=profile-photo.jpg",
    })


@people_view
@require_safe
def member_detail(request, context, pk):
    workspace = context["workspace"]
    management = workspace.role == Role.MANAGEMENT
    member = get_object_or_404(annotated_members(visible_members(workspace), workspace.scope), pk=pk)
    if workspace.role == Role.MEMBER:
        return redirect("people:index")
    profile = m.Profile.objects.filter(identity=member.identity).defer("photo").first() or m.Profile(identity=member.identity)
    grants = set(workspace.people_grants.values_list("capability", flat=True)) if management else set()
    facts = [("Program", str(member.program or "Not in a program")), ("Track", member.track),
             ("Area", member.get_scope_display()), ("Joined", member.joined), ("Activated", member.activated_at)]
    actions, texts, sections, related, links, history, verifier = [], [], [], [], [], [], None
    if not management:
        verifier = workspace
        assignment = get_object_or_404(assignments(workspace), member=member)
        actions = [link("Schedule follow-up", "follow-new", assignment.pk), link("Create support case", "case-new", assignment.pk),
                   link("Update support status", "support-status", assignment.pk)]
        facts.insert(0, ("Support", assignment.get_status_display()))
        _, cases, followups = s.ambassador_records(workspace)
        related = [
            ("Coming up", [directory_row("followups", row, named=False) for row in s.upcoming(followups).filter(assignment=assignment)[:5]]),
            ("Support cases", [directory_row("cases", row, named=False) for row in cases.filter(assignment=assignment).order_by("-updated")[:10]]),
        ]
    else:
        _, appointments, applications, _ = s.management_records(workspace)
        support = member.support_assignments.filter(ambassador__scope=workspace.scope, ambassador__role=Role.AMBASSADOR)
        support = list(support.select_related("ambassador__identity__user").order_by("-active", "-started_at", "-pk"))
        if m.Capability.MEMBERS in grants:
            verifier = workspace
            actions.append(link("Edit membership", "member-edit", pk))
            facts += [("Email", member.identity.email), ("Phone", profile.phone), ("Location", profile.location),
                      ("Occupation", profile.occupation), ("Institution", profile.institution),
                      ("Roles", ", ".join(role.get_role_display() for role in member.identity.scoped_roles))]
            texts = [("About", profile.biography), ("Education", profile.education), ("Skills", profile.skills), ("Interests", profile.interests)]
        if m.Capability.SUPPORT in grants:
            current = next((item for item in support if item.active), None)
            actions.append(link("Change ambassador" if current else "Assign an ambassador", "assign", pk))
            escalated = m.SupportCase.objects.filter(
                assignment__member=member, assignment__ambassador__scope=workspace.scope, status=m.CaseStatus.ESCALATED,
            ).select_related("assignment__member__identity__user")
            related.append(("Needs your help", [directory_row("cases", row, named=False) for row in escalated]))
        if service.appointment_roles(workspace) and member.identity_id != workspace.identity_id:
            actions.append(link("Appoint to a role", "appoint", pk))
        if m.Capability.MEMBERS in grants and m.Requirement.objects.filter(scope=workspace.scope, source=m.Requirement.Source.REVIEW).exists():
            actions.append(link("Record onboarding review", "requirement-review", pk))
        if m.Capability.SUPPORT in grants and current:
            actions.append(link("End ambassador support", "assignment-end", current.pk))
        sections.append({"title": "Ambassador", "none": "No ambassador has been assigned yet.", "rows": [
            (label(item.ambassador.identity), term(item.started_at, item.ended_at), item.get_status_display() if item.active else "Ended")
            for item in support]})
        if m.Capability.REVIEW in grants:
            related.append(("Program applications", [directory_row("applications", row) for row in
                            applications.filter(applicant=member.identity).order_by("-submitted", "-pk")]))
            if reviews_applications(workspace):
                links = [(f"Registration {item.reference}", reverse("portal-detail", args=[item.pk]))
                         for item in member.portalapplication_set.all()]
        related.append(("Role appointments", [directory_row("appointments", row) for row in
                        appointments.filter(assignment__identity=member.identity)]))
        sections += [{"title": title, "rows": rows} for title, rows in (
            ("Programs and meetings", participation(workspace, member)),
            ("Invitations", invitations(workspace, member) if m.Capability.INVITE in grants else []),
        ) if rows]
        events = m.AuditEvent.objects.filter(actor__scope=workspace.scope, target=member.pk,
            action__in=("member-edit", "assign", "requirement-review", "onboarding_completed", "onboarding_progress"),
        ).select_related("actor__identity__user").order_by("-created", "-pk")
        history = [(member_activity(event), signed(event, event.reason), event.created) for event in events]
    return render(request, "people/detail.html", {
        **context, "heading": member.name, "kind_name": "Member", "status": member.get_status_display(), "member": member,
        "back": reverse("people:index"), "back_label": "Back to People",
        "onboarding": service.onboarding(member, profile, workspace.scope, actor=verifier), "actions": actions,
        **filled(facts, texts, related), "sections": sections, "links": links, "history": history,
    })


def filled(facts, texts=(), related=()):
    """Leave out facts, texts and lists with nothing in them."""
    return {"facts": [row for row in facts if row[1]], "texts": [row for row in texts if row[1]], "related": [row for row in related if row[1]]}


def term(started, ended):
    if not started:
        return ""
    return said(ended, f"{when(started)} to") if ended else said(started, "Since")


def signed(event, reason):
    """Who did something, followed by the reason they gave."""
    who = label(event.actor.identity)
    return f"{who}: {reason}" if reason else who


def participation(workspace, member):
    enrollments = operational_records(workspace, "enrollment").filter(member=member).order_by("-created")
    registrations = operations.Registration.objects.filter(
        meeting__in=operational_records(workspace, "meeting"), participant__identity=member.identity,
        participant__scope=workspace.scope,
    ).select_related("meeting", "attendance").order_by("-meeting__starts", "-pk")
    rows = [(row.cohort.title, said(row.created, "Joined"), "Completed" if row.completed else "Enrolled") for row in enrollments]
    return rows + [(row.meeting.title, when(row.meeting.starts), "Present" if getattr(row, "attendance", None) and row.attendance.present
                    else "Registered") for row in registrations]


def invitations(workspace, member):
    sent = m.Invitation.objects.filter(
        person=member, scope=workspace.scope, account=member.identity,
    ).defer("token_hash", "idempotency_key").order_by("-created")
    return [(said(item.created, "Invited"), said(item.accepted_at, "Accepted") if item.accepted_at else "", item.get_status_display())
            for item in sent]


def member_activity(event):
    if event.action == "member-edit":
        statuses = dict(m.MembershipStatus.choices)
        previous, current = (statuses.get(values.get("status"), "Unknown") for values in (event.previous, event.current))
        return f"Membership updated ({previous} → {current})" if previous != current else "Membership details updated"
    if event.action == "assign":
        return "Ambassador assigned" if event.current.get("active") else "Ambassador support ended"
    return change_name(event.action)


def decision_history(kind, pk, scope, statuses):
    """Every recorded decision on an application or appointment, newest first."""
    names = dict(statuses)
    events = m.AuditEvent.objects.filter(action=kind, target=pk, actor__scope=scope)
    rows = []
    for event in events.select_related("actor__identity__user").order_by("-created", "-pk"):
        before, after = (names.get(values.get("status"), "") for values in (event.previous, event.current))
        evidence = event.current.get("evidence")
        rows.append((" → ".join(dict.fromkeys(filter(None, (before, after)))) or "Updated",
                     signed(event, event.reason) + (f"\nEvidence: {evidence}" if evidence else ""), event.created))
    return rows


@people_view
@require_safe
def record_detail(request, context, kind, pk):
    workspace = context["workspace"]
    actions, texts, history, links, next_action = [], [], [], [], False
    if kind in ("case", "followup"):
        management_escalation = workspace.role == Role.MANAGEMENT and kind == "case"
        if management_escalation:
            require(workspace, Role.MANAGEMENT, m.Capability.SUPPORT)
            cases = m.SupportCase.objects.filter(
                assignment__member__in=memberships(workspace),
                assignment__ambassador__scope=workspace.scope, status=m.CaseStatus.ESCALATED,
            )
        else:
            require(workspace, Role.AMBASSADOR)
            _, cases, followups = s.ambassador_records(workspace)
        item = get_object_or_404(cases if kind == "case" else followups, pk=pk)
        heading, member = item.subject, item.assignment.member
        facts = [("Member", member.name), ("Ambassador", label(item.assignment.ambassador.identity))]
        links = [(f"Open {member.name}", reverse("people:member", args=[member.pk]))]
        if kind == "case":
            kind_name, tab = "Support case", "cases"
            facts += [("Reference", f"CASE-{item.pk}"), ("Priority", item.get_priority_display()),
                      ("Opened", item.created), ("Last update", item.updated)]
            texts = [("What is happening", item.description), ("Next action", item.next_action)]
            if not management_escalation:
                history = [(label(note.author.identity), note.body, note.created)
                           for note in item.notes.select_related("author__identity__user").order_by("created")]
                actions, next_action = [link("Add a note or change status", "case-update", item.pk)], item.status != m.CaseStatus.CLOSED
        else:
            kind_name, tab = "Follow-up", "followups"
            facts.append(("Date and time", item.scheduled))
            texts = [("Outcome", item.outcome)]
            if item.status == m.FollowStatus.SCHEDULED:
                actions, next_action = [link("Record outcome", "follow-outcome", pk), link("Reschedule", "follow-edit", pk)], True
    elif kind in ("appointment", "application"):
        require(workspace, Role.MANAGEMENT)
        _, appointments, apps, grants = s.management_records(workspace)
        if kind == "application":
            require(workspace, Role.MANAGEMENT, m.Capability.REVIEW)
            item = get_object_or_404(apps, pk=pk)
            heading, kind_name, tab = label(item.applicant), "Program application", "applications"
            facts = [("Reference", f"APP-{item.pk}"), ("Program", str(item.program)), ("Sent", item.submitted),
                     ("Reviewer", label(item.reviewer.identity) if item.reviewer else "Not assigned yet"),
                     ("Last update", item.updated), ("Passed on", item.onboarding_requested)]
            texts = [("Their statement", item.statement)]
            links = [(f"{document.title} (PDF)", reverse("people:document", args=[document.pk]))
                     for document in item.documents.defer("data").order_by("pk")]
            if service.APPLICATION_TRANSITIONS.get(item.status):
                actions, next_action = [link("Review application", "decision", pk)], True
            history = decision_history(kind, pk, workspace.scope, m.ApplicationStatus.choices)
        else:
            item = get_object_or_404(appointments, pk=pk)
            heading, kind_name, tab = label(item.assignment.identity), "Role appointment", "appointments"
            facts = [("Role", item.assignment.get_role_display()), ("Area", item.assignment.get_scope_display()),
                     ("Starts", item.effective), ("Ends", item.expires_on), ("Appointed by", label(item.appointed_by.identity)),
                     ("Appointed", item.appointed)]
            texts = [("Responsibility", item.responsibility), ("Reason", item.reason)]
            if (item.assignment.role in service.appointment_roles(workspace)
                    and item.assignment.identity_id != workspace.identity_id
                    and service.APPOINTMENT_TRANSITIONS.get(item.status)):
                actions = [link("Update appointment", "appointment-update", pk)]
            history = decision_history(kind, pk, workspace.scope, m.AppointmentStatus.choices)
    else:
        raise Http404
    return render(request, "people/detail.html", {
        **context, "heading": heading, "kind_name": kind_name, "back": tab_url(tab), "back_label": f"Back to {TABS[tab].lower()}",
        "status": item.display_status if kind == "appointment" else item.get_status_display(),
        **filled(facts, texts), "actions": actions, "next_action": next_action, "history": history, "links": links,
        "history_title": "Notes" if kind == "case" else "History",
    })


@people_view
@require_safe
def application_document(request, context, pk):
    workspace = context["workspace"]
    require(workspace, Role.MANAGEMENT, m.Capability.REVIEW)
    applications = s.management_records(workspace)[2]
    document = get_object_or_404(m.ApplicationDocument, pk=pk, application__in=applications)
    return HttpResponse(bytes(document.data), content_type="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="application-document-{document.pk}.pdf"',
        "X-Content-Type-Options": "nosniff",
    })
