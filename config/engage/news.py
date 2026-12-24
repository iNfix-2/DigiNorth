"""Activity emails: what happened on DigiNorth since someone last looked, up to three times a day.

At 8 am, 1 pm and 6 pm (Lagos time), each person gets one email listing what is new for them since their last visit or
their last activity email, whichever is later: notices meant for them (replies, new tasks, meetings, announcements,
opportunities, challenges), posts by other members, people joining project teams and projects that opened for new people.
Nobody gets an empty email, more than three in a day or two within three hours. Everyone can stop them in one click.

People who were approved but never set up their account get the same rhythm, with what is happening counted rather than
quoted (members' posts are for members), and a button that sets up their account.
"""
from datetime import timedelta

from django.core import signing
from django.db import transaction
from django.db.models import Max
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from config.operations import models as m
from config.operations import policies as p
from config.operations.models import OutreachOptOut

from . import delivery
from .emails import (SOFT, frame, first_name, go_link, member_footer, member_footer_text, plain_text, section, site, snippet,
                     when)
from .models import Challenge, Email, Opening, Unsubscribe

SLOTS = (8, 13, 18)          # Lagos hours when activity emails go out
LAST_HOUR = 21               # nothing is written after 9 pm, so a late tick never sends at night
PER_DAY, GAP = 3, timedelta(hours=3)
LOOK_BACK = timedelta(days=2)
LAUNCH = "whatsnew-2026-12-22"


def slot_for(now):
    """The latest slot that has started today, or None outside sending hours."""
    local = timezone.localtime(now)
    if local.hour >= LAST_HOUR:
        return None
    started = [index for index, hour in enumerate(SLOTS) if local.hour >= hour]
    return started[-1] if started else None


def day_start(now):
    return timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)


def local_link(link):
    return isinstance(link, str) and link.startswith("/") and not link.startswith("//")


# ---- What is new for one person -------------------------------------------------------------------------------------

def news_for(workspace, since, now=None):
    """Everything new for this person since `since`, newest first. Empty lists mean nothing of that kind."""
    from .points import name_of, people, posts_for
    now = now or timezone.now()
    notices = [n for n in p.visible_notices(workspace) if since < n.created <= now]
    emailed = set(m.NotificationEmail.objects.filter(notice__in=[n.pk for n in notices]).values_list("notice_id", flat=True))
    notices = [n for n in notices if n.pk not in emailed]
    noticed = {n.link for n in notices if n.link}
    posts = (posts_for(workspace).filter(created__gt=since, created__lte=now, hidden=None).exclude(author__identity=workspace.identity)
             .select_related("author__identity__user", "challenge", "project").order_by("-created"))
    ids = set(people(workspace).values_list("pk", flat=True))
    joins = list(m.ProjectMember.objects.filter(joined__gt=since, joined__lte=now, participant_id__in=ids, ended=None)
                 .exclude(participant__identity=workspace.identity).select_related("participant__identity__user", "project")
                 .order_by("-joined")[:5])
    mine = set(m.ProjectMember.objects.filter(participant=workspace, ended=None).values_list("project_id", flat=True))
    openings = [o for o in Opening.objects.filter(opened__gt=since, opened__lte=now, closed=None, project__scope=workspace.scope,
                                                  project__demo=workspace.identity.development_only).select_related("project")
                if o.project_id not in mine and o.project.lead_id != workspace.pk][:3]
    # A challenge that started is also a notice once it is announced; list it here only if that notice is missing.
    challenges = [c for c in Challenge.objects.filter(starts__gt=since, starts__lte=now).order_by("-starts")
                  if reverse("challenge", args=[c.pk]) not in noticed]
    return {"notices": notices, "posts": list(posts[:4]), "post_count": posts.count(), "joins": joins, "openings": openings,
            "challenges": challenges, "name_of": name_of}


def has_news(found):
    return bool(found["notices"] or found["post_count"] or found["joins"] or found["openings"] or found["challenges"])


def news_sections(email_id, found):
    name_of = found["name_of"]
    rows = []
    if found["notices"]:
        rows.append(("For you", [(n.title, snippet(n.body, 110), go_link(email_id, n.link if local_link(n.link) else reverse("dashboard")))
                                 for n in found["notices"][:5]]))
    if found["challenges"]:
        from .community import last_day
        rows.append(("New challenge", [(c.title, f"{c.points} points · take part by {last_day(c)}", go_link(email_id, reverse("challenge", args=[c.pk])))
                                       for c in found["challenges"]]))
    if found["posts"]:
        lines = []
        for post in found["posts"]:
            what = ("Challenge entry" if post.challenge_id else f"Update on {post.project.title}" if post.project_id else post.get_kind_display())
            lines.append((f"{name_of(post.author)}: {snippet(post.body, 70)}", what, go_link(email_id, reverse("community-post", args=[post.pk]))))
        more = found["post_count"] - len(found["posts"])
        if more > 0:
            lines.append((f"And {more} more post{'s' if more != 1 else ''}", "On the community feed", go_link(email_id, reverse("community-feed"))))
        rows.append(("On the community feed", lines))
    if found["joins"]:
        rows.append(("Teams growing", [(f"{name_of(row.participant)} joined the {row.project.title} team", when(row.joined),
                                        go_link(email_id, reverse("open-projects"))) for row in found["joins"]]))
    if found["openings"]:
        rows.append(("Projects looking for people", [(o.project.title, o.looking_for or "Ask to join the team",
                                                      go_link(email_id, reverse("open-projects"))) for o in found["openings"]]))
    return rows


def news_subject(found):
    name_of = found["name_of"]
    count = len(found["notices"]) + found["post_count"] + len(found["joins"]) + len(found["openings"]) + len(found["challenges"])
    if found["notices"]:
        lead = found["notices"][0].title
    elif found["challenges"]:
        lead = f"New challenge: {found['challenges'][0].title}"
    elif found["posts"]:
        lead = f"{name_of(found['posts'][0].author)} posted on DigiNorth"
    elif found["joins"]:
        row = found["joins"][0]
        lead = f"{name_of(row.participant)} joined the {row.project.title} team"
    else:
        lead = f"{found['openings'][0].project.title} is looking for people"
    more = count - 1
    return (lead + (f", and {more} more update{'s' if more != 1 else ''}" if more > 0 else ""))[:200]


def next_step(workspace):
    """A member's first unfinished Getting started step that opens a page (the same list as on their home page), or None."""
    from config.accounts.models import Role
    if workspace.role != Role.MEMBER:
        return None
    from config.guide.journey import checklist, onboarding_for, progress_for
    found = checklist(workspace, progress_for(workspace.identity), onboarding_for(workspace))
    # "Attend your first meeting" only makes sense once a meeting is scheduled; until then the next step comes first.
    meeting_ahead = p.records(workspace, "meeting").filter(status=m.Meeting.Status.SCHEDULED, starts__gte=timezone.now()).exists()
    return next((row for row in found["items"] if not row["done"] and row["url"] and (row["key"] != "meeting" or meeting_ahead)), None)


def news_email(workspace, email_id, since, now=None):
    """(subject, html, text) of an activity email, or None when nothing is new.

    A member who hasn't finished getting started also sees their next step at the top. It never makes an email on its own."""
    found = news_for(workspace, since, now)
    if not has_news(found):
        return None
    sections = news_sections(email_id, found)
    step = next_step(workspace)
    if step:
        sections.insert(0, ("Your next step", [(step["title"], step["detail"], go_link(email_id, step["url"]))]))
    name = first_name(workspace)
    title = "New on DigiNorth"
    intro = f"{'Hello ' + name + ',' if name else 'Hello,'} here's what's happened since you last looked."
    button = ("See what's new", go_link(email_id, reverse("community-feed")))
    subject = news_subject(found)
    html = frame(title, escape(intro), "".join(section(h, rows) for h, rows in sections), button, member_footer(workspace, "news"), preheader=subject)
    return subject, html, plain_text(title, intro, sections, button, member_footer_text(workspace, "news"))


# ---- Today's announcement of the new features -----------------------------------------------------------------------

def features(email_id, workspace=None):
    """The new things on DigiNorth, as rows for an email. Links need an account; for people without one they set it up."""
    from .community import last_day
    from .points import current_challenge
    link = (lambda path: go_link(email_id, path)) if workspace else (lambda path: "")
    challenge = current_challenge(workspace)
    openings = Opening.objects.filter(closed=None, project__demo=False).count()
    rows = [("Community feed", "Ask questions, share progress and pictures. Members reply and cheer each other on.", link(reverse("community-feed")))]
    if challenge:
        rows.append((f"This week's challenge: {challenge.title}", f"{challenge.points} points · take part by {last_day(challenge)}",
                     link(reverse("challenge", args=[challenge.pk]))))
    rows.append(("Points, streaks and badges", "Earn points for taking part, and keep a weekly streak going.", link(reverse("challenges"))))
    rows.append(("Member directory", "See who's here, their skills and projects, and find people to build with.", link(reverse("members"))))
    if openings:
        rows.append((f"{openings} project{'s' if openings != 1 else ''} looking for people",
                     "Each one lists the roles it needs and a small first task for newcomers.", link(reverse("open-projects"))))
    return rows


def opportunities(email_id, workspace=None, since=None):
    rows = []
    found = (p.records(workspace, "publication") if workspace else m.Publication.objects.filter(audience__in=["all", "member"]))
    found = found.filter(kind="opportunity", published__isnull=False, archived=False)
    if since:
        found = found.filter(published__gte=since)
    for row in found.order_by("-published")[:3]:
        note = " · ".join(bit for bit in (f"Apply by {when(row.deadline, False)}" if row.deadline else "", snippet(row.body, 110)) if bit)
        rows.append((row.title, note or "Opportunity", go_link(email_id, reverse("operations:index", args=["community"])) if workspace else ""))
    return rows


def launch_email(workspace, email_id):
    name = first_name(workspace)
    title = "DigiNorth has a new community space"
    intro = (f"{'Hello ' + name + ',' if name else 'Hello,'} we've opened new spaces on DigiNorth where you can meet other members, "
             "show what you're working on and earn points. Here's what's new.")
    sections = [("What's new", features(email_id, workspace))]
    chances = opportunities(email_id, workspace)
    if chances:
        sections.append(("Opportunities", chances))
    button = ("Open the community", go_link(email_id, reverse("community-feed")))
    html = frame(title, escape(intro), "".join(section(h, rows) for h, rows in sections), button, member_footer(workspace, "news"),
                 preheader="A community feed, weekly challenges, a member directory and projects looking for people.")
    return ("New on DigiNorth: the community feed, weekly challenges and more", html,
            plain_text(title, intro, sections, button, member_footer_text(workspace, "news")))


# ---- People without an account yet ----------------------------------------------------------------------------------

def setup_path(intake, now):
    """The account link from their newest email, or a fresh one if that has stopped working (links last seven days)."""
    with transaction.atomic():
        row = type(intake).objects.select_for_update().get(pk=intake.pk)
        if row.requested < now - timedelta(days=6):
            row.invite_version += 1
            row.requested = now
            row.save(update_fields=["invite_version", "requested"])
        token = signing.Signer(salt="applicant-activation").sign_object([str(row.reference), row.invite_version])
    return reverse("intake-activate", args=[token])


def intake_stop_link(intake):
    return site(reverse("engage-stop", args=[signing.dumps(["intake", intake.pk, "news"], salt="engage-stop")]))


def intake_footer(intake):
    return (f"This private link sets up your account and works for seven days. You're getting this because this address was "
            f'used for a DigiNorth application. <a href="{intake_stop_link(intake)}" style="color:{SOFT}">Stop these emails</a>.')


def intake_footer_text(intake):
    return ("This private link sets up your account and works for seven days. You're getting this because this address was used "
            f"for a DigiNorth application.\nStop these emails: {intake_stop_link(intake)}")


def intake_counts(since, now):
    from .models import Post
    posts = Post.objects.filter(created__gt=since, created__lte=now, hidden=None, author__identity__development_only=False).count()
    joins = m.ProjectMember.objects.filter(joined__gt=since, joined__lte=now, ended=None, participant__identity__development_only=False).count()
    challenges = list(Challenge.objects.filter(starts__gt=since, starts__lte=now))
    return posts, joins, challenges


def intake_email(intake, email_id, since, now, launch=False):
    name = first_name(name=intake.name)
    hello = f"Hello {name}," if name else "Hello,"
    if launch:
        title = "DigiNorth has a new community space"
        intro = (f"{hello} your DigiNorth membership was approved, and members can now meet each other, show their work and earn "
                 "points. Set up your account to join in. It takes about two minutes.")
        sections = [("What's waiting for you", features(email_id))]
        chances = opportunities(email_id)
        if chances:
            sections.append(("Opportunities", chances))
        subject = "Your DigiNorth account is waiting, and there's a new community space"
    else:
        posts, joins, challenges = intake_counts(since, now)
        chances = opportunities(email_id, since=since)
        lines = [(f"New challenge: {c.title}", f"{c.points} points", "") for c in challenges]
        if posts:
            lines.append((f"{posts} new post{'s' if posts != 1 else ''} from members", "On the community feed", ""))
        if joins:
            lines.append((f"{joins} {'person' if joins == 1 else 'people'} joined a project team", "", ""))
        if not lines and not chances:
            return None
        title = "Members are busy at DigiNorth"
        intro = f"{hello} here's what members have been doing. Your account is waiting: set it up to join in."
        sections = ([("Happening now", lines)] if lines else []) + ([("Opportunities", chances)] if chances else [])
        subject = (f"New challenge at DigiNorth: {challenges[0].title}" if challenges else
                   f"{posts} new post{'s' if posts != 1 else ''} at DigiNorth, and your account is waiting" if posts else
                   "New at DigiNorth, and your account is waiting")
    button = ("Set up my account", go_link(email_id, setup_path(intake, now)))
    html = frame(title, escape(intro), "".join(section(h, rows) for h, rows in sections), button, intake_footer(intake),
                 preheader="Choose a password to open your DigiNorth dashboard.")
    return subject[:200], html, plain_text(title, intro, sections, button, intake_footer_text(intake))


# ---- Who gets them, and when ----------------------------------------------------------------------------------------

def stopped(workspace):
    return Unsubscribe.objects.filter(workspace__identity=workspace.identity, kind=Email.Kind.NEWS).exists()


def room_today(rows, now):
    """No more than three a day and none within three hours of the last one."""
    sent = rows.filter(created__gte=day_start(now)).exclude(status=Email.Status.SKIPPED)
    if sent.count() >= PER_DAY:
        return False
    last = rows.exclude(status=Email.Status.SKIPPED).aggregate(last=Max("created"))["last"]
    return not last or last <= now - GAP


def recipients():
    """One workspace per person: everyone who can sign in, members first, so a person with two roles gets one email."""
    from .jobs import everyone
    chosen = {}
    for workspace in everyone().order_by("identity_id", "role", "pk"):
        current = chosen.get(workspace.identity_id)
        if current is None or (workspace.role == "member" and current.role != "member"):
            chosen[workspace.identity_id] = workspace
    return list(chosen.values())


def intakes():
    from config.accounts.models import EmailIdentity
    from .jobs import not_set_up
    taken = set(e.lower() for e in EmailIdentity.objects.values_list("email", flat=True))
    stopped_addresses = set(e.lower() for e in OutreachOptOut.objects.values_list("email", flat=True))
    return [row for row in not_set_up() if row.email.lower() not in taken and row.email.lower() not in stopped_addresses]


def activity(now=None, force=False):
    """Write the activity emails for this slot. Returns how many were written."""
    from .jobs import last_seen
    now = now or timezone.now()
    slot = slot_for(now)
    if slot is None and not force:
        return 0
    stamp = f"{timezone.localtime(now):%Y%m%d}-{slot if slot is not None else 'x'}"
    made = 0
    for workspace in recipients():
        if stopped(workspace):
            continue
        mine = Email.objects.filter(workspace__identity=workspace.identity, kind=Email.Kind.NEWS)
        if not room_today(mine, now) or delivery.just_emailed(workspace.identity, now):
            continue
        seen = last_seen(workspace)
        previous = mine.exclude(status=Email.Status.SKIPPED).aggregate(last=Max("created"))["last"]
        since = max([moment for moment in (seen, previous, now - LOOK_BACK) if moment])
        row = delivery.queue(Email.Kind.NEWS, f"news:{workspace.identity_id}:{stamp}", workspace.identity.email,
                             lambda pk, w=workspace, s=since: news_email(w, pk, s, now), workspace=workspace)
        made += bool(row)
    for intake in intakes():
        mine = Email.objects.filter(intake=intake, kind=Email.Kind.NEWS)
        if delivery.unreachable(intake.email) or not room_today(mine, now):
            continue
        previous = mine.exclude(status=Email.Status.SKIPPED).aggregate(last=Max("created"))["last"]
        since = max([moment for moment in (previous, now - LOOK_BACK) if moment])
        row = delivery.queue(Email.Kind.NEWS, f"news:i{intake.pk}:{stamp}", intake.email,
                             lambda pk, i=intake, s=since: intake_email(i, pk, s, now), intake=intake)
        made += bool(row)
    return made


def launch(now=None, dry_run=False, write=print):
    """Today's one email about the new features, to everyone with an account and everyone approved without one. Once each."""
    now = now or timezone.now()
    people, waiting = recipients(), intakes()
    if dry_run:
        write(f"Would write {len(people)} emails to people with an account and {len(waiting)} to people without one.")
        return 0
    made = 0
    for workspace in people:
        if stopped(workspace):
            continue
        row = delivery.queue(Email.Kind.NEWS, f"news:{workspace.identity_id}:{LAUNCH}", workspace.identity.email,
                             lambda pk, w=workspace: launch_email(w, pk), workspace=workspace)
        made += bool(row)
    for intake in waiting:
        if delivery.unreachable(intake.email):
            continue
        row = delivery.queue(Email.Kind.NEWS, f"news:i{intake.pk}:{LAUNCH}", intake.email,
                             lambda pk, i=intake: intake_email(i, pk, now, now, launch=True), intake=intake)
        made += bool(row)
    return made
