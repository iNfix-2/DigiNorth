"""The jobs that run every ten minutes: reminders, the weekly summary, the away email and sending.

Each one can run any number of times: a reminder, summary or away email is written once per person per occasion.
Management turns each kind on or off on the Engagement page; they all start off.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Max
from django.urls import reverse
from django.utils import timezone

from config.accounts.access import available_roles
from config.accounts.models import Role
from config.operations import models as m
from config.operations import policies as p
from config.operations import services as s
from config.people.models import ApplicantIntake

from . import delivery
from .emails import member_email, replies_email, setup_email, when
from .models import Email, Switch, Unsubscribe, Visit

SWITCHES = {
    "reminders": ("Reminders", "A reminder two days before a task is due, and the day before and an hour before a meeting someone is going to. "
                               "They appear in DigiNorth and by email, unless the person turned those emails off."),
    "weekly": ("Weekly summary", "Every Monday morning, each member gets one email with their open tasks, meetings in the next two weeks, "
                                 "new posts and projects looking for people. Members with nothing waiting get nothing."),
    "quiet": ("While you were away", "A member who has not visited for seven days gets one email with what has been waiting for them. "
                                     "Never more than one per absence, and never within three days of another of these emails."),
    "replies": ("Replies on the community feed", "When someone replies to a person's post, or to a post they replied to, and they "
                                                 "haven't been back to see it, they get one email about it. At most one a day, between 9 am and 8 pm."),
    "alerts": ("Personal alerts", "When someone replies to a person, a project team uses their idea or someone asks for their "
                                  "feedback, and they haven't seen it in DigiNorth within 15 minutes, they get one short email. Several "
                                  "things become one email, nothing is emailed twice, and nothing is sent between 9 pm and 7 am. "
                                  "While this is on, it carries the community replies too, so the daily reply email waits."),
    "rhythm": ("Weekly questions", "Project questions open on the day the team scheduled them. Turn this off to pause every "
                                   "team's questions at once, for example over a holiday. Answers already given are kept."),
    "news": ("What's new, up to three times a day", "At 8 am, 1 pm and 6 pm, everyone gets one email with what happened since they last "
                                                    "looked: replies, new tasks, announcements, opportunities, challenges, posts and project "
                                                    "teams. People approved without an account get it too, with a button to set one up. "
                                                    "Nobody gets an empty email, more than three a day or two within three hours. "
                                                    "While this is on, it carries the replies too, so the reply email waits."),
}


def is_on(key):
    return Switch.objects.filter(key=key, on=True).exists()


def members():
    """Members who can sign in today: an active role, an active membership and an active login."""
    return available_roles().filter(role=Role.MEMBER, identity__development_only=False).select_related("identity__user")


def last_seen(workspace):
    visit = Visit.objects.filter(workspace=workspace).aggregate(last=Max("started"))["last"]
    login = workspace.identity.user.last_login
    return max([moment for moment in (visit, login) if moment], default=None)


# ---- Reminders ------------------------------------------------------------------------------------------------------

def remind(now=None):
    now = now or timezone.now()
    made = 0
    for task in (m.Task.objects.filter(due__gt=now, due__lte=now + timedelta(hours=48), status__in=m.Task.ACCEPTS_WORK, demo=False)
                 .select_related("assignee__identity__user")):
        workspace = task.assignee
        if not workspace.active or not workspace.identity.user.is_active or not p.records(workspace, "task").filter(pk=task.pk).exists():
            continue
        # The same key as the older process_work_reminders command, so running both never reminds twice.
        key = f"reminder:task:{task.pk}:{task.due.isoformat()}"
        if workspace.operations_notices.filter(event_key=key).exists():
            continue
        s.inform(workspace, "task", task.pk, key, f"Due {when(task.due)}: {task.title}"[:160],
                 body=f"Your task “{task.title}” is due on {when(task.due)}. Open it to see what is needed and hand in your work.",
                 link=reverse("operations:detail", args=["task", task.pk]))
        made += 1
    meetings = m.Meeting.objects.filter(starts__gt=now + timedelta(minutes=10), starts__lte=now + timedelta(hours=26), cancelled=False,
                                        status=m.Meeting.Status.SCHEDULED, demo=False)
    for meeting in meetings:
        soon = meeting.starts <= now + timedelta(minutes=75)
        if not soon and meeting.starts <= now + timedelta(hours=2):
            continue
        tag = "hour" if soon else "day"
        place = meeting.location or ("Online" if meeting.online_url else "")
        title = (f"Starting soon: {meeting.title}" if soon else f"Tomorrow: {meeting.title}")[:160]
        body = f"“{meeting.title}” starts {when(meeting.starts)}" + (f", {place}" if place else "") + "."
        if meeting.online_url:
            body += " The joining link is on the meeting page."
        going = meeting.registrations.filter(expected=True).exclude(response=m.Registration.Response.DECLINED).select_related("participant__identity__user")
        for registration in going:
            workspace = registration.participant
            key = f"reminder:meeting:{meeting.pk}:{meeting.starts.isoformat()}:{tag}"
            if not workspace.active or workspace.operations_notices.filter(event_key=key).exists():
                continue
            s.inform(workspace, "meeting", meeting.pk, key, title, body=body, link=reverse("operations:detail", args=["meeting", meeting.pk]))
            made += 1
    return made


# ---- Weekly summary and the away email ------------------------------------------------------------------------------

def week_key(now):
    year, week, _ = timezone.localtime(now).isocalendar()
    return f"{year}-W{week:02d}"


def weekly(now=None, force=False):
    """On Monday from 8 am (Lagos time) or Tuesday, once per member per week."""
    now = now or timezone.now()
    local = timezone.localtime(now)
    if not force and not ((local.weekday() == 0 and local.hour >= 8) or local.weekday() == 1):
        return 0
    week, made = week_key(now), 0
    for workspace in members():
        if delivery.unsubscribed(workspace, Email.Kind.WEEKLY) or delivery.recently_emailed(workspace):
            continue
        if delivery.just_joined(workspace, now) or delivery.just_emailed(workspace.identity, now):
            continue
        row = delivery.queue(Email.Kind.WEEKLY, f"weekly:{workspace.pk}:{week}", workspace.identity.email,
                             lambda pk, w=workspace: member_email(w, "weekly", pk, since=now - timedelta(days=7)), workspace=workspace)
        made += bool(row)
    return made


def away(now=None, force=False):
    """Between 9 am and 7 pm, for members whose last visit was seven or more days ago."""
    now = now or timezone.now()
    if not force and not 9 <= timezone.localtime(now).hour < 19:
        return 0
    made = 0
    for workspace in members():
        seen = last_seen(workspace)
        if not seen or seen > now - timedelta(days=7):
            continue
        if delivery.unsubscribed(workspace, Email.Kind.QUIET) or delivery.recently_emailed(workspace):
            continue
        if delivery.just_emailed(workspace.identity, now):
            continue
        # One per absence: the key is the day of the last visit, so it changes only after they come back.
        key = f"quiet:{workspace.pk}:{timezone.localtime(seen):%Y-%m-%d}"
        row = delivery.queue(Email.Kind.QUIET, key, workspace.identity.email,
                             lambda pk, w=workspace, since=seen: member_email(w, "quiet", pk, since=since, last_seen=since), workspace=workspace)
        made += bool(row)
    return made


# ---- Replies on the community feed ----------------------------------------------------------------------------------

def everyone():
    """Everyone with a real account who can sign in: members, ambassadors and the DigiNorth team."""
    return available_roles().filter(identity__development_only=False).select_related("identity__user")


def replies(now=None, force=False):
    """One email a day at most, to people with replies they haven't come back to see. Between 9 am and 8 pm."""
    from .models import Comment, Post
    now = now or timezone.now()
    if not force and not 9 <= timezone.localtime(now).hour < 20:
        return 0
    day, made, done = timezone.localtime(now).date().isoformat(), 0, set()
    recent = Comment.objects.filter(created__gte=now - timedelta(days=3), created__lte=now - timedelta(minutes=30), hidden=None, post__hidden=None)
    if not recent.exists():
        return 0
    involved = set(recent.values_list("post__author__identity", flat=True)) | set(
        Comment.objects.filter(post__in=recent.values("post")).values_list("author__identity", flat=True))
    for workspace in everyone().filter(identity__in=involved).order_by("identity_id", "pk"):
        if workspace.identity_id in done:
            continue
        done.add(workspace.identity_id)
        if Unsubscribe.objects.filter(workspace__identity=workspace.identity, kind=Email.Kind.REPLIES).exists():
            continue
        # Only replies newer than their last visit and their last email of this kind.
        seen = last_seen(workspace)
        previous = Email.objects.filter(workspace__identity=workspace.identity, kind=Email.Kind.REPLIES).aggregate(last=Max("created"))["last"]
        since = max([moment for moment in (seen, previous, now - timedelta(days=3)) if moment])
        talked = set(Post.objects.filter(author__identity=workspace.identity).values_list("pk", flat=True)) | set(
            Comment.objects.filter(author__identity=workspace.identity).values_list("post_id", flat=True))
        answers = list(recent.filter(post_id__in=talked, created__gt=since).exclude(author__identity=workspace.identity)
                       .select_related("author__identity__user", "post__author").order_by("-created")[:10])
        if not answers:
            continue
        row = delivery.queue(Email.Kind.REPLIES, f"replies:{workspace.identity_id}:{day}", workspace.identity.email,
                             lambda pk, w=workspace, found=answers: replies_email(w, pk, found), workspace=workspace)
        made += bool(row)
    return made


# ---- People who were approved but never set up an account -----------------------------------------------------------

def not_set_up():
    return ApplicantIntake.objects.filter(identity=None, approval__isnull=False).select_related("approval").order_by("approval__approved_at", "pk")


def setup_reminders(actor, now=None):
    """Write a reminder with a fresh seven-day link for each approved person without an account.

    Skips anyone reminded in the last seven days and anyone whose address bounced. Returns (written, skipped)."""
    now = now or timezone.now()
    written = skipped = 0
    for intake in not_set_up():
        email = setup_one(intake, actor, now, wait=timedelta(days=7))
        if email is False:
            skipped += 1
        else:
            written += bool(email)
    return written, skipped


def setup_one(intake, actor=None, now=None, wait=timedelta(days=7)):
    """A fresh setup email for one approved person without an account. False when it is too soon or the address bounced."""
    from django.core import signing
    now = now or timezone.now()
    if Email.objects.filter(intake=intake, kind=Email.Kind.SETUP, created__gte=now - wait).exists():
        return False
    if delivery.unreachable(intake.email):
        return False
    with transaction.atomic():
        row = ApplicantIntake.objects.select_for_update().get(pk=intake.pk)
        if row.identity_id:
            return None
        # A new link version, so the link works for another seven days. The older links stop working.
        # provider_id is left alone: clearing it would make the hourly retry send the older invitation as well.
        row.invite_version += 1
        row.requested = now
        row.save(update_fields=["invite_version", "requested"])
        token = signing.Signer(salt="applicant-activation").sign_object([str(row.reference), row.invite_version])
        path = reverse("intake-activate", args=[token])
        return delivery.queue(Email.Kind.SETUP, f"setup:{row.pk}:{row.invite_version}", row.email,
                              lambda pk: setup_email(row, pk, path), intake=row, queued_by=actor)


def tick(write=print, now=None):
    now = now or timezone.now()
    if is_on("reminders"):
        write(f"Reminders written: {remind(now)}")
    if is_on("weekly"):
        write(f"Weekly summaries written: {weekly(now)}")
    if is_on("quiet"):
        write(f"Away emails written: {away(now)}")
    if is_on("news"):
        from .news import activity
        write(f"Activity emails written: {activity(now)}")
    elif is_on("replies") and not is_on("alerts"):
        write(f"Reply emails written: {replies(now)}")
    if is_on("alerts"):
        from .alerts import alerts
        write(f"Personal alerts written: {alerts(now)}")
    from config.brainbreak.reminders import send_daily
    reminded = send_daily(now, write)  # switches brain_break and bb_remind; 0 when off
    if reminded:
        write(f"Brain Break reminders written: {reminded}")
    from .community import announce_due
    announced = announce_due(now)
    if announced:
        write(f"Challenges announced: {announced}")
    # Release 1: behaviour reports, management alerts (in-app only) and, if switched on, reply-queue notices.
    from config.behaviour.jobs import run as behaviour
    behaviour(now, write)
    write(f"Emails sent: {delivery.send_pending(write=write)}")
