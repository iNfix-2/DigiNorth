"""The measures behind the Behaviour pages and the daily and weekly reports.

Rules every function here follows, because the first week of reports broke them:
- Members means populations.members(): real, active, not staff, not test accounts. Each result says how many it counted.
- Nothing before visit tracking began (21 Dec 2026) is a baseline. Periods that start earlier are marked partial.
- An open tab is not attention: time is only the active seconds engage.js records (page in front, input in the last minute).
- A delivered email is not a read one. Opens are not tracked; a click is the only sign someone read it.
- A private draft is not a visible contribution. Drafts are counted, separately.
- An outcome that needs N days to happen is only counted for people observed for N days ("complete observation").
- Absence during HOLIDAYS is reported as absence, never as disengagement.
- Comparisons between groups are associations in small numbers, never causes. Below MIN_GROUP people no rate is shown.
"""
import statistics
from collections import Counter, defaultdict
from datetime import timedelta

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from . import populations as pop

SESSION_GAP = timedelta(minutes=30)
MIN_GROUP = 5
SHORT_SESSION = 60      # active seconds


def rate(part, whole):
    """'3 of 12 (25%)' as numbers, without a percentage for groups too small to carry one."""
    return {"n": part, "of": whole, "pct": round(100 * part / whole) if whole >= MIN_GROUP else None}


def median(values):
    values = [v for v in values if v is not None]
    return round(statistics.median(values), 1) if values else None


def hours(delta):
    return delta.total_seconds() / 3600


# ---- Sessions: visits less than 30 minutes apart --------------------------------------------------------------------

def sessions(ids, start, end):
    from config.engage.models import Visit
    rows = (Visit.objects.filter(workspace_id__in=ids, started__gte=start, started__lt=end)
            .order_by("workspace_id", "started").values_list("workspace_id", "started", "seconds", "page", "source", "device"))
    found, current = [], None
    for workspace, started, seconds, page, source, device in rows:
        if current and current["workspace"] == workspace and started - current["last"] <= SESSION_GAP:
            current["pages"].append(page or "?")
            current["seconds"] += seconds
            current["last"] = started + timedelta(seconds=seconds)
            continue
        current = {"workspace": workspace, "start": started, "last": started + timedelta(seconds=seconds), "pages": [page or "?"],
                   "seconds": seconds, "source": source, "device": device}
        found.append(current)
    return found


def visit_days(ids, start, end):
    from config.engage.models import Visit
    days = defaultdict(set)
    for workspace, moment in Visit.objects.filter(workspace_id__in=ids, started__gte=start, started__lt=end).values_list("workspace_id", "started"):
        days[workspace].add(timezone.localtime(moment).date())
    return days


def identity_map(ids):
    from config.accounts.models import RoleAssignment
    return dict(RoleAssignment.objects.filter(pk__in=ids).values_list("identity_id", "pk"))


# ---- Release 1 --------------------------------------------------------------------------------------------------------

def week1(ids):
    """Week 1 for members who have it: how many sections are drafted, and who handed it in."""
    from config.engage.drafts import WEEK1, step_done
    from config.engage.models import Draft
    from config.operations.models import Submission, Task
    tasks = list(Task.objects.filter(assignee_id__in=ids, demo=False, title__istartswith="week 1").values_list("pk", "assignee_id", "status"))
    drafts = {(row.task_id, row.author_id): row for row in Draft.objects.filter(task_id__in=[t[0] for t in tasks])}
    handed = set(Submission.objects.filter(task_id__in=[t[0] for t in tasks]).values_list("task_id", flat=True))
    sections = Counter()
    started = finished = submitted = 0
    for pk, assignee, status in tasks:
        draft = drafts.get((pk, assignee))
        data = draft.data if draft else {}
        done = [step["key"] for step in WEEK1 if step_done(step, data or {})]
        sections.update(done)
        started += bool(done)
        finished += len(done) == len(WEEK1)
        submitted += pk in handed or status in ("submitted", "review", "done")
    return {"assigned": len(tasks), "started": started, "all_drafted": finished, "submitted": submitted,
            "sections": [{"key": step["key"], "name": step["name"], "done": sections[step["key"]]} for step in WEEK1]}


def release1(start, end, now=None):
    """The Release 1 measures, for [start, end)."""
    from config.engage.models import Comment, Cheer, FirstStep, Post
    from config.engage.responders import first_reply, report as reply_report
    from config.guide.models import GuideEvent
    from config.people.models import Membership
    from .models import Event
    now = now or timezone.now()
    ids = pop.member_ids()
    staff = pop.staff_identities()
    tracked = pop.tracking_start()

    # 1. A first meaningful contribution within 48 hours of arriving, for members who joined since tracking began
    # and have been observable for 48 hours.
    by_identity = identity_map(ids)
    joined = {by_identity[i]: at for i, at in Membership.objects.filter(identity_id__in=list(by_identity), activated_at__gte=start,
                                                                        activated_at__lt=end).values_list("identity_id", "activated_at")
              if tracked and at >= tracked}
    complete = {w: at for w, at in joined.items() if now - at >= timedelta(hours=48)}
    firsts = pop.meaningful(min(complete.values()) if complete else start, now, set(complete))
    within = [w for w, at in complete.items() if w in firsts and firsts[w] - at <= timedelta(hours=48)]
    to_first = [hours(firsts[w] - complete[w]) for w in complete if w in firsts]

    # 2. The two-minute first step.
    shown = set(Event.objects.filter(kind="first_card_shown", at__gte=start, at__lt=end).values_list("workspace_id", flat=True))
    steps = list(FirstStep.objects.filter(created__gte=start, created__lt=end, workspace_id__in=ids).values_list("workspace_id", "audience", "post_id"))
    shared_later = sum(1 for _w, audience, post in steps if audience == "private" and post)

    # 3. First replies, from the reply report (posts at least a day old only).
    replies = reply_report(start, end, now)

    # 4. Members who came back to read the replies to their post, and who contributed again after a reply.
    answered, read, again, young = 0, 0, 0, 0
    seen = set(Event.objects.filter(kind="reply_seen").values_list("object_id", flat=True))
    for post in Post.objects.filter(author_id__in=ids, hidden=None, created__gte=start, created__lt=end).defer("image"):
        reply = first_reply(post)
        if not reply:
            continue
        answered += 1
        read += post.pk in seen
        if now - reply.created < timedelta(days=7):
            young += 1
            continue
        later = pop.meaningful(reply.created, reply.created + timedelta(days=7), {post.author_id})
        again += bool(later)

    # 5. Automatic pop-ups per session.
    member_identities = set(by_identity)
    autos = GuideEvent.objects.filter(kind="guide_auto", created__gte=start, created__lt=end, identity_id__in=member_identities).count()
    once_folds = GuideEvent.objects.filter(kind="fold", detail="once", created__gte=start, created__lt=end, identity_id__in=member_identities).count()
    chosen_folds = GuideEvent.objects.filter(kind="fold", created__gte=start, created__lt=end, identity_id__in=member_identities).exclude(detail="once").count()
    found = sessions(ids, start, end)

    # 6. Return within 7 days of a visit, only for first visits in the period at least 7 days ago.
    days = visit_days(ids, start, now)
    eligible = returned = 0
    for workspace, found_days in days.items():
        first = min(found_days)
        if first >= timezone.localtime(end).date() or timezone.localdate(now) - first < timedelta(days=7):
            continue
        eligible += 1
        returned += any(first < day <= first + timedelta(days=7) for day in found_days)

    # 7. Member-to-member interaction.
    pairs = set()
    m2m_replies = 0
    for author, post_author in Comment.objects.filter(hidden=None, created__gte=start, created__lt=end, author_id__in=ids,
                                                       post__author_id__in=ids).exclude(post__author_id=models_f("author_id")).values_list("author_id", "post__author_id"):
        m2m_replies += 1
        pairs.add(frozenset((author, post_author)))
    m2m_cheers = Cheer.objects.filter(created__gte=start, created__lt=end, member_id__in=ids, post__author_id__in=ids).exclude(post__author_id=models_f("member_id")).count()

    return {
        "members": len(ids),
        "first_contribution": {"joined": len(joined), "observed_48h": len(complete), "within_48h": rate(len(within), len(complete)),
                               "median_hours": median(to_first)},
        "first_step": {"card_shown": len(shown & ids), "saved": len(steps), "shared": sum(1 for s in steps if s[1] == "community"),
                       "private": sum(1 for s in steps if s[1] == "private"), "shared_later": shared_later,
                       "saved_of_shown": rate(len({s[0] for s in steps} & shown), len(shown & ids))},
        "first_reply": {"first_posts_old_enough": replies["first_old_enough"], "first_within_24h": rate(replies["first_within"], replies["first_old_enough"]),
                        "median_hours": replies["median_hours"], "by_staff": replies["by_staff"], "by_member": replies["by_member"]},
        "reply_loop": {"answered_posts": answered, "read": rate(read, answered), "again_7d": rate(again, answered - young), "too_recent": young,
                       "note": "Reading is recorded from Release 1 onwards; earlier replies show as unread."},
        "popups": {"automatic": autos, "sessions": len(found), "per_session": round(autos / len(found), 2) if found else None,
                   "folded_once": once_folds, "folded_by_choice": chosen_folds},
        "week1": week1(ids),
        "return_7d": rate(returned, eligible),
        "member_to_member": {"replies": m2m_replies, "pairs": len(pairs), "cheers": m2m_cheers},
        "staff_identities": len(staff),
    }


def models_f(name):
    from django.db.models import F
    return F(name)


# ---- Community: is it carrying itself? ----------------------------------------------------------------------------------

def community(start, end):
    """Staff to member, member to member: the steps from a staff-run community to one that runs itself."""
    from config.accounts.models import RoleAssignment
    from config.engage.models import Comment, JoinRequest, Post
    from config.operations.models import Idea, Project, ProjectMember
    ids = pop.member_ids()
    staff = pop.staff_identities()
    staff_ws = set(RoleAssignment.objects.filter(identity_id__in=staff).values_list("pk", flat=True))
    member_posts = Post.objects.filter(author_id__in=ids, hidden=None, created__gte=start, created__lt=end).defer("image")
    to_members = Comment.objects.filter(hidden=None, created__gte=start, created__lt=end, post__author_id__in=ids).exclude(author_id=models_f("post__author_id"))
    by_member = to_members.filter(author_id__in=ids)
    by_staff = to_members.filter(author_id__in=staff_ws)
    questions = list(member_posts.filter(kind=Post.Kind.QUESTION).values_list("pk", flat=True))
    answered_by = defaultdict(set)
    for post, author in Comment.objects.filter(post_id__in=questions, hidden=None).exclude(author_id=models_f("post__author_id")).values_list("post_id", "author_id"):
        answered_by[post].add("staff" if author in staff_ws else "member" if author in ids else "other")
    found = sessions(ids, start, end)
    from_email = [s for s in found if s["source"]]
    on_own_days = defaultdict(set)
    for s in found:
        if not s["source"]:
            on_own_days[s["workspace"]].add(timezone.localtime(s["start"]).date())
    joins = JoinRequest.objects.filter(member_id__in=ids, created__gte=start, created__lt=end)
    leads = set(Project.objects.filter(lead_id__in=ids).values_list("lead_id", flat=True))
    return {
        "member_posts": member_posts.count(),
        "member_questions": len(questions),
        "replies_to_members": to_members.count(),
        "member_to_member": by_member.count(), "staff_to_member": by_staff.count(),
        "members_helping": by_member.values("author_id").distinct().count(),
        "questions_answered_by_members_only": sum(1 for v in answered_by.values() if "member" in v and "staff" not in v),
        "questions_answered_by_staff": sum(1 for v in answered_by.values() if "staff" in v),
        "questions_unanswered": len(questions) - len(answered_by),
        "useful_marked": Comment.objects.filter(useful__gte=start, useful__lt=end, author_id__in=ids).count(),
        "join_requests": joins.count(), "joins_accepted": joins.filter(accepted=True).count(),
        "team_joins": ProjectMember.objects.filter(participant_id__in=ids, joined__gte=start, joined__lt=end).count(),
        "ideas_by_members": Idea.objects.filter(created_by_id__in=ids, created__gte=start, created__lt=end).exclude(status="draft").count(),
        "projects_led_by_members": len(leads),
        "sessions": len(found), "sessions_from_email": len(from_email),
        "members_back_without_email": sum(1 for days in on_own_days.values() if len(days) >= 2),
        "stages": [
            {"stage": "Staff answer", "measure": "Replies to members by staff", "value": by_staff.count()},
            {"stage": "Experienced members answer", "measure": "Replies to members by other members", "value": by_member.count()},
            {"stage": "Peers help each other", "measure": "Members who replied to another member", "value": by_member.values("author_id").distinct().count()},
            {"stage": "Project leads", "measure": "Members leading a project", "value": len(leads)},
            {"stage": "Mentors", "measure": "Members whose reply was marked useful", "value": Comment.objects.filter(useful__isnull=False, author_id__in=ids).values("author_id").distinct().count()},
        ],
    }


# ---- Communication ------------------------------------------------------------------------------------------------------

def communication(start, end):
    from config.engage.models import Email
    ids = pop.member_ids()
    rows = Email.objects.filter(created__gte=start, created__lt=end, workspace_id__in=ids)
    kinds = []
    for kind, label in Email.Kind.choices:
        group = rows.filter(kind=kind)
        written = group.count()
        if not written:
            continue
        sent = group.exclude(sent=None).count()
        delivered = group.filter(status=Email.Status.DELIVERED).count()
        clicked = group.exclude(clicked=None).count()
        kinds.append({"kind": kind, "label": label, "written": written, "sent": sent, "delivered": delivered,
                      "failed": group.filter(status__in=(Email.Status.BOUNCED, Email.Status.FAILED)).count(),
                      "not_sent": group.filter(status=Email.Status.SKIPPED).count(), "clicked": rate(clicked, sent)})
    found = sessions(ids, start, end)
    per_member = Counter(rows.exclude(sent=None).values_list("workspace_id", flat=True))
    return {"kinds": kinds, "sessions": len(found), "from_email": Counter(s["source"] for s in found if s["source"]).most_common(),
            "most_emails_one_member": max(per_member.values()) if per_member else 0,
            "members_emailed": len(per_member),
            "phone": phone_alerts(ids, start, end),
            "note": "Opens are not tracked. Delivered means the receiving server accepted it, not that anyone read it; "
                    "a click is the only sign of reading."}


def phone_alerts(ids, start, end):
    """Phone alerts: phones signed in and with alerts on now; in the period, who was asked after a moment that
    matters (a post, asking to join a team), what they said, what the phone's own prompt said, and alerts sent."""
    from config.accounts.models import RoleAssignment
    from config.behaviour.models import Event
    from config.mobile.models import DeviceSession, PushReceipt
    users = set(RoleAssignment.objects.filter(pk__in=ids).values_list("identity__user_id", flat=True))
    now = timezone.now()
    phones = DeviceSession.objects.filter(user_id__in=users, expires__gt=now, platform__in=("android", "ios"))
    asked = Event.objects.filter(kind="alert_ask", workspace_id__in=ids, at__gte=start, at__lt=end)

    def members(answer):
        return asked.filter(detail__contains=f":{answer}:").values("workspace_id").distinct().count()

    return {"phones": phones.values("user_id").distinct().count(),
            "alerts_on": phones.filter(push_enabled=True).exclude(push_token="").values("user_id").distinct().count(),
            **{answer: members(answer) for answer in ("shown", "yes", "later", "allowed", "refused", "failed")},
            "sent": PushReceipt.objects.filter(session__user_id__in=users, sent__gte=start, sent__lt=end).count()}


# ---- Friction and abandonment -------------------------------------------------------------------------------------------

def friction(start, end):
    from config.engage.models import Draft
    from config.guide.models import GuideEvent
    from .models import Event
    ids = pop.member_ids()
    identities = set(identity_map(ids))
    found = sessions(ids, start, end)
    short = [s for s in found if s["seconds"] < SHORT_SESSION and len(s["pages"]) == 1]
    tour = GuideEvent.objects.filter(identity_id__in=identities, created__gte=start, created__lt=end)
    steps = Counter(tour.filter(kind="tour_step", detail="welcome").values_list("step", flat=True))
    shown = set(Event.objects.filter(kind="first_card_shown", at__gte=start, at__lt=end).values_list("workspace_id", flat=True)) & ids
    from config.engage.models import FirstStep
    took = set(FirstStep.objects.filter(workspace_id__in=shown).values_list("workspace_id", flat=True))
    stale = Draft.objects.filter(author_id__in=ids, handed_in=None, updated__lt=end - timedelta(days=3), task__status__in=("assigned", "progress", "revision")).count()
    return {
        "sessions": len(found), "short": rate(len(short), len(found)),
        "short_landing": Counter(s["pages"][0] for s in short).most_common(6),
        "exit_pages": Counter(s["pages"][-1] for s in found).most_common(6),
        "devices": Counter(s["device"] or "not recorded" for s in found).most_common(),
        "tour": {"started": tour.filter(kind="tour_step", detail="welcome", step=0).count(),
                 "finished": tour.filter(kind="tour_finish", detail="welcome").count(),
                 "skipped": tour.filter(kind="tour_skip", detail="welcome").count(),
                 "by_step": sorted(steps.items())},
        "popups": {"automatic": tour.filter(kind="guide_auto").count(), "opened": tour.filter(kind="guide_open").count(),
                   "folded_by_choice": tour.filter(kind="fold").exclude(detail="once").count()},
        "first_card": {"shown": len(shown), "not_taken": len(shown - took)},
        "drafts_untouched_3d": stale,
    }


# ---- Journeys: what came before members contributed ---------------------------------------------------------------------

def journeys(now=None):
    """Members seen since tracking began, split by whether they have made a visible contribution. Associations only."""
    from config.engage.models import Draft, Visit
    from config.operations.models import ProjectMember, Registration
    now = now or timezone.now()
    start = pop.tracking_start()
    if not start:
        return None
    ids = pop.member_ids()
    days = visit_days(ids, start, now)
    seen = set(days)
    first = pop.meaningful(start, now, seen)
    found = sessions(seen, start, now)
    by_member = defaultdict(list)
    for s in found:
        by_member[s["workspace"]].append(s)
    drafted = set(Draft.objects.filter(author_id__in=seen).values_list("author_id", flat=True))
    teams = set(ProjectMember.objects.filter(participant_id__in=seen, ended=None).values_list("participant_id", flat=True))
    replied_rsvp = set(Registration.objects.filter(participant_id__in=seen).exclude(responded=None).values_list("participant_id", flat=True))

    def describe(group):
        n = len(group)
        return {
            "n": n,
            "median_days": median([len(days[w]) for w in group]),
            "median_sessions": median([len(by_member[w]) for w in group]),
            "median_active_minutes": median([sum(s["seconds"] for s in by_member[w]) / 60 for w in group]),
            "first_session_from_email": rate(sum(1 for w in group if by_member[w] and by_member[w][0]["source"]), n),
            "opened_a_draft": rate(len(group & drafted), n),
            "in_a_team": rate(len(group & teams), n),
            "answered_a_meeting": rate(len(group & replied_rsvp), n),
            "phone_first": rate(sum(1 for w in group if by_member[w] and by_member[w][0]["device"] == "phone"), n),
        }
    contributors = set(first)
    before = Counter()
    for workspace, moment in first.items():
        pages = list(Visit.objects.filter(workspace_id=workspace, started__lte=moment).order_by("-started").values_list("page", flat=True)[:3])
        before.update(p or "?" for p in pages)
    return {"since": start, "contributed": describe(contributors), "not_yet": describe(seen - contributors),
            "never_seen": len(ids - seen), "pages_before_first": before.most_common(8),
            "note": "Two small groups compared. A difference here is something to investigate, not a cause."}


# ---- Funnel and retention --------------------------------------------------------------------------------------------------

def funnel(now=None):
    now = now or timezone.now()
    start = pop.tracking_start()
    c = pop.counts(start or now - timedelta(days=7), now)
    return {"steps": [("Started a registration", c["applicants"]), ("Approved", c["approved"]), ("Member account active", c["members"]),
                      ("In a cohort", c["enrolled"]), ("Visited since tracking began", c["seen"]),
                      ("Visible contribution since tracking began", c["contributors"]), ("Visited on 2+ days", c["returning"])],
            "sent": c["sent"], "not_set_up": c["not_set_up"], "since": start}


def retention(now=None):
    """By the week of a member's first recorded visit: who came back in each later week. Only complete weeks count."""
    now = now or timezone.now()
    start = pop.tracking_start()
    if not start:
        return []
    ids = pop.member_ids()
    days = visit_days(ids, start, now)
    origin = timezone.localtime(start).date()
    today = timezone.localdate(now)
    groups = defaultdict(list)
    for workspace, found in days.items():
        groups[(min(found) - origin).days // 7].append(found)
    rows = []
    for week in sorted(groups):
        members = groups[week]
        cells = []
        for later in range(1, 5):
            first_day = origin + timedelta(days=7 * (week + later))
            if first_day + timedelta(days=6) >= today:
                cells.append(None)
                continue
            back = sum(1 for found in members if any(first_day <= d <= first_day + timedelta(days=6) for d in found))
            cells.append(rate(back, len(members)))
        rows.append({"week": origin + timedelta(days=7 * week), "n": len(members), "later": cells,
                     "holiday": any(pop.day_in_holiday(origin + timedelta(days=7 * week + d)) for d in range(7))})
    return rows


# ---- What needs attention -----------------------------------------------------------------------------------------------

def attention(now=None):
    """Problems worth a person's time, each with its evidence, who it affects, what to look into and what to do."""
    from config.engage.models import Email
    from config.engage.responders import coverage, queue
    now = now or timezone.now()
    items = []
    waiting = queue(now)
    overdue = [i for i in waiting if i["state"] == "overdue"]
    if overdue:
        firsts = sum(1 for i in overdue if i["first"])
        items.append({"level": "high", "title": f"{len(overdue)} member post{'s' if len(overdue) != 1 else ''} waiting more than a day for a first reply",
                      "evidence": f"Oldest has waited {overdue[0]['hours']} hours. {firsts} of them {'are' if firsts != 1 else 'is'} someone's first post.",
                      "affected": "Members who posted and heard nothing", "investigate": "Is anyone agreed to answer on these days?",
                      "action": "Open each post and reply in your own words, or hand it to someone.", "url": reverse("reply-queue")})
    cover = coverage()
    if not cover["all"]:
        items.append({"level": "medium", "title": f"{cover['gaps']} of the next 14 days have no agreed responder and backup",
                      "evidence": "Only rows marked Agreed count. Proposed and Asked rows are plans.",
                      "affected": "Every member who posts on those days", "investigate": "Who besides the current staff can answer posts, and on which days?",
                      "action": "Ask the people on the proposed rota, then mark them Agreed.", "url": reverse("reply-queue") + "?tab=rota"})
    c = pop.counts(now - timedelta(days=7), now)
    if c["not_set_up"]:
        items.append({"level": "medium", "title": f"{c['not_set_up']} approved people have no member account yet",
                      "evidence": "Approved, but they never set up their account, so they can't see anything.",
                      "affected": "Approved applicants", "investigate": "Did the approval email arrive? Is the activation link still valid?",
                      "action": "Review them in Follow-ups. Nothing is sent automatically.", "url": reverse("return-queues") + "?show=setup"})
    w1 = week1(pop.member_ids())
    untouched = w1["assigned"] - w1["started"]
    if untouched:
        items.append({"level": "medium", "title": f"{untouched} of {w1['assigned']} members with Week 1 haven't drafted a section",
                      "evidence": f"{w1['started']} started, {w1['submitted']} handed in.",
                      "affected": "Members with Week 1 assigned", "investigate": "Do they reach Home? Is the two-minute card shown to them?",
                      "action": "Watch the first-step card in Release 1 before adding any reminder.", "url": reverse("behaviour") + "?tab=release1"})
    failed = Email.objects.filter(created__gte=now - timedelta(days=7), status__in=(Email.Status.BOUNCED, Email.Status.FAILED)).count()
    if failed:
        items.append({"level": "high" if failed >= 5 else "low", "title": f"{failed} emails bounced or failed in the last 7 days",
                      "evidence": "From the email log.", "affected": "People who may be missing every email",
                      "investigate": "Are the addresses wrong, or is the sending service refusing them?",
                      "action": "Check the addresses in People; correct or ask the person.", "url": reverse("behaviour") + "?tab=communication"})
    if c["quiet"]:
        holiday = pop.in_holiday(now)
        items.append({"level": "low", "title": f"{c['quiet']} of {c['members']} members not seen in 14 days",
                      "evidence": "No page visit recorded in the last 14 days." + (" This includes the holiday, so it is absence, not disengagement." if holiday else ""),
                      "affected": "Members", "investigate": "Did they ever sign in? Are their emails delivered?",
                      "action": "Wait until after the holiday before any outreach." if holiday else "Review the No return queue.",
                      "url": reverse("return-queues") + "?show=noreturn"})
    return items


# ---- Release checkpoints --------------------------------------------------------------------------------------------------

CHECKPOINTS = (("24 hours", timedelta(hours=24)), ("72 hours", timedelta(hours=72)), ("7 days", timedelta(days=7)), ("14 days", timedelta(days=14)))


def checkpoints(finding, now=None):
    """After a release goes live: the four reviews, which are due, and Release 1's measures for each window."""
    now = now or timezone.now()
    if not finding or not finding.deployed:
        return []
    rows = []
    for label, span in CHECKPOINTS:
        at = finding.deployed + span
        rows.append({"label": label, "at": at, "due": at <= now, "measures": release1(finding.deployed, at, now) if at <= now else None})
    return rows


# ---- The daily and weekly report ---------------------------------------------------------------------------------------------

def plain(value):
    """JSON-safe copy: dates become ISO text."""
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [plain(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if isinstance(value, Counter):
        return dict(value)
    return value


def summary(start, end, now=None):
    now = now or timezone.now()
    from config.engage.models import Email
    from config.engage.responders import queue
    return plain({
        "failed_emails": Email.objects.filter(created__gte=start, created__lt=end, status__in=(Email.Status.BOUNCED, Email.Status.FAILED)).count(),
        "populations": pop.counts(start, end),
        "release1": release1(start, end, now),
        "community": {k: v for k, v in community(start, end).items() if k != "stages"},
        "communication": communication(start, end),
        "friction": friction(start, end),
        "attention": attention(now),
        "waiting_for_reply": len(queue(now)),
    })
