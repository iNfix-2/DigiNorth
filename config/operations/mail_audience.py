"""Who a message goes to: people, addresses and groups from across DigiNorth, worked out as one list of unique people.

A group is written as a short token, so a draft keeps the group itself rather than a frozen list:

    all                         Every active member
    members:<status>            Members who are active, on hold or inactive
    staff, staff:<role>         Management and ambassadors
    program:<id>                Members of one programme
    cohort:<id>                 Everyone enrolled in a cohort
    cohort:<id>:track:<id>      Enrolled in a cohort, on one track
    cohort:<id>:pending         Enrolled in a cohort, with unfinished work
    task:<id>:<state>           People given this task (state: all, pending, submitted, overdue, done)
    project:<id>                A project team: lead, mentor and members
    meeting:<id>[:<response>]   People invited to a meeting
    publication:<id>            The audience of an announcement
    applications:<status>       Applicants with one status, or all of them
    audience:all                Everyone in the Audience directory (contacts, with or without an account)
    audience:stage:<stage>      Contacts at one stage: registered, clicked, invited or new
    audience:source:<id>        Contacts from one import source (the id of one contact from it)
    audience:saved:<id>         A saved audience
Contacts who asked to stop DigiNorth emails are never in an audience group.
    p:<id>                      One person with a DigiNorth account
    e:<address>                 Any email address

Each group is looked up through DigiNorth's access rules for the sender, when the list is shown and again before sending.
"""
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Count, Min, Q
from django.utils import timezone
from django.utils.text import slugify

from config.accounts.models import EmailIdentity, Role, RoleAssignment
from config.people.access import visible_members
from config.people.models import MembershipStatus, PortalApplication, ProgramReference
from config.people.portal import STATUSES

from . import models as m
from . import policies as p
from .mail_fields import task_groups
from .models import ContactAcquisition, MailContact, OutreachOptOut, SavedMailAudience

TASK_STATES = {"pending": "still need to submit", "submitted": "have submitted", "overdue": "are overdue", "done": "are approved", "all": "were given this task"}
RESPONSES = {"accepted": "Accepted", "pending": "Not answered yet", "declined": "Declined", "tentative": "Maybe"}
MEMBER_STATES = {"active": "Active members", "on_hold": "Members on hold", "inactive": "Inactive members"}
STAFF = {"": "Staff and management", "management": "Management", "ambassador": "Ambassadors"}
MAX_PEOPLE = 5000


@dataclass
class Person:
    email: str
    name: str = ""
    first: str = ""
    last: str = ""
    identity_id: int | None = None
    via: dict = field(default_factory=dict)  # category: record ids this person was chosen through
    sources: list = field(default_factory=list)  # the tokens that chose them

    def reached(self, category, pk):
        self.via.setdefault(category, [])
        if pk not in self.via[category]:
            self.via[category].append(pk)


def valid_address(value):
    try:
        validate_email(value)
    except ValidationError:
        return False
    return len(value) <= 254


def from_identity(identity):
    user = identity.user
    return Person(email=identity.email.lower(), name=user.get_full_name(), first=user.first_name, last=user.last_name, identity_id=identity.pk)


def people_in_scope(actor):
    """Everyone with an active place in the sender's part of DigiNorth: the widest list a search may show."""
    return EmailIdentity.objects.filter(
        user__is_active=True, development_only=False,
    ).filter(Q(assignments__active=True, assignments__scope=actor.scope) | Q(memberships__scope=actor.scope)).distinct()


def members(actor, status=None):
    rows = visible_members(actor).filter(identity__user__is_active=True)
    return rows.filter(status=status) if status else rows


def staff(actor, role=""):
    rows = RoleAssignment.objects.filter(active=True, identity__user__is_active=True, scope=actor.scope, identity__development_only=False,
                                         role__in=[role] if role else [Role.MANAGEMENT, Role.AMBASSADOR])
    return rows.select_related("identity__user")


def number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def contacts(actor, rest):
    """(label, detail, contacts) for an Audience token, or None. People who opted out are always left out."""
    from .audience_crm import STAGES, with_stage   # audience_crm needs mail_api, which needs this module
    rows = with_stage(MailContact.objects.all(), actor).filter(opted_out=False)
    what, _, value = rest.partition(":")
    if what == "all":
        return "All contacts", "Everyone in the Audience directory", rows
    if what == "stage" and value in STAGES:
        return f"Contacts: {STAGES[value][0]}", "Audience by stage", rows.filter(STAGES[value][1])
    if what == "source":
        row = ContactAcquisition.objects.filter(pk=number(value)).first()
        if row:
            return f"Contacts from {row.source}", "Audience by source", rows.filter(acquisition__source=row.source)
    if what == "saved":
        saved = SavedMailAudience.objects.filter(pk=number(value)).first()
        if saved:
            return saved.name, "Saved audience", rows.filter(pk__in=saved.contacts.values("pk"))
    return None


def from_contact(contact):
    name = " ".join(contact.name.split())
    first, _, last = name.partition(" ")
    return Person(email=contact.email.lower(), name=name, first=first, last=last)


def sources():
    """Each import source once, as (id of one contact from it, source, number of contacts)."""
    rows = ContactAcquisition.objects.order_by().values("source").annotate(first=Min("pk"), total=Count("pk")).order_by("source")
    return [(row["first"], row["source"], row["total"]) for row in rows]


class Expansion:
    """The people behind one token, and how to describe it."""

    def __init__(self, label, detail="", people=(), category="", record=None, kind="group"):
        self.label, self.detail, self.people, self.category, self.record, self.kind = label, detail, list(people), category, record, kind


def expand(actor, token):
    """Everyone a token stands for, as people with how they were reached. Unknown or forbidden tokens stand for nobody."""
    kind, _, rest = token.partition(":")
    if kind == "e":
        address = rest.strip().lower()
        return Expansion(address, "Email address", [Person(email=address)] if valid_address(address) else [], kind="address")
    if kind == "p":
        identity = people_in_scope(actor).filter(pk=number(rest)).select_related("user").first()
        if not identity:
            return Expansion("Unknown person", "", [], kind="person")
        person = from_identity(identity)
        return Expansion(person.name or person.email, person.email, [person], kind="person")
    if kind == "all":
        rows = members(actor, MembershipStatus.ACTIVE)
        return Expansion("All members", "Every active member", (from_identity(r.identity) for r in rows))
    if kind == "members" and rest in MEMBER_STATES:
        return Expansion(MEMBER_STATES[rest], "Members by status", (from_identity(r.identity) for r in members(actor, rest)))
    if kind == "staff" and rest in STAFF:
        return Expansion(STAFF[rest], "Staff", (from_identity(r.identity) for r in staff(actor, rest)))
    if kind == "program":
        program = ProgramReference.objects.filter(scope=actor.scope, pk=number(rest)).first()
        if not program:
            return Expansion("Unknown programme")
        rows = members(actor, MembershipStatus.ACTIVE).filter(program=program)
        return Expansion(program.name, "Programme members", (from_identity(r.identity) for r in rows))
    if kind == "cohort":
        parts = rest.split(":")
        cohort = p.records(actor, "cohort").filter(pk=number(parts[0])).first()
        if not cohort:
            return Expansion("Unknown cohort")
        enrolments = m.Enrollment.objects.filter(cohort=cohort, member__in=members(actor)).select_related("member__identity__user", "track")
        label = f"{cohort.version.program.name} · {cohort.title}"
        detail = "All members"
        if len(parts) == 3 and parts[1] == "track":
            track = m.Track.objects.filter(pk=number(parts[2]), version=cohort.version).first()
            enrolments = enrolments.filter(track=track) if track else enrolments.none()
            detail = f"On the {track.name} track" if track else "Unknown track"
        elif len(parts) == 2 and parts[1] == "pending":
            waiting = p.records(actor, "task").filter(cohort=cohort, status__in=m.Task.ACCEPTS_WORK)
            enrolments = enrolments.filter(member__identity_id__in=waiting.values("assignee__identity_id"))
            detail = "Members with unfinished work"
        people = []
        for enrolment in enrolments:
            person = from_identity(enrolment.member.identity)
            person.reached("cohort", cohort.pk)
            people.append(person)
        return Expansion(label, detail, people, "cohort", cohort.pk)
    if kind == "task":
        parts = rest.split(":")
        state = parts[1] if len(parts) > 1 and parts[1] in TASK_STATES else "all"
        groups = task_groups(actor, pk=number(parts[0]))
        if not groups:
            return Expansion("Unknown task")
        base = p.records(actor, "task").get(pk=number(parts[0]))
        rows = p.records(actor, "task").filter(title=base.title, cohort_id=base.cohort_id, project_id=base.project_id).exclude(
            status__in=(m.Task.Status.DRAFT, m.Task.Status.CANCELLED, m.Task.Status.ARCHIVED))
        rows = {
            "pending": rows.filter(status__in=m.Task.ACCEPTS_WORK),
            "submitted": rows.filter(status__in=(m.Task.Status.SUBMITTED, m.Task.Status.REVIEW)),
            "overdue": rows.filter(status__in=m.Task.ACCEPTS_WORK, due__lt=timezone.now()),
            "done": rows.filter(m.Task.COMPLETED),
            "all": rows,
        }[state]
        people = []
        for task in rows.select_related("assignee__identity__user"):
            person = from_identity(task.assignee.identity)
            person.reached("task", task.pk)
            if task.cohort_id:
                person.reached("cohort", task.cohort_id)
            if task.project_id:
                person.reached("project", task.project_id)
            people.append(person)
        where = groups[0]["where"]
        return Expansion(base.title, f"{where + ' members' if where else 'People'} who {TASK_STATES[state]}", people, "task", base.pk)
    if kind == "project":
        project = p.records(actor, "project").filter(pk=number(rest)).first()
        if not project:
            return Expansion("Unknown project")
        roles = [project.lead, project.mentor, *(item.participant for item in project.roster.filter(ended__isnull=True).select_related("participant__identity__user"))]
        people = []
        for role in filter(None, roles):
            person = from_identity(role.identity)
            person.reached("project", project.pk)
            people.append(person)
        return Expansion(project.title, "Project team", people, "project", project.pk)
    if kind == "meeting":
        parts = rest.split(":")
        meeting = p.records(actor, "meeting").filter(pk=number(parts[0])).first()
        if not meeting:
            return Expansion("Unknown meeting")
        response = parts[1] if len(parts) > 1 and parts[1] in RESPONSES else ""
        registrations = meeting.registrations.filter(participant__active=True).select_related("participant__identity__user")
        if response:
            registrations = registrations.filter(response=response)
        roles = [r.participant for r in registrations]
        if meeting.audience == m.Meeting.Audience.SCOPE and not response:
            roles += list(p.actors(actor).filter(identity__development_only=False))
        people = []
        for role in roles:
            person = from_identity(role.identity)
            person.reached("meeting", meeting.pk)
            people.append(person)
        return Expansion(meeting.title, (f"Invited, {RESPONSES[response][:1].lower()}{RESPONSES[response][1:]}" if response else "Invited people"), people, "meeting", meeting.pk)
    if kind == "publication":
        item = p.records(actor, "publication").filter(pk=number(rest)).first()
        if not item:
            return Expansion("Unknown announcement")
        roles = RoleAssignment.objects.filter(active=True, identity__user__is_active=True, scope=item.scope, identity__development_only=False)
        if item.audience != "all":
            roles = roles.filter(role=item.audience)
        people = []
        for role in roles.select_related("identity__user"):
            person = from_identity(role.identity)
            person.reached("announcement", item.pk)
            people.append(person)
        audience = str(dict(m.Publication._meta.get_field("audience").choices).get(item.audience, ""))
        return Expansion(item.title, f"Announcement audience: {audience[:1].lower()}{audience[1:]}", people, "announcement", item.pk)
    if kind == "applications":
        if not p.reviews_applications(actor):
            return Expansion("Applicants", "You do not review applications")
        status = next((s for s in STATUSES if slugify(s) == rest), None)
        rows = PortalApplication.objects.all() if rest == "all" else PortalApplication.objects.filter(status=status) if status else PortalApplication.objects.none()
        people = []
        for application in rows.only("pk", "email", "full_name"):
            name = application.full_name.strip()
            person = Person(email=application.email.lower(), name=name, first=name.split()[0] if name else "", last=" ".join(name.split()[1:]))
            person.reached("application", application.pk)
            people.append(person)
        return Expansion(f"Applicants: {status or 'all'}", "Applications by status", people, "application")
    if kind == "audience":
        found = contacts(actor, rest)
        if not found:
            return Expansion("Unknown audience")
        label, detail, rows = found
        return Expansion(label, detail, (from_contact(c) for c in rows.only("pk", "name", "email")[:MAX_PEOPLE]), "audience")
    return Expansion("Unknown group")


class Audience:
    """The final list for To, Cc and Bcc together: unique people, what was left out, and anything that needs a look."""

    def __init__(self, actor, fields, exclude=()):
        self.actor = actor
        self.fields = {name: [str(token)[:400] for token in (fields.get(name) or [])][:200] for name in ("to", "cc", "bcc")}
        self.exclude = {str(address).lower() for address in exclude}
        self.people = {}  # email: Person, in the order they were added
        self.where = {}  # email: the field (to, cc or bcc) they are in
        self.groups = []
        self.invalid = []
        self.duplicates = 0
        self.excluded = 0
        self.resolve()

    def resolve(self):
        contacts = {}
        for name in ("to", "cc", "bcc"):
            for token in dict.fromkeys(self.fields[name]):
                group = expand(self.actor, token)
                if group.kind == "address" and not group.people:
                    self.invalid.append(token.partition(":")[2])
                counted = 0
                for person in group.people:
                    if len(self.people) >= MAX_PEOPLE:
                        break
                    if person.email in self.exclude:
                        self.excluded += 1
                        continue
                    counted += 1
                    known = self.people.get(person.email)
                    if known:
                        self.duplicates += 1
                        for category, ids in person.via.items():
                            for pk in ids:
                                known.reached(category, pk)
                        known.sources.append(token)
                        known.name = known.name or person.name
                        continue
                    person.sources.append(token)
                    self.people[person.email] = person
                    self.where[person.email] = name
                    if not person.identity_id:
                        contacts[person.email] = person
                self.groups.append({"token": token, "field": name, "label": group.label, "detail": group.detail, "count": len(group.people),
                                    "kind": group.kind, "category": group.category, "record": group.record})
        if contacts:
            # Typed addresses of people DigiNorth knows get their names, so fields like {{first_name}} still work.
            for identity in EmailIdentity.objects.filter(email__in=list(contacts), user__is_active=True).select_related("user"):
                if people_in_scope(self.actor).filter(pk=identity.pk).exists():
                    known = from_identity(identity)
                    person = contacts[identity.email.lower()]
                    person.identity_id, person.first, person.last, person.name = known.identity_id, known.first, known.last, person.name or known.name
            for contact in MailContact.objects.filter(email__in=[e for e, person in contacts.items() if not person.name]):
                contacts[contact.email.lower()].name = contact.name

    @property
    def has_groups(self):
        return any(group["kind"] == "group" for group in self.groups)

    def total(self):
        return len(self.people)

    def addresses(self, name):
        return [email for email, where in self.where.items() if where == name]

    def summary(self, limit=0):
        return {"total": self.total(), "duplicates": self.duplicates, "excluded": self.excluded, "invalid": self.invalid,
                "groups": self.groups, "has_groups": self.has_groups,
                "people": [{"email": person.email, "name": person.name, "field": self.where[person.email]}
                           for person in list(self.people.values())[:limit]] if limit else []}


def members_of(actor, token, exclude=(), limit=500):
    """The people in one group, to look through and leave some out."""
    exclude = {address.lower() for address in exclude}
    group = expand(actor, token)
    seen, rows = set(), []
    for person in group.people:
        if person.email in seen:
            continue
        seen.add(person.email)
        rows.append({"email": person.email, "name": person.name, "excluded": person.email in exclude})
    rows.sort(key=lambda row: (row["name"] or row["email"]).lower())
    return {"label": group.label, "detail": group.detail, "count": len(rows), "people": rows[:limit]}


def option(token, label, detail, count, icon="users-round"):
    return {"token": token, "label": label, "detail": detail, "count": count, "icon": icon}


def search(actor, q, limit=8):
    """People and groups matching what the sender typed, for the To, Cc and Bcc boxes."""
    q = (q or "").strip()[:100]
    groups, found = [], []
    words = q.lower()
    if not q:
        return {"groups": [], "people": []}
    fixed = [("all", "All members", "Every active member"), *((f"members:{k}", v, "Members by status") for k, v in MEMBER_STATES.items() if k != "active"),
             *((f"staff:{k}" if k else "staff", v, "Staff") for k, v in STAFF.items())]
    for token, label, detail in fixed:
        if words in label.lower() or words in detail.lower():
            groups.append(option(token, label, detail, len(expand(actor, token).people), "users"))
    for program in ProgramReference.objects.filter(scope=actor.scope, name__icontains=q)[:4]:
        groups.append(option(f"program:{program.pk}", program.name, "Programme members", members(actor, MembershipStatus.ACTIVE).filter(program=program).count(), "graduation-cap"))
    cohorts = p.records(actor, "cohort").filter(Q(title__icontains=q) | Q(version__program__name__icontains=q)).annotate(size=Count("enrollments", distinct=True)).order_by("-starts")[:4]
    for cohort in cohorts:
        groups.append(option(f"cohort:{cohort.pk}", f"{cohort.version.program.name} · {cohort.title}", "All members", cohort.size, "graduation-cap"))
        pending = len(expand(actor, f"cohort:{cohort.pk}:pending").people)
        if pending:
            groups.append(option(f"cohort:{cohort.pk}:pending", f"{cohort.title}: unfinished work", "Members with tasks still to submit", pending, "clipboard-list"))
    for group in task_groups(actor, q)[:4]:
        where = group["where"]
        if group["pending"]:
            groups.append(option(f"task:{group['id']}:pending", group["label"], f"{where + ' members' if where else 'People'} who still need to submit", group["pending"], "clipboard-list"))
        groups.append(option(f"task:{group['id']}:all", group["label"], f"Everyone given this task{' in ' + where if where else ''}", group["total"], "clipboard-list"))
    for project in p.records(actor, "project").filter(title__icontains=q)[:3]:
        groups.append(option(f"project:{project.pk}", project.title, "Project team", len(expand(actor, f"project:{project.pk}").people), "rocket"))
    for meeting in p.records(actor, "meeting").filter(title__icontains=q).order_by("-starts")[:3]:
        groups.append(option(f"meeting:{meeting.pk}", meeting.title, "Invited people", len(expand(actor, f"meeting:{meeting.pk}").people), "calendar-days"))
    for item in p.records(actor, "publication").filter(title__icontains=q, archived=False)[:3]:
        groups.append(option(f"publication:{item.pk}", item.title, "Announcement audience", len(expand(actor, f"publication:{item.pk}").people), "megaphone"))
    if p.reviews_applications(actor):
        for status in STATUSES:
            if words in status.lower() or words in "applicants applications":
                groups.append(option(f"applications:{slugify(status)}", f"Applicants: {status}", "Applications by status",
                                     PortalApplication.objects.filter(status=status).count(), "file-text"))
    if words in "audience contacts directory":
        groups.append(option("audience:all", "All contacts", "Everyone in the Audience directory", len(expand(actor, "audience:all").people), "contact"))
    for first, source, total in sources():
        if words in source.lower():
            groups.append(option(f"audience:source:{first}", f"Contacts from {source}", "Audience by source",
                                 len(expand(actor, f"audience:source:{first}").people), "contact"))
    for saved in SavedMailAudience.objects.filter(name__icontains=q).order_by("-created")[:3]:
        groups.append(option(f"audience:saved:{saved.pk}", saved.name, "Saved audience", len(expand(actor, f"audience:saved:{saved.pk}").people), "contact"))
    people = people_in_scope(actor).filter(Q(email__icontains=q) | Q(user__first_name__icontains=q) | Q(user__last_name__icontains=q)).select_related("user")[:limit]
    for identity in people:
        found.append({"token": f"p:{identity.pk}", "label": identity.user.get_full_name() or identity.email, "detail": identity.email, "icon": "user-round"})
    known = {row["detail"].lower() for row in found}
    for contact in MailContact.objects.filter(Q(name__icontains=q) | Q(email__icontains=q))[:4]:
        if contact.email.lower() not in known:
            found.append({"token": f"e:{contact.email.lower()}", "label": contact.name, "detail": contact.email, "icon": "contact"})
    return {"groups": groups[:limit + 4], "people": found[:limit]}


def browse(actor, parent=""):
    """Every group, a level at a time, for Browse all groups."""
    if not parent:
        rows = [option("all", "All members", "Every active member", members(actor, MembershipStatus.ACTIVE).count(), "users"),
                {**option("", "Members by status", "Active, on hold or inactive", None, "users"), "open": "members"},
                {**option("", "Staff and management", "Management and ambassadors", None, "shield-check"), "open": "staff"},
                {**option("", "Programmes and cohorts", "Cohorts, tracks and unfinished work", None, "graduation-cap"), "open": "programs"},
                {**option("", "Tasks", "People given a task, by progress", None, "clipboard-list"), "open": "tasks"},
                {**option("", "Projects", "Project teams", None, "rocket"), "open": "projects"},
                {**option("", "Meetings", "People invited to a meeting", None, "calendar-days"), "open": "meetings"},
                {**option("", "Announcements", "The audience of an announcement", None, "megaphone"), "open": "announcements"},
                {**option("", "Audience", "Contacts in the Audience directory, with or without an account", None, "contact"), "open": "audience"}]
        if p.reviews_applications(actor):
            rows.append({**option("", "Applicants", "Applications by status", None, "file-text"), "open": "applications"})
        return rows
    if parent == "members":
        counts = dict(members(actor).order_by().values_list("status").annotate(total=Count("pk")))
        return [option(f"members:{k}", v, "", counts.get(k, 0)) for k, v in MEMBER_STATES.items()]
    if parent == "staff":
        return [option(f"staff:{k}" if k else "staff", v, "", staff(actor, k).values("identity").distinct().count(), "shield-check") for k, v in STAFF.items()]
    if parent == "programs":
        rows = []
        for program in ProgramReference.objects.filter(scope=actor.scope).order_by("name"):
            rows.append({**option(f"program:{program.pk}", program.name, "Programme members", members(actor, MembershipStatus.ACTIVE).filter(program=program).count(), "graduation-cap"),
                         "open": f"program:{program.pk}"})
        return rows
    if parent.startswith("program:"):
        rows = []
        cohorts = p.records(actor, "cohort").filter(version__program_id=number(parent.partition(":")[2])).annotate(size=Count("enrollments", distinct=True)).order_by("-starts")
        for cohort in cohorts:
            rows.append({**option(f"cohort:{cohort.pk}", cohort.title, f"{cohort.get_status_display()} cohort", cohort.size, "graduation-cap"), "open": f"cohort:{cohort.pk}"})
        return rows
    if parent.startswith("cohort:"):
        cohort = p.records(actor, "cohort").filter(pk=number(parent.partition(":")[2])).first()
        if not cohort:
            return []
        rows = [option(f"cohort:{cohort.pk}", "All members", cohort.title, len(expand(actor, f"cohort:{cohort.pk}").people)),
                option(f"cohort:{cohort.pk}:pending", "Members with unfinished work", cohort.title, len(expand(actor, f"cohort:{cohort.pk}:pending").people), "clipboard-list")]
        for track in m.Track.objects.filter(version=cohort.version).order_by("name"):
            rows.append(option(f"cohort:{cohort.pk}:track:{track.pk}", f"{track.name} track", cohort.title, len(expand(actor, f"cohort:{cohort.pk}:track:{track.pk}").people), "compass"))
        tasks =p.records(actor, "task").filter(cohort=cohort).order_by().values("title").distinct()
        for title in list(tasks)[:20]:
            first = p.records(actor, "task").filter(cohort=cohort, title=title["title"]).order_by("pk").first()
            rows.append({**option("", title["title"], "Task", None, "clipboard-list"), "open": f"task:{first.pk}"})
        return rows
    if parent == "tasks":
        return [{**option("", group["label"], group["detail"], None, "clipboard-list"), "open": f"task:{group['id']}"} for group in task_groups(actor)]
    if parent.startswith("task:"):
        pk = number(parent.partition(":")[2])
        group = task_groups(actor, pk=pk)
        if not group:
            return []
        return [option(f"task:{pk}:{state}", f"People who {words}", group[0]["label"], len(expand(actor, f"task:{pk}:{state}").people), "clipboard-list")
                for state, words in TASK_STATES.items()]
    if parent == "projects":
        return [option(f"project:{r.pk}", r.title, "Project team", len(expand(actor, f"project:{r.pk}").people), "rocket")
                for r in p.records(actor, "project").order_by("-created")[:40]]
    if parent == "meetings":
        return [{**option(f"meeting:{r.pk}", r.title, f"{timezone.localtime(r.starts):%a %d %b %Y}", len(expand(actor, f"meeting:{r.pk}").people), "calendar-days"),
                 "open": f"meeting:{r.pk}"} for r in p.records(actor, "meeting").order_by("-starts")[:40]]
    if parent.startswith("meeting:"):
        pk = number(parent.partition(":")[2])
        return [option(f"meeting:{pk}:{key}", label, "Invited people", len(expand(actor, f"meeting:{pk}:{key}").people), "calendar-days")
                for key, label in RESPONSES.items()]
    if parent == "announcements":
        return [option(f"publication:{r.pk}", r.title, r.get_kind_display(), len(expand(actor, f"publication:{r.pk}").people), "megaphone")
                for r in p.records(actor, "publication").filter(archived=False).order_by("-created")[:40]]
    if parent == "audience":
        from .audience_crm import STAGES
        rows = [option("audience:all", "All contacts", "Everyone in the Audience directory", len(expand(actor, "audience:all").people), "contact")]
        rows += [option(f"audience:stage:{key}", label, "Audience by stage", len(expand(actor, f"audience:stage:{key}").people), "contact")
                 for key, (label, _) in STAGES.items()]
        if ContactAcquisition.objects.exists():
            rows.append({**option("", "By source", "Where the contacts came from", None, "folder"), "open": "audience:sources"})
        if SavedMailAudience.objects.exists():
            rows.append({**option("", "Saved audiences", "Lists saved from campaign results", None, "folder"), "open": "audience:saved"})
        return rows
    if parent == "audience:sources":
        return [option(f"audience:source:{first}", source, "Audience by source", len(expand(actor, f"audience:source:{first}").people), "contact")
                for first, source, total in sources()]
    if parent == "audience:saved":
        return [option(f"audience:saved:{saved.pk}", saved.name, f"Saved audience · {saved.source_label}"[:120],
                       len(expand(actor, f"audience:saved:{saved.pk}").people), "contact")
                for saved in SavedMailAudience.objects.order_by("-created")[:40]]
    if parent == "applications" and p.reviews_applications(actor):
        counts = dict(PortalApplication.objects.order_by().values_list("status").annotate(total=Count("pk")))
        return [option("applications:all", "All applicants", "", sum(counts.values()), "file-text")] + [
            option(f"applications:{slugify(s)}", s, "Applicants", counts.get(s, 0), "file-text") for s in STATUSES]
    return []
