"""Smart fields: details from DigiNorth that fill themselves in, separately for every person who receives a message.

A field sits in the subject or the message as {{first_name}}, or in Compose as a labelled chip. Personal fields
(the person, their application, their task, their cohort) are worked out for each recipient from their own records.
Record fields (a meeting, a project, an announcement) come from the record the sender picked, or from the group
the person was chosen through. Nothing outside this list can be inserted, and every record is looked up through
the same access rules as the rest of DigiNorth.
"""
import re
from collections import defaultdict
from html import escape

from django.conf import settings
from django.db.models import Count, Max, Min, Q
from django.utils import timezone

from config.people.models import Membership, PortalApplication

from . import models as m
from . import policies as p

# Category, its label, whether it is worked out for each person, and its fields: name, label, kind.
CATEGORIES = [
    ("person", "Recipient", True, [("first_name", "First name", "text"), ("last_name", "Last name", "text"), ("full_name", "Full name", "text"),
                                   ("email", "Email address", "text"), ("member_id", "Member ID", "text")]),
    ("task", "Task", True, [("task_title", "Task title", "text"), ("due_date", "Due date", "text"), ("task_link", "Task link", "url"),
                            ("task_status", "Task status", "text")]),
    ("cohort", "Cohort", True, [("cohort_name", "Cohort name", "text"), ("track_name", "Track name", "text"), ("program_name", "Programme", "text"),
                                ("cohort_start", "Cohort start date", "text"), ("cohort_end", "Cohort end date", "text")]),
    ("project", "Project", False, [("project_name", "Project name", "text"), ("project_lead", "Project lead", "text"),
                                   ("project_stage", "Project stage", "text"), ("project_link", "Project link", "url")]),
    ("meeting", "Meeting", False, [("meeting_title", "Meeting title", "text"), ("meeting_date", "Meeting date", "text"), ("meeting_time", "Meeting time", "text"),
                                   ("meeting_venue", "Venue", "text"), ("meeting_link", "Join link", "url")]),
    ("announcement", "Announcement", False, [("announcement_title", "Announcement title", "text"), ("announcement_summary", "Summary", "text"),
                                             ("announcement_link", "Read more link", "url")]),
    ("application", "Application", True, [("application_id", "Application reference", "text"), ("application_status", "Application status", "text"),
                                          ("application_next_step", "Next step", "text")]),
]
FIELDS = {name: (category, label, kind) for category, _, _, fields in CATEGORIES for name, label, kind in fields}
LABELS = {name: label for name, (_, label, _) in FIELDS.items()}
CATEGORY_LABELS = {category: label for category, label, _, _ in CATEGORIES}
PICKABLE = ("task", "cohort", "project", "meeting", "announcement")
POLICY_KIND = {"task": "task", "cohort": "cohort", "project": "project", "meeting": "meeting", "announcement": "publication"}

CHIP = re.compile(r'<span class="dn-field" data-field="([a-z_]+)">[^<]*</span>')
TOKEN = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")
HREF_TOKEN = re.compile(r'(href|src)="\{\{([a-z_]+)\}\}"')
NEXT_STEPS = {
    "Submitted": "We have your application and will review it soon.",
    "Under Review": "Your application is being reviewed. We will write when there is a decision.",
    "More Information Required": "Please reply to this email with the information we asked for.",
    "Shortlisted": "You are on the shortlist. Watch your email for the next stage.",
    "Invited": "Accept your invitation to create your DigiNorth account.",
    "Onboarded": "Sign in to DigiNorth to get started.",
    "Waitlisted": "You are on the waiting list. We will write if a place opens.",
    "Declined": "Thank you for applying. You are welcome to apply again.",
}


def catalogue():
    """The fields Compose offers, grouped as the sender sees them."""
    return [{"category": category, "label": label, "personal": personal, "pickable": category in PICKABLE,
             "fields": [{"name": name, "label": text, "kind": kind} for name, text, kind in fields]}
            for category, label, personal, fields in CATEGORIES]


def used(*texts):
    """Every field named in these texts, as a chip or as {{name}}."""
    found = set()
    for text in texts:
        found.update(CHIP.findall(text or ""))
        found.update(TOKEN.findall(text or ""))
    return found


def unknown(names):
    return sorted(name for name in names if name not in FIELDS)


def origin():
    return settings.PUBLIC_BASE_URL.rstrip("/")


def link(kind, pk):
    return f"{origin()}/record/{kind}/{pk}/"


def clock(moment):
    return f"{moment.hour % 12 or 12}{f':{moment:%M}' if moment.minute else ''} {'am' if moment.hour < 12 else 'pm'}"


def zone_name(moment):
    name = moment.strftime("%Z")
    return "" if name.startswith(("+", "-")) else f" {name}"


def day(moment, weekday=False):
    today = timezone.localdate()
    text = f"{moment.day} {moment:%B}" + (f" {moment.year}" if moment.year != today.year else "")
    return f"{moment:%A} {text}" if weekday else text


def due_text(value):
    """5 pm WAT on 15 January."""
    if not value:
        return ""
    moment = timezone.localtime(value)
    return f"{clock(moment)}{zone_name(moment)} on {day(moment)}"


def in_zone(value, name):
    try:
        from zoneinfo import ZoneInfo
        return timezone.localtime(value, ZoneInfo(name))
    except Exception:
        return timezone.localtime(value)


def person_name(user):
    return user.get_full_name() if user else ""


# Records the sender can pick: what each looks like in a list.
def task_groups(actor, q="", pk=None):
    """Tasks given to many people at once are one record: the same title, for the same cohort or project."""
    rows = p.records(actor, "task").exclude(status__in=(m.Task.Status.DRAFT, m.Task.Status.CANCELLED, m.Task.Status.ARCHIVED))
    if pk:
        base = rows.filter(pk=pk).first()
        if not base:
            return []
        rows = rows.filter(title=base.title, cohort_id=base.cohort_id, project_id=base.project_id)
    elif q:
        rows = rows.filter(title__icontains=q)
    groups = (rows.order_by().values("title", "cohort_id", "project_id")
              .annotate(first=Min("pk"), total=Count("pk"), due=Max("due"),
                        pending=Count("pk", filter=Q(status__in=m.Task.ACCEPTS_WORK)),
                        submitted=Count("pk", filter=Q(status__in=(m.Task.Status.SUBMITTED, m.Task.Status.REVIEW))))
              .order_by("-due", "title")[:12])
    groups = list(groups)
    cohorts = dict(m.Cohort.objects.filter(pk__in=[g["cohort_id"] for g in groups if g["cohort_id"]]).values_list("pk", "title"))
    projects = dict(m.Project.objects.filter(pk__in=[g["project_id"] for g in groups if g["project_id"]]).values_list("pk", "title"))
    result = []
    for group in groups:
        where = cohorts.get(group["cohort_id"]) or projects.get(group["project_id"]) or ""
        facts = [where, f"{group['total']} assigned", f"{group['pending']} pending" if group["pending"] else "",
                 f"due {day(timezone.localtime(group['due']))}" if group["due"] else ""]
        result.append({"id": group["first"], "label": group["title"], "detail": " · ".join(f for f in facts if f),
                       "where": where, "total": group["total"], "pending": group["pending"], "submitted": group["submitted"]})
    return result


def find_records(actor, category, q="", pk=None):
    """Records of one kind that this sender may use, matching what they typed."""
    q = (q or "").strip()[:100]
    if category == "task":
        return task_groups(actor, q, pk)
    rows = p.records(actor, POLICY_KIND[category])
    if pk:
        rows = rows.filter(pk=pk)
    if category == "cohort":
        rows = rows.filter(Q(title__icontains=q) | Q(version__program__name__icontains=q)) if q else rows
        rows = rows.annotate(size=Count("enrollments", distinct=True)).order_by("-starts")[:12]
        return [{"id": c.pk, "label": f"{c.version.program.name} · {c.title}", "detail": f"{c.size} enrolled · {c.get_status_display()} · starts {day(c.starts)}"}
                for c in rows]
    if category == "project":
        rows = rows.filter(title__icontains=q) if q else rows
        return [{"id": r.pk, "label": r.title, "detail": f"{r.stage.name} · lead {person_name(r.lead.identity.user) or r.lead.identity.email}"}
                for r in rows.order_by("-created")[:12]]
    if category == "meeting":
        rows = rows.filter(title__icontains=q) if q else rows
        rows = rows.exclude(status__in=(m.Meeting.Status.ARCHIVED,)).order_by("-starts")[:12]
        return [{"id": r.pk, "label": r.title, "detail": " · ".join(filter(None, (f"{day(in_zone(r.starts, r.timezone_name), True)}, {clock(in_zone(r.starts, r.timezone_name))}",
                                                                              r.location or r.get_format_display())))} for r in rows]
    if category == "announcement":
        rows = rows.filter(title__icontains=q) if q else rows
        return [{"id": r.pk, "label": r.title, "detail": " · ".join(filter(None, (r.get_kind_display(), f"published {day(timezone.localtime(r.published))}" if r.published else "not published")))}
                for r in rows.filter(archived=False).order_by("-created")[:12]]
    return []


def tidy_name(name):
    """A name as people expect to see it: words typed all in small or all in capital letters get a capital first letter
    ("divine" and "MUDI" become "Divine" and "Mudi"). Names with their own mix of capitals are left as typed."""
    return " ".join(word.capitalize() if word.islower() or word.isupper() else word for word in (name or "").split())


class Resolver:
    """Works out every field for every person, loading what it needs once for the whole list."""

    def __init__(self, actor, compose):
        self.actor = actor
        compose = compose if isinstance(compose, dict) else {}
        self.fallbacks = {k: str(v)[:300] for k, v in (compose.get("fallbacks") or {}).items() if k in FIELDS and str(v).strip()}
        chosen = compose.get("records") or {}
        self.chosen = {}
        for category in PICKABLE:
            try:
                pk = int(chosen.get(category) or 0)
            except (TypeError, ValueError):
                pk = 0
            if pk and (category == "task" or p.records(actor, POLICY_KIND[category]).filter(pk=pk).exists()):
                self.chosen[category] = pk
        self.cache = {}

    # Loading in bulk
    def prepare(self, people, needed):
        categories = {FIELDS[name][0] for name in needed if name in FIELDS}
        identities = [person.identity_id for person in people if person.identity_id]
        if "task" in categories:
            via = {pk for person in people for pk in person.via.get("task", ())}
            tasks = p.records(self.actor, "task").filter(pk__in=via) if via else m.Task.objects.none()
            self.cache["tasks"] = {t.pk: t for t in tasks.select_related("assignee__identity")}
            self.cache["task_mine"] = defaultdict(list)
            if self.chosen.get("task"):
                base = p.records(self.actor, "task").filter(pk=self.chosen["task"]).first()
                if base:
                    group = p.records(self.actor, "task").filter(title=base.title, cohort_id=base.cohort_id, project_id=base.project_id,
                                                                 assignee__identity_id__in=identities).exclude(
                        status__in=(m.Task.Status.DRAFT, m.Task.Status.CANCELLED, m.Task.Status.ARCHIVED)).select_related("assignee__identity")
                    for task in group:
                        self.cache["tasks"][task.pk] = task
                        self.cache["task_mine"][task.assignee.identity_id].append(task.pk)
        if "cohort" in categories:
            allowed = p.records(self.actor, "cohort")
            via = {pk for person in people for pk in person.via.get("cohort", ())} | ({self.chosen["cohort"]} if "cohort" in self.chosen else set())
            self.cache["cohorts"] = {c.pk: c for c in allowed.filter(pk__in=via)}
            enrolments = m.Enrollment.objects.filter(cohort__in=allowed, member__identity_id__in=identities).select_related("cohort__version__program", "track")
            self.cache["enrolments"] = defaultdict(list)
            for item in enrolments:
                self.cache["enrolments"][item.member.identity_id].append(item)
                self.cache["cohorts"].setdefault(item.cohort_id, item.cohort)
        if "project" in categories:
            via = {pk for person in people for pk in person.via.get("project", ())} | ({self.chosen["project"]} if "project" in self.chosen else set())
            self.cache["projects"] = {r.pk: r for r in p.records(self.actor, "project").filter(pk__in=via)}
        if "meeting" in categories:
            via = {pk for person in people for pk in person.via.get("meeting", ())} | ({self.chosen["meeting"]} if "meeting" in self.chosen else set())
            self.cache["meetings"] = {r.pk: r for r in p.records(self.actor, "meeting").filter(pk__in=via)}
        if "announcement" in categories:
            via = {pk for person in people for pk in person.via.get("announcement", ())} | ({self.chosen["announcement"]} if "announcement" in self.chosen else set())
            self.cache["announcements"] = {r.pk: r for r in p.records(self.actor, "publication").filter(pk__in=via)}
        if "application" in categories:
            allowed = p.reviews_applications(self.actor)
            emails = [person.email for person in people]
            rows = PortalApplication.objects.filter(email__in=emails) if allowed else PortalApplication.objects.none()
            self.cache["applications"] = {a.email.lower(): a for a in rows}
            via = {pk for person in people for pk in person.via.get("application", ())}
            self.cache["application_ids"] = {a.pk: a for a in (PortalApplication.objects.filter(pk__in=via) if allowed and via else [])}
        if "person" in categories:
            self.cache["members"] = {mb.identity_id: mb for mb in Membership.objects.filter(identity_id__in=identities, scope=self.actor.scope)}

    def one(self, person, category, key, choices):
        """The single record for this person: the group they came through, else the sender's choice. Two candidates is a question."""
        ids = [pk for pk in person.via.get(category, ()) if pk in choices]
        if not ids and category in self.chosen and self.chosen[category] in choices:
            ids = [self.chosen[category]]
        ids = list(dict.fromkeys(ids))
        if len(ids) > 1:
            return None, "ambiguous"
        return (choices[ids[0]], "") if ids else (None, "missing")

    def values(self, person, needed):
        """Every needed field for one person, and the ones that could not be worked out: missing, or more than one match."""
        values, problems = {}, {}
        found = {}

        def record(category):
            if category in found:
                return found[category]
            result = (None, "missing")
            if category == "task":
                tasks = self.cache.get("tasks", {})
                mine = [pk for pk in person.via.get("task", ()) if pk in tasks] or self.cache.get("task_mine", {}).get(person.identity_id, [])
                mine = list(dict.fromkeys(mine))
                result = (tasks[mine[0]], "") if len(mine) == 1 else (None, "ambiguous" if mine else "missing")
            elif category == "cohort":
                cohorts = self.cache.get("cohorts", {})
                result = self.one(person, "cohort", "cohorts", cohorts)
                if result[1] == "missing":
                    mine = self.cache.get("enrolments", {}).get(person.identity_id, [])
                    active = [e for e in mine if e.cohort.status == "active"] or mine
                    result = (active[0].cohort, "") if len(active) == 1 else (None, "ambiguous" if active else "missing")
            elif category in ("project", "meeting", "announcement"):
                result = self.one(person, category, category, self.cache.get(category + "s", {}))
            elif category == "application":
                ids = self.cache.get("application_ids", {})
                via = [ids[pk] for pk in person.via.get("application", ()) if pk in ids]
                application = via[0] if via else self.cache.get("applications", {}).get(person.email.lower())
                result = (application, "") if application else (None, "missing")
            found[category] = result
            return result

        for name in needed:
            if name not in FIELDS:
                continue
            category = FIELDS[name][0]
            value, problem = "", ""
            if category == "person":
                value = self.person_value(person, name)
            else:
                item, problem = record(category)
                if item is not None:
                    value = self.record_value(person, category, item, name)
            if not value and name in self.fallbacks:
                value, problem = self.fallbacks[name], ""
            if not value:
                problems[name] = problem or "missing"
            values[name] = value
        return values, problems

    def person_value(self, person, name):
        if name == "email":
            return person.email
        if name == "first_name":
            return tidy_name(person.first or (person.name.split()[0] if person.name else ""))
        if name == "last_name":
            return tidy_name(person.last or (" ".join(person.name.split()[1:]) if person.name else ""))
        if name == "full_name":
            return tidy_name(person.name)
        if name == "member_id":
            member = self.cache.get("members", {}).get(person.identity_id)
            return member.reference if member else ""
        return ""

    def record_value(self, person, category, item, name):
        if category == "task":
            return {"task_title": item.title, "due_date": due_text(item.due), "task_link": link("task", item.pk),
                    "task_status": item.get_status_display()}[name]
        if category == "cohort":
            track = ""
            for enrolment in self.cache.get("enrolments", {}).get(person.identity_id, []):
                if enrolment.cohort_id == item.pk and enrolment.track:
                    track = enrolment.track.name
            return {"cohort_name": item.title, "track_name": track, "program_name": item.version.program.name,
                    "cohort_start": day(item.starts), "cohort_end": day(item.ends)}[name]
        if category == "project":
            return {"project_name": item.title, "project_lead": person_name(item.lead.identity.user) or item.lead.identity.email,
                    "project_stage": item.stage.name, "project_link": item.demo_url or link("project", item.pk)}[name]
        if category == "meeting":
            starts, ends = in_zone(item.starts, item.timezone_name), in_zone(item.ends, item.timezone_name)
            return {"meeting_title": item.title, "meeting_date": day(starts, True),
                    "meeting_time": f"{clock(starts)} to {clock(ends)}{zone_name(starts)}",
                    "meeting_venue": item.location or ("Online" if item.format == m.Meeting.Format.VIRTUAL else ""),
                    "meeting_link": item.online_url or link("meeting", item.pk)}[name]
        if category == "announcement":
            words = " ".join(item.body.split())
            return {"announcement_title": item.title, "announcement_summary": words[:220] + ("…" if len(words) > 220 else ""),
                    "announcement_link": item.external_url or link("publication", item.pk)}[name]
        if category == "application":
            return {"application_id": f"DN-APP-{str(item.reference)[:8].upper()}", "application_status": item.status,
                    "application_next_step": NEXT_STEPS.get(item.status, "")}[name]
        return ""


def is_url(value):
    return value.startswith(("https://", "http://", "mailto:"))


def fill_html(html, values):
    """The message with every chip and {{name}} replaced by this person's own details."""
    def chip(match):
        return escape(values.get(match.group(1), ""), quote=False)

    def address(match):
        value = values.get(match.group(2), "")
        return f'{match.group(1)}="{escape(value, quote=True) if is_url(value) else "#"}"'
    html = CHIP.sub(chip, html or "")
    html = HREF_TOKEN.sub(address, html)
    return TOKEN.sub(lambda match: escape(values.get(match.group(1), match.group(0)), quote=True), html)


def fill_text(text, values):
    return TOKEN.sub(lambda match: values.get(match.group(1), match.group(0)), text or "")


def subject_tokens(subject):
    """The subject as stored: chips written in Compose become {{name}}."""
    return CHIP.sub(lambda match: "{{%s}}" % match.group(1), subject or "")
