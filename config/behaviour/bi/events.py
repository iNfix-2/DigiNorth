"""Member activity, as events and sessions, from the records DigiNorth already keeps.

An event is one thing a member did at one moment: a page they opened (engage.Visit, recorded by engage.js while the page
is in front) or an action that saved a record (a post, a reply, a cheer, a meeting response, an answer, a first saved
draft, handed-in work, a request to join a team). Nothing is inferred: a member with no record did nothing we observed.

Rules (metric version BI-1):
- Only eligible members (behaviour.populations.member_ids) at the cutoff; staff, practice and test accounts never count.
- Visible actions are the design's definition: a post, a reply (a comment, or an answer to a starter question), a cheer
  or a meeting response. Private drafts, page views, handed-in work and join requests are shown but are not visible.
- A tracking retry (the same member, page and second twice) is one visit.
- Sessions: a member's events in time order; a gap of more than 30 minutes after the end of the previous event starts a
  new session. Visits carry no client id, so sessions are per member, not per device. Each session counts once in a
  window and belongs to the bucket of its first event in that window. Distinct days come from events, not sessions.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from .period import local

SESSION_GAP = timedelta(minutes=30)
METRIC_VERSION = "BI-1"
CATEGORIES = ("Community", "Work", "Meetings", "Projects", "Home")

# page key -> (category, what the member did). Visit titles are never shown: some are people's names.
PAGES = {
    "home": ("Home", "Opened the dashboard"), "notifications": ("Home", "Read notifications"),
    "people": ("Home", "Opened their profile"), "people-action": ("Home", "Edited their profile"),
    "account": ("Home", "Opened account settings"), "portfolio": ("Home", "Opened their portfolio"),
    "community-feed": ("Community", "Read the community feed"), "community": ("Community", "Read the community feed"),
    "community-post": ("Community", "Read a discussion"), "challenge": ("Community", "Opened a challenge"),
    "challenges": ("Community", "Browsed challenges"), "members": ("Community", "Browsed members"),
    "member-card": ("Community", "Opened a member profile"),
    "work": ("Work", "Opened My work"), "record-task": ("Work", "Opened a task"), "form-task": ("Work", "Opened a task form"),
    "work-draft": ("Work", "Opened a task draft"), "programs": ("Work", "Browsed programmes"),
    "record-enrollment": ("Work", "Opened their programme"), "record-catalog": ("Work", "Read a programme"),
    "form-catalog": ("Work", "Opened a programme application"), "record-cohort": ("Work", "Opened their cohort"),
    "meetings": ("Meetings", "Viewed meetings"), "record-meeting": ("Meetings", "Opened a meeting"),
    "form-meeting": ("Meetings", "Opened a meeting response"),
    "open-projects": ("Projects", "Explored projects"), "project-page": ("Projects", "Opened a project"),
    "innovation": ("Projects", "Opened Innovation"),
}
EMAIL_SOURCES = {"news": "news email", "weekly": "weekly plan", "alert": "personal alert", "replies": "replies email",
                 "setup": "setup reminder", "quiet": "while-you-were-away email", "personal": "personal email"}
# (label, category, icon) for actions
ACTIONS = {
    "post": ("Shared a post", "Community", "SquarePen"), "first_post": ("Shared a first post", "Community", "SquarePen"),
    "entry": ("Entered a challenge", "Community", "SquarePen"), "project_post": ("Posted a project update", "Projects", "SquarePen"),
    "reply": ("Replied to a member", "Community", "MessageCircle"), "self_reply": ("Replied on their own post", "Community", "MessageCircle"),
    "staff_reply": ("Replied to the team", "Community", "MessageCircle"),
    "cheer": ("Cheered a post", "Community", "Heart"), "rsvp": ("Responded to an invitation", "Meetings", "CalendarDays"),
    "answer": ("Answered a starter question", "Community", "MessageCircle"), "draft": ("Saved a private draft", "Work", "Save"),
    "submission": ("Handed in work", "Work", "ClipboardList"), "join": ("Asked to join a project", "Projects", "FolderKanban"),
}
VISIBLE = {"post", "first_post", "entry", "project_post", "reply", "self_reply", "staff_reply", "cheer", "rsvp", "answer"}
ICONS = {"Home": "House", "Community": "BookOpen", "Work": "ClipboardList", "Meetings": "CalendarDays", "Projects": "FolderKanban",
         "Other": "Circle"}


@dataclass
class Ev:
    member: int
    at: object                # aware datetime (UTC)
    kind: str                 # visit | post | reply | ...
    category: str
    label: str
    visible: bool
    seconds: int = 0
    source: str = ""          # email kind for a visit that came from an email link
    ref: str = ""             # "visit:12", "post:4", ...
    page: str = ""
    post: int | None = None   # the community post an action belongs to
    session: int | None = None

    @property
    def end(self):
        return self.at + timedelta(seconds=self.seconds)

    @property
    def icon(self):
        if self.kind in ACTIONS:
            return ACTIONS[self.kind][2]
        if self.source:
            return "Bell"
        return ICONS.get(self.category, "Circle")


@dataclass
class Session:
    pk: int
    member: int
    start: object
    end: object
    events: list = field(default_factory=list)
    source: str = ""

    @property
    def visible(self):
        return [e for e in self.events if e.visible]

    @property
    def headline(self):
        """The event that best describes the session: a visible action, then other actions, then the first page."""
        for test in (lambda e: e.visible, lambda e: e.kind != "visit", lambda e: e.page not in ("home", "")):
            found = [e for e in self.events if test(e)]
            if found:
                return found[0]
        return self.events[0]


def _visit(row):
    pk, workspace, page, started, seconds, source = row
    category, label = PAGES.get(page, ("Other", "Opened a page"))
    if source in EMAIL_SOURCES:
        label = f"Returned from a {EMAIL_SOURCES[source]}"
    return Ev(member=workspace, at=started, kind="visit", category=category, label=label, visible=False,
              seconds=min(seconds or 0, 3600), source=source if source in EMAIL_SOURCES else "", ref=f"visit:{pk}", page=page)


def _action(kind, member, at, ref, post=None):
    label, category, _icon = ACTIONS[kind]
    return Ev(member=member, at=at, kind=kind, category=category, label=label, visible=kind in VISIBLE, ref=ref, post=post)


def collect(ids, start, end, staff_identities=None):
    """Every event by these members in [start, end), oldest first, with tracking retries removed."""
    from config.accounts.models import RoleAssignment
    from config.engage.models import Answer, Cheer, Comment, Contribution, JoinRequest, Post, Visit
    from config.operations.models import Registration, Submission
    ids = set(ids)
    if not ids or end <= start:
        return []
    out, seen = [], set()
    for row in (Visit.objects.filter(workspace_id__in=ids, started__gte=start, started__lt=end)
                .order_by("started", "pk").values_list("pk", "workspace_id", "page", "started", "seconds", "source")):
        key = (row[1], row[2], row[3].replace(microsecond=0))
        if key in seen:
            continue
        seen.add(key)
        out.append(_visit(row))
    first_posts = set()
    authors = defaultdict(list)
    for pk, author, created in Post.objects.filter(author_id__in=ids, hidden=None).order_by("created", "pk").values_list("pk", "author_id", "created"):
        authors[author].append(pk)
    for author, posts in authors.items():
        first_posts.add(posts[0])
    for pk, author, created, challenge, project in (Post.objects.filter(author_id__in=ids, hidden=None, created__gte=start, created__lt=end)
                                                   .values_list("pk", "author_id", "created", "challenge_id", "project_id")):
        kind = "entry" if challenge else "project_post" if project else "first_post" if pk in first_posts else "post"
        out.append(_action(kind, author, created, f"post:{pk}", post=pk))
    staff = staff_identities
    if staff is None:
        from .. import populations as pop
        staff = pop.staff_identities()
    staff_ws = set(RoleAssignment.objects.filter(identity_id__in=staff).values_list("pk", flat=True))
    for pk, author, created, post, post_author in (Comment.objects.filter(author_id__in=ids, hidden=None, created__gte=start, created__lt=end)
                                                  .values_list("pk", "author_id", "created", "post_id", "post__author_id")):
        kind = "self_reply" if post_author == author else "staff_reply" if post_author in staff_ws else "reply"
        out.append(_action(kind, author, created, f"comment:{pk}", post=post))
    for pk, member, created, post in Cheer.objects.filter(member_id__in=ids, created__gte=start, created__lt=end).values_list("pk", "member_id", "created", "post_id"):
        out.append(_action("cheer", member, created, f"cheer:{pk}", post=post))
    for pk, member, responded in (Registration.objects.filter(participant_id__in=ids, responded__gte=start, responded__lt=end)
                                  .values_list("pk", "participant_id", "responded")):
        out.append(_action("rsvp", member, responded, f"rsvp:{pk}"))
    for pk, member, created in Answer.objects.filter(member_id__in=ids, created__gte=start, created__lt=end).values_list("pk", "member_id", "created"):
        out.append(_action("answer", member, created, f"answer:{pk}"))
    for pk, member, at in Contribution.objects.filter(workspace_id__in=ids, kind="draft", at__gte=start, at__lt=end).values_list("pk", "workspace_id", "at"):
        out.append(_action("draft", member, at, f"draft:{pk}"))
    for pk, member, created in Submission.objects.filter(author_id__in=ids, created__gte=start, created__lt=end).values_list("pk", "author_id", "created"):
        out.append(_action("submission", member, created, f"submission:{pk}"))
    for pk, member, created in JoinRequest.objects.filter(member_id__in=ids, created__gte=start, created__lt=end).values_list("pk", "member_id", "created"):
        out.append(_action("join", member, created, f"join:{pk}"))
    out.sort(key=lambda e: (e.at, e.ref))
    return out


def sessionise(events):
    """Group events into sessions (see the module rules). Sets ev.session; returns sessions, oldest first."""
    by_member = defaultdict(list)
    for ev in events:
        by_member[ev.member].append(ev)
    sessions = []
    for member, rows in by_member.items():
        current = None
        for ev in rows:
            if current is None or ev.at - current.end > SESSION_GAP:
                current = Session(pk=0, member=member, start=ev.at, end=ev.end, source=ev.source if ev.kind == "visit" else "")
                sessions.append(current)
            current.events.append(ev)
            current.end = max(current.end, ev.end)
    sessions.sort(key=lambda s: (s.start, s.member))
    for number, session in enumerate(sessions, 1):
        session.pk = number
        for ev in session.events:
            ev.session = number
    return sessions


def wat_day(moment):
    return local(moment).date()
