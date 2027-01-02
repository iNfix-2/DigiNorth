"""The words and look of the emails that bring people back to DigiNorth.

Every email has the DigiNorth logo, says hello by name, lists only things that are really waiting for that person and has
one clear button. Buttons go through /go/, which notes the click and then opens the page (after sign-in if needed).
An email with nothing in it is never written: the functions here return None instead.
"""
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from config.accounts.models import Role
from config.operations import models as m
from config.operations import policies as p

GO_SALT, STOP_SALT = "engage-go", "engage-stop"
INK, SOFT, BLUE, LINE, WASH, NORTH = "#122442", "#536078", "#2056c9", "#e2e9f3", "#f3f6fb", "#ff7b30"


def site(path):
    return settings.PUBLIC_BASE_URL.rstrip("/") + path


def go_link(email_id, path):
    """A button address that notes the click, then opens path."""
    return site(reverse("engage-go", args=[signing.dumps([email_id, path], salt=GO_SALT, compress=True)]))


def stop_link(workspace_id, kind):
    return site(reverse("engage-stop", args=[signing.dumps([workspace_id, kind], salt=STOP_SALT)]))


def when(moment, with_time=True):
    local = timezone.localtime(moment)
    day = f"{local:%A} {local.day} {local:%B}"
    if not with_time:
        return day
    hour = local.strftime("%I").lstrip("0")
    return f"{day} at {hour}:{local:%M} {local:%p}".replace("AM", "am").replace("PM", "pm")


def first_name(workspace=None, name=""):
    user = workspace.identity.user if workspace else None
    found = (user.first_name.strip() if user else "") or (user.get_full_name() if user else "") or name
    word = found.split()[0] if found.split() else ""
    from config.operations.mail_fields import tidy_name
    return tidy_name(word)


# ---- The look -------------------------------------------------------------------------------------------------------

def frame(title, intro, body, button, footer, preheader=""):
    """The whole email, styled on each element because many mail apps ignore style sheets."""
    logo = site(static("images/diginorth-email-logo.png"))
    label, href = button
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title></head>
<body style="margin:0;background:#edf3fc;color:{INK};font-family:Arial,Helvetica,sans-serif">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">{escape(preheader)}</div>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background:#ffffff;border-radius:20px">
<tr><td style="padding:28px 28px 8px">
<table role="presentation" cellspacing="0" cellpadding="0"><tr>
<td style="padding-right:10px"><img src="{logo}" width="36" height="35" alt="" style="display:block;border:0"></td>
<td style="font-size:24px;font-weight:bold;letter-spacing:-1px;color:{INK}">Digi<span style="color:{BLUE}">North</span></td>
</tr></table></td></tr>
<tr><td style="padding:12px 28px 4px">
<h1 style="margin:0 0 12px;font-size:26px;line-height:1.2;letter-spacing:-.5px;color:{INK}">{escape(title)}</h1>
<p style="margin:0 0 8px;color:#41516a;font-size:16px;line-height:1.6">{intro}</p></td></tr>
{body}
<tr><td align="center" style="padding:14px 28px 30px">
<a href="{href}" style="display:inline-block;padding:14px 26px;background:{BLUE};color:#ffffff;border-radius:28px;text-decoration:none;font-size:16px;font-weight:bold">{escape(label)}</a>
</td></tr>
<tr><td style="border-top:1px solid {LINE};padding:18px 28px;color:{SOFT};font-size:13px;line-height:1.55">{footer}</td></tr>
</table></td></tr></table></body></html>"""


def section(heading, rows):
    """A heading and a short list. Each row is (main text, small text, link or "")."""
    items = []
    for main, small, link in rows:
        text = f'<a href="{link}" style="color:{BLUE};font-weight:bold;text-decoration:none">{escape(main)}</a>' if link else f"<strong>{escape(main)}</strong>"
        note = f'<br><span style="color:{SOFT};font-size:14px">{escape(small)}</span>' if small else ""
        items.append(f'<tr><td style="padding:10px 14px;border-top:1px solid {LINE};font-size:15px;line-height:1.45">{text}{note}</td></tr>')
    return (f'<tr><td style="padding:14px 28px 4px"><p style="margin:0 0 8px;color:{NORTH};font-size:12px;font-weight:bold;'
            f'letter-spacing:.08em;text-transform:uppercase">{escape(heading)}</p>'
            f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:{WASH};border-radius:12px">'
            f'{"".join(items)}</table></td></tr>')


def plain_text(title, intro, sections, button, footer):
    lines = [title, "", intro, ""]
    for heading, rows in sections:
        lines.append(heading.upper())
        for main, small, link in rows:
            lines.append(f"- {main}" + (f" ({small})" if small else "") + (f": {link}" if link else ""))
        lines.append("")
    lines += [f"{button[0]}: {button[1]}", "", footer]
    return "\n".join(lines)


NOUNS = {"weekly": "weekly summaries", "replies": "emails about replies", "news": "these activity emails", "alert": "these alerts"}


def member_footer(workspace, kind):
    noun = NOUNS.get(kind, "these emails")
    return (f"You're getting this because you're a DigiNorth member. Reply to this email if you have a question. "
            f'<a href="{stop_link(workspace.pk, kind)}" style="color:{SOFT}">Stop {noun}</a>.')


def member_footer_text(workspace, kind):
    noun = NOUNS.get(kind, "these emails")
    return (f"You're getting this because you're a DigiNorth member. Reply to this email if you have a question.\n"
            f"Stop {noun}: {stop_link(workspace.pk, kind)}")


# ---- What is waiting for one member ---------------------------------------------------------------------------------

def waiting_for(workspace, since):
    """Everything worth telling this member about, newest first. Empty lists mean there is nothing of that kind."""
    now = timezone.now()
    tasks = list(p.records(workspace, "task").filter(assignee=workspace, status__in=m.Task.ACCEPTS_WORK)
                 .order_by(m.models.F("due").asc(nulls_last=True), "pk")[:5])
    meetings = list(p.records(workspace, "meeting").filter(starts__gte=now, starts__lte=now + timedelta(days=14), cancelled=False,
                                                           status=m.Meeting.Status.SCHEDULED).order_by("starts")[:4])
    replies = dict(m.Registration.objects.filter(meeting__in=meetings, participant=workspace).values_list("meeting_id", "response"))
    posts = list(p.records(workspace, "publication").filter(published__gte=since).order_by("-published")[:3])
    from .models import Opening
    mine = set(m.ProjectMember.objects.filter(participant=workspace, ended=None).values_list("project_id", flat=True))
    asked = set(workspace.join_requests.values_list("project_id", flat=True))
    openings = [o for o in Opening.objects.filter(closed=None, project__demo=workspace.identity.development_only,
                                                  project__scope=workspace.scope).select_related("project__stage").order_by("-opened")
                if o.project_id not in mine and o.project_id not in asked and o.project.lead_id != workspace.pk][:3]
    onboarding = None
    if workspace.role == Role.MEMBER:
        from config.guide.journey import onboarding_for
        found = onboarding_for(workspace)
        if found and found.get("steps") and found.get("state") != "Completed" and found.get("upcoming"):
            onboarding = found
    found = {"tasks": tasks, "meetings": meetings, "replies": replies, "posts": posts, "openings": openings, "onboarding": onboarding}
    found.update(community_for(workspace, since, now))
    return found


def snippet(text, size=90):
    words = " ".join((text or "").split())
    return words[:size].rstrip() + ("…" if len(words) > size else "")


def community_for(workspace, since, now=None):
    """What happened in the community for this person: the challenge they haven't taken part in, replies to them,
    new posts by others and projects they lead that have had no update for a week."""
    from . import points as P
    from .models import Comment, Post
    now = now or timezone.now()
    challenge = P.current_challenge(workspace, now)
    if challenge and Post.objects.filter(challenge=challenge, author=workspace).exists():
        challenge = None
    talked = set(Post.objects.filter(author=workspace).values_list("pk", flat=True)) | set(
        Comment.objects.filter(author=workspace).values_list("post_id", flat=True))
    answers = list(Comment.objects.filter(post_id__in=talked, created__gte=since, hidden=None, post__hidden=None)
                   .exclude(author__identity=workspace.identity).select_related("author__identity__user", "post")
                   .order_by("-created")[:20])
    others = (P.posts_for(workspace).filter(created__gte=since, hidden=None).exclude(author__identity=workspace.identity)
              .select_related("author__identity__user", "challenge", "project"))
    quiet_projects = []
    for project in m.Project.objects.filter(lead=workspace, demo=workspace.identity.development_only, opening__isnull=False,
                                             opening__closed=None):
        if not Post.objects.filter(project=project, created__gte=now - timedelta(days=7)).exists():
            quiet_projects.append(project)
    return {"challenge": challenge, "answers": answers, "feed": list(others.order_by("-created")[:3]), "feed_count": others.count(),
            "quiet_projects": quiet_projects[:2]}


def name_of(workspace):
    return workspace.identity.user.get_full_name() or "Someone"


def community_sections(email_id, found):
    rows = []
    if found.get("answers"):
        lines, seen = [], set()
        for comment in found["answers"]:
            if comment.post_id in seen:
                continue
            seen.add(comment.post_id)
            lines.append((f"{name_of(comment.author)} replied", f"“{snippet(comment.body)}”",
                          go_link(email_id, reverse("community-post", args=[comment.post_id]))))
        rows.append(("Replies to you", lines[:3]))
    if found.get("challenge"):
        from .community import last_day
        item = found["challenge"]
        rows.append(("This week's challenge", [(item.title, f"{item.points} points · take part by {last_day(item)}",
                                                go_link(email_id, reverse("challenge", args=[item.pk])))]))
    if found.get("quiet_projects"):
        rows.append(("Your project", [(f"Post this week's update on {project.title}",
                                       "Two or three lines on what the team did and what help you need. Newcomers read these first.",
                                       go_link(email_id, reverse("community-feed"))) for project in found["quiet_projects"]]))
    if found.get("feed"):
        more = found["feed_count"] - len(found["feed"])
        lines = [(f"{name_of(post.author)}: {snippet(post.body, 70)}",
                  ("Challenge entry" if post.challenge_id else f"Update on {post.project.title}" if post.project_id else post.get_kind_display()),
                  go_link(email_id, reverse("community-post", args=[post.pk]))) for post in found["feed"]]
        if more > 0:
            lines.append((f"And {more} more post{'s' if more != 1 else ''}", "On the community feed", go_link(email_id, reverse("community-feed"))))
        rows.append(("On the community feed", lines))
    return rows


def sections_for(email_id, found):
    rows = []
    community = dict(community_sections(email_id, found))
    if "Replies to you" in community:
        rows.append(("Replies to you", community["Replies to you"]))
    if found["onboarding"]:
        steps = found["onboarding"]
        done = sum(1 for step in steps["steps"] if step["done"])
        rows.append(("Finish getting started", [(f"Next: {steps['upcoming']['title']}",
                     f"You've done {done} of {len(steps['steps'])} steps", go_link(email_id, reverse("dashboard")))]))
    if found["tasks"]:
        now = timezone.now()
        lines = []
        for task in found["tasks"]:
            if task.due and task.due < now:
                note = f"Overdue since {when(task.due, False)}"
            elif task.due:
                note = f"Due {when(task.due)}"
            else:
                note = "No deadline yet"
            # The member's own task: their writing page (switch work_links), else the task's record page.
            from .drafts import member_task_link
            path = member_task_link(task.assignee, task) or reverse("operations:detail", args=["task", task.pk])
            lines.append((task.title, note, go_link(email_id, path)))
        rows.append(("Your tasks", lines))
    if found["meetings"]:
        lines = []
        for meeting in found["meetings"]:
            note = when(meeting.starts) + (f" · {meeting.location}" if meeting.location else "")
            if found["replies"].get(meeting.pk) == "pending":
                note += " · please reply to the invitation"
            lines.append((meeting.title, note, go_link(email_id, reverse("operations:detail", args=["meeting", meeting.pk]))))
        rows.append(("Coming up", lines))
    for heading in ("This week's challenge", "Your project"):
        if heading in community:
            rows.append((heading, community[heading]))
    if found["posts"]:
        rows.append(("New on DigiNorth", [(post.title, post.get_kind_display() + (f" · apply by {when(post.deadline, False)}" if post.deadline else ""),
                                          go_link(email_id, reverse("operations:index", args=["community"]))) for post in found["posts"]]))
    if found["openings"]:
        rows.append(("Projects looking for people", [(o.project.title, o.looking_for or f"{o.project.stage.name} · ask to join the team",
                                                      go_link(email_id, reverse("open-projects"))) for o in found["openings"]]))
    if "On the community feed" in community:
        rows.append(("On the community feed", community["On the community feed"]))
    return rows


def subject_for(found, away=False):
    parts = []
    answers = len({comment.post_id for comment in found.get("answers") or []})
    if answers:
        parts.append(f"{answers} repl{'ies' if answers > 1 else 'y'} to you")
    if found.get("challenge"):
        parts.append("a new challenge")
    if found["tasks"]:
        parts.append(f"{len(found['tasks'])} task{'s' if len(found['tasks']) > 1 else ''}")
    if found["meetings"]:
        parts.append(f"{len(found['meetings'])} meeting{'s' if len(found['meetings']) > 1 else ''}")
    if found["openings"] and len(parts) < 3:
        parts.append(f"{len(found['openings'])} project{'s' if len(found['openings']) > 1 else ''} looking for people")
    if found.get("feed_count") and len(parts) < 2:
        parts.append(f"{found['feed_count']} new post{'s' if found['feed_count'] > 1 else ''} from members")
    elif found["posts"] and len(parts) < 2:
        parts.append(f"{len(found['posts'])} new post{'s' if len(found['posts']) > 1 else ''}")
    detail = " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)
    if away:
        return f"While you were away: {detail}" if detail else "Your next step at DigiNorth"
    return f"Your week at DigiNorth: {detail}" if detail else "Your next step at DigiNorth"


def member_email(workspace, kind, email_id, since, last_seen=None):
    """(subject, html, text) for a weekly summary or a while-you-were-away email, or None if nothing is waiting."""
    found = waiting_for(workspace, since)
    sections = sections_for(email_id, found)
    if not sections:
        return None
    name = first_name(workspace)
    hello = f"Hello {name}," if name else "Hello,"
    if kind == "quiet":
        title = "Here's what you missed"
        seen = f"since your last visit on {when(last_seen, False)}" if last_seen else "lately"
        intro = f"{hello} a few things have been waiting for you at DigiNorth {seen}."
    else:
        title = "Your week at DigiNorth"
        intro = f"{hello} here's what's waiting for you this week."
    button = ("Open my dashboard", go_link(email_id, reverse("dashboard")))
    body = "".join(section(heading, lines) for heading, lines in sections)
    html = frame(title, escape(intro), body, button, member_footer(workspace, kind), preheader=subject_for(found, kind == "quiet"))
    text = plain_text(title, intro, sections, button, member_footer_text(workspace, kind))
    return subject_for(found, kind == "quiet"), html, text


def replies_email(workspace, email_id, answers):
    """(subject, html, text) telling someone that people replied to them on the community feed, or None."""
    if not answers:
        return None
    lines, seen = [], set()
    for comment in answers:
        if comment.post_id in seen:
            continue
        seen.add(comment.post_id)
        whose = "your post" if comment.post.author.identity_id == workspace.identity_id else "a post you replied to"
        lines.append((f"{name_of(comment.author)} replied to {whose}", f"“{snippet(comment.body, 140)}”",
                      go_link(email_id, reverse("community-post", args=[comment.post_id]))))
    people = sorted({name_of(comment.author) for comment in answers})
    who = people[0] if len(people) == 1 else f"{people[0]} and {len(people) - 1} other{'s' if len(people) > 2 else ''}"
    name = first_name(workspace)
    hello = f"Hello {name}," if name else "Hello,"
    title = f"{who} replied to you"
    intro = f"{hello} people are talking to you on the DigiNorth community feed. Pop in and keep the conversation going."
    rows = [("Replies", lines[:5])]
    first = answers[0].post_id
    button = ("Read and reply", go_link(email_id, reverse("community-post", args=[first]) if len(seen) == 1 else reverse("community-feed")))
    html = frame(title, escape(intro), "".join(section(heading, items) for heading, items in rows), button,
                 member_footer(workspace, "replies"), preheader=lines[0][1][:120])
    return f"{who} replied to you on DigiNorth"[:200], html, plain_text(title, intro, rows, button, member_footer_text(workspace, "replies"))


def setup_email(intake, email_id, link_path):
    """The reminder for someone who was approved but never chose a password."""
    name = first_name(name=intake.name)
    hello = f"Hello {name}," if name else "Hello,"
    approved = getattr(intake, "approval", None)
    on = f" on {when(approved.approved_at, False)}" if approved else ""
    title = "Your DigiNorth account is waiting"
    intro = (f"{hello} your DigiNorth membership was approved{on}, but your account isn't set up yet. "
             "It takes about two minutes: choose a password and you're in.")
    rows = [("What's inside", [("Your onboarding checklist", "Pick up where you left off. Your registration details are saved.", ""),
                               ("Your cohort, tasks and meetings", "See your program and what's coming up.", ""),
                               ("Projects looking for people", "Join a team building something real.", "")])]
    button = ("Set up my account", go_link(email_id, link_path))
    footer = ("This private link works for seven days. If it has stopped working, reply to this email and we'll send a new one. "
              "You're getting this because this address was used for a DigiNorth application.")
    html = frame(title, escape(intro), "".join(section(heading, lines) for heading, lines in rows), button, footer,
                 preheader="Choose a password to open your DigiNorth dashboard.")
    return "Your DigiNorth account is waiting for you", html, plain_text(title, intro, rows, button, footer)


def notice_html(title, message, link):
    """The branded look for the platform's own notification emails, such as reminders and task updates."""
    footer = ("You're getting this because you're part of DigiNorth. "
              f'<a href="{site(reverse("operations:notification-preferences"))}" style="color:{SOFT}">Choose which emails you get</a>.')
    button = ("Open in DigiNorth", link or site(reverse("dashboard")))
    words = message if message and message != title else ""
    return frame(title, escape(words), "", button, footer, preheader=words[:120])
