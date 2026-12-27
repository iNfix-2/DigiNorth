"""Points, streaks, badges and "this week at DigiNorth", worked out from what people actually did.

Nothing here is stored: every number comes from posts, comments, challenge entries, task submissions and project teams,
so it is always right and can never be gamed by editing a total. Small weekly caps stop a flood of posts from counting.
"""
from collections import defaultdict
from datetime import timedelta

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from config.accounts.access import available_roles
from config.accounts.models import Role
from config.operations import models as m

from .models import Challenge, Comment, DirectoryChoice, JoinRequest, Post, Visit

POST, POST_CAP = 2, 3            # points per post, and how many posts count in one week
COMMENT, COMMENT_CAP = 1, 5      # points per reply, and how many replies count in one week
TEAM = 5                         # joining a project team
SUBMIT = 10                      # handing in a task (once per task)
USEFUL = 3                       # a reply the person who asked marked as useful
ANSWER = 1                       # answering a project question (once per question)
USED = 5                         # a project team used your answer in a change
FEEDBACK = 1                     # telling a team what you think of their change (once per change)
SHORT = 20                       # characters: shorter posts and replies don't earn points
RULES = [
    ("A team uses your idea", f"{USED} points"),
    ("Your reply helped someone (they marked it useful)", f"{USEFUL} points"),
    ("Answer a project question", f"{ANSWER} point, once per question"),
    ("Give a team feedback on its change", f"{FEEDBACK} point, once per change"),
    ("Take part in a weekly challenge", "the points the challenge shows, usually 10"),
    ("Hand in a task", f"{SUBMIT} points, once per task"),
    ("Join a project team", f"{TEAM} points"),
    ("Share a post on the feed", f"{POST} points, for up to {POST_CAP} posts a week"),
    ("Reply to someone's post", f"{COMMENT} point, for up to {COMMENT_CAP} replies a week"),
]


def week_of(moment):
    year, week, _ = timezone.localtime(moment).isocalendar()
    return (year, week)


def name_of(workspace):
    return workspace.identity.user.get_full_name() or workspace.identity.email


def people(workspace):
    """Everyone this person can see in the community: same area, real or practice accounts alike, able to sign in."""
    return available_roles().filter(scope=workspace.scope, identity__development_only=workspace.identity.development_only)


def posts_for(workspace):
    """Posts this person may see: from their community, and not hidden (management also sees hidden ones)."""
    rows = Post.objects.filter(author__scope=workspace.scope, author__identity__development_only=workspace.identity.development_only)
    if workspace.role != Role.MANAGEMENT:
        rows = rows.filter(hidden=None)
    from config.mobile.safety import apart
    rows = apart(rows, workspace)
    # Withdrawing evidence or ending membership also removes the showcase on the web.
    from config.mobile.models import Contribution
    from config.accounts.access import available_roles
    from config.operations.models import ProjectMember
    from django.db.models import Exists, OuterRef
    active = ProjectMember.objects.filter(project_id=OuterRef("studio__project_id"),
                                          participant_id=OuterRef("member_id"), ended=None)
    valid = Contribution.objects.filter(revoked=None, completed__isnull=False,
        member__in=available_roles(), revisions__decision="approve").filter(Exists(active))
    return rows.filter(Q(contribution__isnull=True) | Q(contribution__in=valid))


def actions(ids, since=None):
    """Every counted action of these people: (workspace id, moment, kind, points). Caps are applied later."""
    rows = []
    time = (lambda field: Q(**{f"{field}__gte": since})) if since else (lambda field: Q())
    # Logins, page views and cheers never earn points, and neither do near-empty posts or replies.
    for author, created, challenge, points, body in (Post.objects.filter(time("created"), author_id__in=ids, hidden=None)
                                                     .values_list("author_id", "created", "challenge_id", "challenge__points", "body")):
        if len(" ".join(body.split())) < SHORT and not challenge:
            continue
        rows.append((author, created, "entry", points or 10) if challenge else (author, created, "post", POST))
    for author, created, body, post_author in (Comment.objects.filter(time("created"), author_id__in=ids, hidden=None)
                                               .values_list("author_id", "created", "body", "post__author_id")):
        if len(" ".join(body.split())) >= SHORT and post_author != author:
            rows.append((author, created, "comment", COMMENT))
    for author, marked in Comment.objects.filter(time("useful"), author_id__in=ids, hidden=None, useful__isnull=False).values_list("author_id", "useful"):
        rows.append((author, marked, "useful", USEFUL))
    from .models import Answer, Change, ChangeReply
    for author, created in Answer.objects.filter(time("created"), member_id__in=ids).values_list("member_id", "created"):
        rows.append((author, created, "answer", ANSWER))
    for author, created in (Change.used.through.objects.filter(answer__member_id__in=ids, **({"change__created__gte": since} if since else {}))
                            .values_list("answer__member_id", "change__created")):
        rows.append((author, created, "used", USED))
    replied = {}
    for author, change, created in ChangeReply.objects.filter(member_id__in=ids).order_by("created").values_list("member_id", "change_id", "created"):
        replied.setdefault((author, change), created)
    for (author, _), created in replied.items():
        if not since or created >= since:
            rows.append((author, created, "feedback", FEEDBACK))
    first = {}
    for author, task, created in (m.Submission.objects.filter(author_id__in=ids).order_by("created")
                                  .values_list("author_id", "task_id", "created")):
        first.setdefault((author, task), created)
    for (author, _), created in first.items():
        if not since or created >= since:
            rows.append((author, created, "submit", SUBMIT))
    for author, joined in m.ProjectMember.objects.filter(time("joined"), participant_id__in=ids).values_list("participant_id", "joined"):
        rows.append((author, joined, "team", TEAM))
    for author, created in JoinRequest.objects.filter(time("created"), member_id__in=ids).values_list("member_id", "created"):
        rows.append((author, created, "ask", 0))
    return rows


def scores(ids, since=None):
    """{workspace id: points} with the weekly caps applied."""
    used = defaultdict(int)
    total = defaultdict(int)
    for author, moment, kind, points in sorted(actions(ids, since), key=lambda row: row[1]):
        if kind in ("post", "comment"):
            key = (author, kind, week_of(moment))
            used[key] += 1
            if used[key] > (POST_CAP if kind == "post" else COMMENT_CAP):
                continue
        total[author] += points
    return total


def streak(workspace_id, now=None):
    """Weeks in a row with something done. This week counts once they act; until then, last week keeps the streak alive."""
    now = now or timezone.now()
    weeks = {week_of(moment) for _, moment, _, _ in actions([workspace_id], since=now - timedelta(weeks=60))}
    day = timezone.localtime(now)
    if week_of(day) not in weeks:
        day -= timedelta(weeks=1)
    count = 0
    while week_of(day) in weeks:
        count += 1
        day -= timedelta(weeks=1)
    return count


def badges(workspace, now=None):
    """The badges someone has earned, as (name, icon, what it means)."""
    ids = [workspace.pk]
    posts = Post.objects.filter(author=workspace, hidden=None)
    earned = []
    if posts.exists():
        earned.append(("First post", "message-square", "Shared something on the feed"))
    if posts.filter(challenge__isnull=False).exists():
        earned.append(("Challenge taker", "flag", "Took part in a weekly challenge"))
    if m.ProjectMember.objects.filter(participant_id__in=ids, ended=None).exists() or m.Project.objects.filter(lead=workspace).exists():
        earned.append(("Team player", "users", "On a project team"))
    if m.Submission.objects.filter(author_id__in=ids).exists():
        earned.append(("Handed in", "badge-check", "Handed in a task"))
    if Comment.objects.filter(author=workspace, hidden=None).exclude(post__author=workspace).count() >= 5:
        earned.append(("Helper", "heart", "Replied to five or more posts by others"))
    if streak(workspace.pk, now) >= 3:
        earned.append(("On a roll", "flame", "Active three weeks in a row"))
    return earned


def leaderboard(workspace, days=30, limit=10, now=None):
    """Members with the most points in the last days, highest first. Staff are not ranked."""
    now = now or timezone.now()
    members = list(people(workspace).filter(role=Role.MEMBER).select_related("identity__user"))
    hidden = set(DirectoryChoice.objects.filter(hidden=True).values_list("workspace_id", flat=True))
    totals = scores([w.pk for w in members], since=now - timedelta(days=days))
    ranked = sorted(((totals[w.pk], w) for w in members if totals.get(w.pk) and w.pk not in hidden),
                    key=lambda row: (-row[0], name_of(row[1]).lower()))
    return [{"workspace": w, "name": name_of(w), "points": points} for points, w in ranked[:limit]]


def standing(workspace, now=None):
    """This person's own numbers: points this month and in all, their streak and their badges."""
    now = now or timezone.now()
    return {"month": scores([workspace.pk], since=now - timedelta(days=30)).get(workspace.pk, 0),
            "total": scores([workspace.pk]).get(workspace.pk, 0), "streak": streak(workspace.pk, now), "badges": badges(workspace, now)}


def current_challenge(workspace=None, now=None):
    now = now or timezone.now()
    return Challenge.objects.filter(starts__lte=now, ends__gt=now).order_by("ends", "pk").first()


def this_week(workspace, limit=8, now=None):
    """What happened in the community in the last seven days, newest first, as (moment, icon, words, link)."""
    now = now or timezone.now()
    since = now - timedelta(days=7)
    visible = people(workspace)
    ids = set(visible.values_list("pk", flat=True))
    events = []
    for post in posts_for(workspace).filter(created__gte=since, hidden=None).select_related("author__identity__user", "challenge", "project")[:30]:
        link = reverse("community-post", args=[post.pk])
        if post.challenge_id:
            events.append((post.created, "flag", f"{name_of(post.author)} took on the challenge “{post.challenge.title}”", link))
        elif post.project_id:
            events.append((post.created, "folder-kanban", f"{name_of(post.author)} posted an update on {post.project.title}", link))
        else:
            words = " ".join(post.body.split())
            events.append((post.created, "message-square", f"{name_of(post.author)}: “{words[:70]}{'…' if len(words) > 70 else ''}”", link))
    for row in (m.ProjectMember.objects.filter(joined__gte=since, participant_id__in=ids, ended=None)
                .select_related("participant__identity__user", "project")[:20]):
        events.append((row.joined, "users", f"{name_of(row.participant)} joined the {row.project.title} team", reverse("open-projects")))
    first = {}
    for row in (m.Submission.objects.filter(created__gte=since, author_id__in=ids).select_related("author__identity__user", "task")
                .order_by("created")[:40]):
        first.setdefault((row.author_id, row.task_id), row)
    for row in first.values():
        events.append((row.created, "badge-check", f"{name_of(row.author)} handed in “{row.task.title}”", ""))
    for challenge in Challenge.objects.filter(starts__gte=since, starts__lte=now):
        events.append((challenge.starts, "flag", f"New challenge: {challenge.title}", reverse("challenge", args=[challenge.pk])))
    events.sort(key=lambda row: row[0], reverse=True)
    active = Visit.objects.filter(started__gte=since, workspace_id__in=ids).values("workspace__identity").distinct().count()
    return {"events": [{"when": e[0], "icon": e[1], "text": e[2], "link": e[3]} for e in events[:limit]], "active": active}
