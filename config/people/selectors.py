from django.db.models import Count, Exists, OuterRef, Q
from django.utils.dateparse import parse_date
from django.utils import timezone

from config.accounts.access import available_roles
from config.accounts.models import Role

from . import models as m
from .access import active_support, assignments, memberships
from .onboarding import onboarding


def management_records(workspace):
    people = memberships(workspace)
    grants = set(workspace.people_grants.values_list("capability", flat=True))
    appointments = m.Appointment.objects.filter(assignment__scope=workspace.scope).select_related(
        "assignment__identity__user", "appointed_by__identity__user",
    )
    applications = m.Application.objects.filter(program__scope=workspace.scope).exclude(
        status=m.ApplicationStatus.DRAFT,
    ).select_related("applicant__user", "program", "reviewer__identity__user")
    appointments = appointments.filter(assignment__identity__development_only=False)
    applications = applications.filter(applicant__development_only=False)
    if workspace.identity.development_only:
        appointments = appointments.filter(assignment__identity__in=people.values("identity_id"))
        applications = applications.filter(applicant__in=people.values("identity_id"))
    if m.Capability.REVIEW not in grants:
        applications = applications.none()
    return people, appointments, applications, grants


def ambassador_records(workspace):
    records = assignments(workspace)
    cases = m.SupportCase.objects.filter(assignment__in=records).select_related(
        "assignment__member__identity__user", "assignment__ambassador__identity__user",
    )
    followups = m.FollowUp.objects.filter(assignment__in=records).select_related(
        "assignment__member__identity__user", "assignment__ambassador__identity__user",
    )
    return records, cases, followups


def member_progress(member, scope, requirements):
    profile = getattr(member.identity, "profile", None) or m.Profile(identity=member.identity)
    return onboarding(member, profile, scope, requirements=requirements)


def progress_records(records, prefix=""):
    return records.select_related(prefix + "identity__profile", prefix + "requirementreview").defer(
        prefix + "identity__profile__photo",
    ).prefetch_related(prefix + "identity__assignments", prefix + "onboarding_completions")


def search_people(records, prefix, query, email=False):
    if not query:
        return records
    terms = Q()
    for part in query.split()[:8]:
        name = Q(**{prefix + "identity__user__first_name__icontains": part}) | Q(
            **{prefix + "identity__user__last_name__icontains": part},
        )
        if email:
            name |= Q(**{prefix + "identity__email__icontains": part})
        terms &= name
    number = query.upper().removeprefix("DN-")
    if number.isascii() and number.isdecimal() and len(number) <= 18:
        terms |= Q(**{prefix + "identity_id": int(number)})
    return records.filter(terms)


def filter_records(workspace, tab, records, query):
    search = query.get("q", "").strip()[:160]
    status = query.get("status", "")
    program = query.get("program", "")
    role = query.get("role", "")
    status_choices = {
        "members": m.MembershipStatus, "assigned": m.SupportStatus, "cases": m.CaseStatus,
        "followups": m.FollowStatus, "appointments": m.AppointmentStatus, "applications": m.ApplicationStatus,
    }[tab]
    group = query.get("group")
    closed = (m.CaseStatus.RESOLVED, m.CaseStatus.CLOSED)
    if tab == "members" and group == "academy":
        records = records.filter(enrolled=True, program__academy=True, program__scope=workspace.scope)
    elif tab == "cases" and group == "resolved":
        records = records.filter(status__in=closed)
    elif tab == "cases" and group == "active":
        records = records.exclude(status__in=closed)
    elif tab == "followups" and group == "upcoming":
        records = upcoming(records)
    if status in status_choices.values:
        records = records.filter(status=status)
    if tab in ("members", "assigned"):
        prefix = "member__" if tab == "assigned" else ""
        records = search_people(records, prefix, search, email=tab == "members")
        if program.isascii() and program.isdecimal() and len(program) <= 18:
            records = records.filter(**{prefix + "program_id": int(program)})
    if tab == "members":
        if query.get("scope") and query["scope"] != workspace.scope:
            records = records.none()
        ambassador = query.get("ambassador", "")
        support = active_support().filter(member=OuterRef("pk"), ambassador__scope=workspace.scope)
        if ambassador == "unassigned":
            records = records.filter(~Exists(support))
        elif ambassador.isascii() and ambassador.isdecimal() and len(ambassador) <= 18:
            records = records.filter(Exists(support.filter(ambassador_id=int(ambassador))))
        for field, lookup in (("joined_from", "joined__gte"), ("joined_to", "joined__lte")):
            try:
                date = parse_date(query.get(field, "")[:10])
            except ValueError:
                date = None
            if date:
                records = records.filter(**{lookup: date})
    if tab == "members" and role in (Role.AMBASSADOR, Role.MANAGEMENT):
        records = records.filter(Exists(available_roles().filter(
            identity_id=OuterRef("identity_id"), role=role, scope=workspace.scope,
        )))
    if tab in ("cases", "followups") and search:
        match = Q(subject__icontains=search) | Q(
            assignment__member__identity__user__first_name__icontains=search,
        ) | Q(assignment__member__identity__user__last_name__icontains=search)
        number = search.upper().removeprefix("CASE-")
        if number.isascii() and number.isdecimal() and len(number) <= 18:
            match |= Q(pk=int(number))
        records = records.filter(match)
    if tab == "appointments" and search:
        records = records.filter(Q(responsibility__icontains=search) | Q(
            assignment__identity__user__first_name__icontains=search,
        ) | Q(assignment__identity__user__last_name__icontains=search))
    if tab == "appointments" and status == "expired":
        records = records.filter(status__in=(m.AppointmentStatus.ACTIVE, m.AppointmentStatus.PENDING,
                                              m.AppointmentStatus.SUSPENDED), expires_on__lt=timezone.localdate())
    elif tab == "appointments" and status in (m.AppointmentStatus.ACTIVE, m.AppointmentStatus.PENDING,
                                              m.AppointmentStatus.SUSPENDED):
        records = records.filter(Q(expires_on__isnull=True) | Q(expires_on__gte=timezone.localdate()))
    if tab == "applications" and search:
        match = Q(program__name__icontains=search) | Q(
            applicant__user__first_name__icontains=search,
        ) | Q(applicant__user__last_name__icontains=search)
        number = search.upper().removeprefix("APP-")
        if number.isascii() and number.isdecimal() and len(number) <= 18:
            match |= Q(pk=int(number))
        records = records.filter(match)
    if tab == "applications" and program.isascii() and program.isdecimal() and len(program) <= 18:
        records = records.filter(program_id=int(program))
    ordering = {
        "members": ("-joined", "-pk"), "assigned": ("member__identity__user__last_name", "pk"),
        "cases": ("-updated", "-pk"), "followups": ("scheduled", "pk"),
        "appointments": ("-appointed", "-pk"), "applications": ("-submitted", "-pk"),
    }[tab]
    if tab == "members" and query.get("sort") == "name":
        ordering = ("identity__user__last_name", "identity__user__first_name", "pk")
    statuses = status_choices.choices
    if tab == "appointments":
        statuses = [*statuses, ("expired", "Expired")]
    if tab == "applications":
        statuses = [(value, title) for value, title in statuses if value != m.ApplicationStatus.DRAFT]
    return records.order_by(*ordering), statuses


def distribution(records, choices):
    """How many records hold each status: the total, then (name, count) pairs."""
    counts = dict(records.order_by().values("status").annotate(count=Count("pk")).values_list("status", "count"))
    return sum(counts.values()), [(name, counts.get(value, 0)) for value, name in choices]


def upcoming(followups):
    return followups.filter(status=m.FollowStatus.SCHEDULED, scheduled__gte=timezone.now()).order_by("scheduled", "pk")

