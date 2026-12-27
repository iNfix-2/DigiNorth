"""What members do in the phone app, kept in the same records as the website so the reports count everyone.

Page visits go to engage.Visit, the same table engage.js fills. Paths start with /app/ so app use can be told apart.
App problems go to behaviour.Event and the server log. Neither holds what a person typed or read.
"""
from datetime import timedelta
import logging
import re

from django.utils import timezone

from config.behaviour.models import Event
from config.behaviour.record import once
from config.engage.models import Visit
from config.engage.views import LONGEST_VISIT
from config.operations.models import Notice

log = logging.getLogger(__name__)
PROBLEM = "app_problem"
PROBLEMS_PER_HOUR = 20

# App screen -> the page key the website's reports already use.
PAGES = {
    "home": "home", "mentor": "home", "settings": "account", "sessions": "account", "preferences": "account",
    "profile": "people-action", "alerts": "notifications", "portfolio": "portfolio",
    "community": "community-feed", "newpost": "community-feed", "thread": "community-post",
    "work": "work", "workitem": "record-task", "draft": "work-draft", "preview": "work-draft", "ask": "work-draft",
    "feedback": "work-draft", "meetings": "meetings", "event": "record-meeting", "ideas": "innovation",
    "projects": "open-projects",
    **dict.fromkeys(("project", "question", "studio", "discover", "build", "test", "proof", "history", "finish",
                     "showcase", "timetable", "reviews"), "project-page"),
    **dict.fromkeys(("learn", "plan", "lesson", "availability"), "learn"),
    **dict.fromkeys(("connect", "learners", "invites"), "learn-mentor"),
    **dict.fromkeys(("space", "meeting"), "learn-mentorship"),
}


def opened(ws, session, screen, device):
    """One screen opened in the app."""
    if screen not in PAGES:
        return None
    visit = Visit.objects.create(
        workspace=ws, page=PAGES[screen], path=f"/app/{screen}", title="",
        device="tablet" if device == "tablet" else "phone",
    )
    if PAGES[screen] == "home":
        seen(ws, session)
    return visit.pk


def seen(ws, session):
    """The approvals page's own record of who came back, as people.activity keeps for the website."""
    from config.people.activity import session_tag
    from config.people.models import ApplicantIntake, MemberActivityEvent, RegistrationActivity

    intake = ApplicantIntake.objects.filter(identity_id=ws.identity_id).values_list("pk", flat=True).first()
    if not intake:
        return
    now, action = timezone.now(), "Opened the phone app"
    MemberActivityEvent.objects.create(intake_id=intake, at=now, action=action, session_tag=session_tag(session.digest))
    RegistrationActivity.objects.update_or_create(intake_id=intake, defaults={"last_seen": now, "action": action})


def stayed(ws, pk, seconds):
    """Active seconds on a screen. Only grows, and never beyond the time since it opened."""
    row = Visit.objects.filter(pk=pk, workspace=ws, path__startswith="/app/").first()
    if row is None:
        return
    elapsed = int((timezone.now() - row.started).total_seconds()) + 5
    seconds = max(0, min(seconds, elapsed, LONGEST_VISIT))
    Visit.objects.filter(pk=row.pk, seconds__lt=seconds).update(seconds=seconds)


def unread(ws):
    return Notice.objects.filter(workspace=ws, read=None).count()


def clean(text, limit):
    """An error message without anything that could be personal: quoted text, addresses, links and long numbers."""
    text = re.sub(r"https?://\S+|\S+@\S+", "[removed]", str(text))
    text = re.sub(r"\"[^\"]*\"|“[^”]*”|`[^`]*`|'[^']*'", "[text]", text)
    text = re.sub(r"\d{4,}", "[number]", text)
    return " ".join(text.split())[:limit]


def problem(ws, user, platform, d):
    """The app crashed or a screen failed. Counted for management and written to the server log."""
    since = timezone.now() - timedelta(hours=1)
    mine = Event.objects.filter(kind=PROBLEM, at__gte=since, object_type="user", object_id=user.pk)
    if mine.count() >= PROBLEMS_PER_HOUR:
        return
    screen = d.get("page", "")
    screen = screen if re.fullmatch(r"[A-Za-z]{1,20}", screen) else "unknown"
    version = clean(d.get("version", ""), 12)
    detail = f"{screen} · {platform} {version} · {clean(d.get('message', ''), 130)}"
    once(PROBLEM, ws, "user", user.pk, detail=detail)
    log.error("Phone app problem: %s", detail)


def summary(since, ids):
    """For the Engagement page: who used the app, and what went wrong in it."""
    problems = Event.objects.filter(kind=PROBLEM, at__gte=since)
    return {
        "members": Visit.objects.filter(workspace_id__in=ids, started__gte=since, path__startswith="/app/")
                   .values("workspace").distinct().count(),
        "count": problems.count(),
        "problems": list(problems.order_by("-at").values("detail", "at")[:8]),
    }
