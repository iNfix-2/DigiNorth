"""The first-reply system: members' posts that nobody has answered yet, who answers them, and how fast.

A post waits until someone other than its author replies. Who answers comes from the rota: the agreed (CONFIRMED)
primary responder on duty that day, for the author's cohort or for everyone. After 12 hours the backup on duty is
added; after 24 hours the post is overdue. A manager or cohort coordinator can hand a post to someone by hand, and a
responder who is away that day is passed over, with the queue saying so.

Replies are people's own words in Community. Nothing here writes a reply, and the promise of a reply is shown to members
only when the next 14 days all have an agreed primary and backup (coverage), and management has turned it on.
"""
import statistics
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from config.accounts.models import Role, RoleAssignment, Scope
from config.dashboard.layout import workspace_context
from config.operations import models as m
from config.operations import services as s

from .models import Comment, Post, ReplyAssignment, Responder, ResponderAway

ESCALATE = timedelta(hours=12)
OVERDUE = timedelta(hours=24)
WINDOW = timedelta(days=14)        # posts older than this leave the queue (they still count in the report)
COVERAGE_DAYS = 14
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


# ---- Who is on duty ---------------------------------------------------------------------------------------------------

def rows_for(day, kind=None, statuses=(Responder.Status.CONFIRMED,)):
    rows = (Responder.objects.filter(status__in=statuses, starts__lte=day).filter(Q(ends__isnull=True) | Q(ends__gte=day))
            .select_related("person__identity__user", "cohort"))
    if kind:
        rows = rows.filter(kind=kind)
    return [row for row in rows if str(day.weekday()) in row.weekdays and row.person.active]


def away_ids(day):
    return set(ResponderAway.objects.filter(starts__lte=day, ends__gte=day).values_list("person_id", flat=True))


def on_duty(day, cohorts=(), kind=Responder.Kind.PRIMARY, statuses=(Responder.Status.CONFIRMED,)):
    """People covering this day and these cohorts (rows for everyone count too), without those away."""
    away = away_ids(day)
    seen, people = set(), []
    for row in rows_for(day, kind, statuses):
        if row.person_id in away or row.person_id in seen:
            continue
        if row.cohort_id is None or row.cohort_id in cohorts:
            seen.add(row.person_id)
            people.append(row.person)
    return people


def coverage(today=None, days=COVERAGE_DAYS):
    """For each of the next days: is there an agreed primary and an agreed backup who isn't away?"""
    today = today or timezone.localdate()
    found = []
    for offset in range(days):
        day = today + timedelta(days=offset)
        primary, backup = on_duty(day), on_duty(day, kind=Responder.Kind.BACKUP)
        # Proposed or asked, primary or backup, any cohort: who the plan has for this day but hasn't said yes yet.
        planned = list({row.person_id: row.person for row in rows_for(day, None, (Responder.Status.PROPOSED, Responder.Status.ASKED))}.values())
        found.append({"day": day, "primary": primary, "backup": backup, "planned": planned,
                      "covered": bool(primary) and bool(set(p.pk for p in backup) - set(p.pk for p in primary))})
    return {"days": found, "all": all(row["covered"] for row in found), "gaps": sum(not row["covered"] for row in found),
            "no_primary": sum(not row["primary"] for row in found),
            "no_backup": sum(bool(row["primary"]) and not (set(p.pk for p in row["backup"]) - set(p.pk for p in row["primary"])) for row in found)}


def promise_allowed(today=None):
    return coverage(today)["all"]


# ---- The queue --------------------------------------------------------------------------------------------------------

def cohorts_of(workspace):
    return set(m.Enrollment.objects.filter(member__identity_id=workspace.identity_id).values_list("cohort_id", flat=True))


def first_reply(post):
    """The first reply by someone other than the author, or None."""
    return (Comment.objects.filter(post=post, hidden=None).exclude(author_id=post.author_id).order_by("created")
            .select_related("author__identity__user").first())


def name_of(workspace):
    return (workspace.identity.user.get_full_name() or workspace.identity.email) if workspace else ""


def member_posts(since, until=None):
    from config.behaviour.populations import member_ids
    rows = Post.objects.filter(author_id__in=member_ids(), hidden=None, created__gte=since).defer("image")
    return rows.filter(created__lt=until) if until else rows


def queue(now=None):
    """Members' posts with no reply from anyone else, oldest first, with who should answer and how long they've waited."""
    now = now or timezone.now()
    today = timezone.localdate(now)
    away = away_ids(today)
    others = Comment.objects.filter(hidden=None, post=OuterRef("pk")).exclude(author_id=OuterRef("author_id"))
    posts = (member_posts(now - WINDOW).annotate(answered=Exists(others)).filter(answered=False)
             .select_related("author__identity__user").order_by("created"))
    items = []
    for post in posts:
        waited = now - post.created
        cohorts = cohorts_of(post.author)
        manual = ReplyAssignment.objects.filter(post=post).select_related("responder__identity__user", "by__identity__user").first()
        primary = on_duty(today, cohorts)
        backup = on_duty(today, cohorts, kind=Responder.Kind.BACKUP)
        owner, note = None, ""
        if manual and manual.responder_id not in away and manual.responder.active:
            owner = manual.responder
        elif manual:
            note = f"{name_of(manual.responder)} is away today, so it went back to the rota."
        if owner is None and primary:
            owner = primary[0]
        helpers = [person for person in backup if not owner or person.pk != owner.pk] if waited >= ESCALATE else []
        first = not Post.objects.filter(author_id=post.author_id, created__lt=post.created).exists()
        state = "overdue" if waited >= OVERDUE else "escalated" if waited >= ESCALATE else "new"
        items.append({
            "post": post, "author": post.author, "waited": waited, "hours": int(waited.total_seconds() // 3600),
            "first": first, "state": state, "owner": owner, "helpers": helpers, "manual": manual,
            "note": note or ("Nobody who has agreed to answer is on duty today." if owner is None else ""),
            "url": reverse("community-post", args=[post.pk]),
            "excerpt": " ".join(post.body.split())[:160],
        })
    return items


# ---- How fast, and by whom ---------------------------------------------------------------------------------------------

def report(start, end, now=None):
    """Members' posts made in [start, end): how many got a reply, how fast, and whether staff or members answered."""
    from config.behaviour.populations import staff_identities
    now = now or timezone.now()
    staff = staff_identities()
    rows = list(member_posts(start, end).select_related("author"))
    hours, by_staff, by_member, within, old_enough, unanswered_old, firsts, first_within, first_old = [], 0, 0, 0, 0, 0, 0, 0, 0
    responders = {}
    for post in rows:
        reply = first_reply(post)
        mature = now - post.created >= OVERDUE
        is_first = not Post.objects.filter(author_id=post.author_id, created__lt=post.created).exists()
        if mature:
            old_enough += 1
            if is_first:
                first_old += 1
        if reply:
            wait = (reply.created - post.created).total_seconds() / 3600
            hours.append(wait)
            if reply.author.identity_id in staff:
                by_staff += 1
            else:
                by_member += 1
            name = name_of(reply.author)
            responders[name] = responders.get(name, 0) + 1
            if mature and wait <= 24:
                within += 1
                if is_first:
                    first_within += 1
        elif mature:
            unanswered_old += 1
        firsts += is_first
    return {
        "posts": len(rows), "replied": len(hours), "median_hours": round(statistics.median(hours), 1) if hours else None,
        "within": within, "old_enough": old_enough, "unanswered_old": unanswered_old,
        "first_posts": firsts, "first_within": first_within, "first_old_enough": first_old,
        "by_staff": by_staff, "by_member": by_member,
        "responders": sorted(responders.items(), key=lambda item: -item[1])[:10],
    }


# ---- Telling responders (only when management turns it on) ----------------------------------------------------------

def notify(now=None):
    """One notice when a post is first waiting for someone on duty, and one to the backup after 12 hours."""
    from config.behaviour.features import feature
    from config.behaviour.record import once
    from .community import tell
    if not feature("reply_notify"):
        return 0
    sent = 0
    for item in queue(now):
        post = item["post"]
        if item["owner"] and once("reply_assigned", item["owner"], "post", post.pk, key=f"reply_assigned:{post.pk}"):
            tell(item["owner"], f"engage:reply-queue:{post.pk}", f"{name_of(item['author'])} is waiting for a first reply",
                 item["excerpt"], item["url"], target=post.pk)
            sent += 1
        for helper in item["helpers"]:
            if once("reply_escalated", helper, "post", post.pk, key=f"reply_escalated:{post.pk}:{helper.pk}"):
                tell(helper, f"engage:reply-queue:{post.pk}:backup", f"No reply yet after 12 hours: {name_of(item['author'])}",
                     item["excerpt"], item["url"], target=post.pk)
                sent += 1
    return sent


# ---- The page -----------------------------------------------------------------------------------------------------------

def access(request):
    """Management configures everything. Cohort coordinators and agreed responders see and work the queue."""
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    manage = (workspace.role == Role.MANAGEMENT and workspace.scope == Scope.ECOSYSTEM and not workspace.identity.development_only)
    coordinator = m.Cohort.objects.filter(coordinators=workspace).exists()
    responder = Responder.objects.filter(person=workspace, status=Responder.Status.CONFIRMED).exists()
    if not (manage or coordinator or responder):
        raise PermissionDenied
    return context, {"manage": manage, "assign": manage or coordinator}


def candidates():
    """Who can be put on the rota: staff, and members (peers who welcome newcomers), active, not test accounts."""
    from config.behaviour.populations import member_ids, test_identity_q
    staff = (RoleAssignment.objects.filter(active=True, role__in=(Role.MANAGEMENT, Role.AMBASSADOR)).exclude(test_identity_q())
             .select_related("identity__user").order_by("role", "identity__user__first_name"))
    peers = RoleAssignment.objects.filter(pk__in=member_ids()).select_related("identity__user").order_by("identity__user__first_name")
    return list(staff), list(peers)


def parse_day(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def page(request):
    from config.behaviour.features import feature
    context, can = access(request)
    actor = context["workspace"]
    if not feature("reply_queue") and not can["manage"]:
        raise PermissionDenied
    if request.method == "POST":
        return act(request, actor, can)
    tab = request.GET.get("tab", "queue")
    tab = tab if tab in ("queue", "rota", "report") else "queue"
    now = timezone.now()
    staff, peers = candidates()
    days = int(request.GET.get("days", "7")) if request.GET.get("days") in ("7", "14", "30") else 7
    return render(request, "engage/replies.html", {
        **context, "heading": "First replies", "active_nav": "Insights", "operations_page": True,
        "intro": "Members' posts that nobody has answered yet, who is answering them, and how fast.",
        "tab": tab, "can": can, "items": queue(now) if tab == "queue" else [], "coverage": coverage(),
        "rows": Responder.objects.select_related("person__identity__user", "cohort").order_by("-status", "starts")
        if tab == "rota" else [],
        "away": ResponderAway.objects.filter(ends__gte=timezone.localdate()).select_related("person__identity__user") if tab == "rota" else [],
        "report": report(now - timedelta(days=days), now, now) if tab == "report" else None, "days": days,
        "staff": staff, "peers": peers, "cohorts": m.Cohort.objects.all(), "kinds": Responder.Kind.choices,
        "statuses": Responder.Status.choices, "weekdays": list(enumerate(WEEKDAYS)), "today": timezone.localdate(),
        "promise_on": feature("reply_promise"), "notify_on": feature("reply_notify"),
    })


def act(request, actor, can):
    what = request.POST.get("do", "")
    back = reverse("reply-queue") + "?tab=" + ("queue" if what == "assign" else "rota")
    people = {row.pk: row for row in candidates()[0] + candidates()[1]}
    if what == "assign" and can["assign"]:
        post = get_object_or_404(Post, pk=request.POST.get("post"))
        person = people.get(int(request.POST.get("responder") or 0))
        if person is None:
            ReplyAssignment.objects.filter(post=post).delete()
            s.audit(actor, "reply_unassign", post.pk)
            messages.success(request, "It goes back to whoever the rota has on duty.")
        else:
            ReplyAssignment.objects.update_or_create(post=post, defaults={"responder": person, "by": actor,
                                                                          "reason": request.POST.get("reason", "")[:160], "assigned": timezone.now()})
            s.audit(actor, "reply_assign", post.pk, after={"responder": person.pk})
            messages.success(request, f"Handed to {name_of(person)}.")
        return redirect(back)
    if what == "away" and can["assign"]:
        person, starts, ends = people.get(int(request.POST.get("person") or 0)), parse_day(request.POST.get("starts")), parse_day(request.POST.get("ends"))
        if not person or not starts or not ends or ends < starts:
            messages.error(request, "Choose the person and the first and last day they're away.")
        else:
            row = ResponderAway.objects.create(person=person, starts=starts, ends=ends, note=request.POST.get("note", "")[:200], created_by=actor)
            s.audit(actor, "responder_away", row.pk, after={"person": person.pk, "starts": str(starts), "ends": str(ends)})
            messages.success(request, f"{name_of(person)} is marked away. Their posts go to whoever else is on duty.")
        return redirect(back)
    if not can["manage"]:
        raise PermissionDenied
    if what == "add":
        person = people.get(int(request.POST.get("person") or 0))
        starts, ends = parse_day(request.POST.get("starts")), parse_day(request.POST.get("ends")) if request.POST.get("ends") else None
        weekdays = "".join(sorted({d for d in request.POST.getlist("weekdays") if d in "0123456"}))
        kind = request.POST.get("kind") if request.POST.get("kind") in Responder.Kind.values else Responder.Kind.PRIMARY
        cohort = m.Cohort.objects.filter(pk=request.POST.get("cohort") or 0).first()
        if not person or not starts or not weekdays or (ends and ends < starts):
            messages.error(request, "Choose a person, the first day and at least one day of the week.")
            return redirect(back)
        # Always starts as proposed: nobody is on the rota until they have said yes.
        row = Responder.objects.create(person=person, kind=kind, cohort=cohort, weekdays=weekdays, starts=starts, ends=ends,
                                       note=request.POST.get("note", "")[:300], created_by=actor)
        s.audit(actor, "responder_add", row.pk, after={"person": person.pk, "kind": kind, "weekdays": weekdays, "starts": str(starts),
                                                       "ends": str(ends) if ends else "", "status": row.status})
        messages.success(request, f"Proposed {name_of(person)} as {row.get_kind_display().lower()}. Mark them Agreed once they say yes.")
        return redirect(back)
    if what == "status":
        row = get_object_or_404(Responder, pk=request.POST.get("row"))
        status = request.POST.get("status")
        if status in Responder.Status.values and status != row.status:
            before = row.status
            row.status = status
            row.save(update_fields=["status", "changed"])
            s.audit(actor, "responder_status", row.pk, before={"status": before}, after={"status": status})
            messages.success(request, f"{name_of(row.person)}: {row.get_status_display().lower()}.")
        return redirect(back)
    if what == "end-away":
        row = get_object_or_404(ResponderAway, pk=request.POST.get("row"))
        s.audit(actor, "responder_back", row.pk, before={"person": row.person_id, "starts": str(row.starts), "ends": str(row.ends)})
        row.delete()
        messages.success(request, "Marked back.")
        return redirect(back)
    messages.error(request, "That didn't work. Please try again.")
    return redirect(back)


# ---- Switch rota_answer: each person answers their own rota invitation on Home --------------------------------------
# Only the person named on a row can answer for it, and every answer is audited as theirs. Nobody is counted as agreed
# until they tap Yes themselves. "No thanks" ends it: the rota never asks again.

DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def days_of(weekdays):
    """'14' -> 'Tuesdays and Fridays'."""
    names = [DAY_NAMES[int(day)] + "s" for day in sorted(set(weekdays)) if day.isdigit() and int(day) < 7]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def next_duty(row, today):
    """The next day this row covers, today included."""
    for offset in range(7):
        day = today + timedelta(days=offset)
        if str(day.weekday()) in row.weekdays and day >= row.starts:
            return day
    return None


def my_rota(workspace, today=None):
    """For Home: an invitation waiting for this person's answer, or the days they've agreed to. None when there's neither."""
    from config.behaviour.features import for_web
    if not for_web("rota_answer"):
        return None
    today = today or timezone.localdate()
    rows = list(Responder.objects.filter(person=workspace, status__in=(Responder.Status.ASKED, Responder.Status.CONFIRMED))
                .filter(Q(ends__isnull=True) | Q(ends__gte=today)).order_by("pk"))
    asked = next((row for row in rows if row.status == Responder.Status.ASKED), None)
    agreed = [row for row in rows if row.status == Responder.Status.CONFIRMED]
    if not asked and not agreed:
        return None
    away = set(ResponderAway.objects.filter(person=workspace, ends__gte=today).values_list("starts", flat=True))
    card = {"asked": None, "agreed": []}
    if asked:
        card["asked"] = {"row": asked, "days": days_of(asked.weekdays), "others": [(str(n), DAY_NAMES[n]) for n in range(7)]}
    for row in agreed:
        day = next_duty(row, today)
        card["agreed"].append({"row": row, "days": days_of(row.weekdays), "next": day, "away": day in away,
                               "next_name": DAY_NAMES[day.weekday()] if day else "", "today": day == today})
    return card


def tell_team(row, what):
    from .community import tell
    for person in RoleAssignment.objects.filter(role=Role.MANAGEMENT, scope=Scope.ECOSYSTEM, active=True,
                                                identity__development_only=False).exclude(pk=row.person_id):
        tell(person, f"engage:rota-answer:{row.pk}:{row.status}:{person.pk}", f"{name_of(row.person)} {what}"[:160],
             "From their answer on Home. The rota is up to date.", reverse("reply-queue"), target=row.pk)


@login_required
@require_http_methods(["POST"])
def answer(request):
    """A person's own answer to their rota invitation, or Away / Stop for a day they've agreed to."""
    from config.behaviour.features import for_web
    context = workspace_context(request)
    workspace = context["workspace"]
    if not for_web("rota_answer"):
        raise PermissionDenied
    pk = request.POST.get("row", "")
    row = get_object_or_404(Responder, pk=int(pk) if pk.isdecimal() else 0, person=workspace)
    op, today, before = request.POST.get("op"), timezone.localdate(), {"status": row.status, "weekdays": row.weekdays}
    if row.status == Responder.Status.ASKED and op in ("yes", "day", "no"):
        if op == "day":
            day = request.POST.get("day", "")
            if not (day.isdigit() and int(day) < 7):
                messages.error(request, "Choose the day that suits you.")
                return redirect("dashboard")
            row.weekdays = day
        row.status = Responder.Status.DECLINED if op == "no" else Responder.Status.CONFIRMED
        row.save(update_fields=["status", "weekdays", "changed"])
        s.audit(workspace, "responder_status", row.pk, before=before, after={"status": row.status, "weekdays": row.weekdays}, reason="Their own answer on Home")
        if op == "no":
            tell_team(row, "said no thanks to the reply rota")
            messages.success(request, "That’s fine. Nobody will ask you again.")
        else:
            tell_team(row, f"will welcome new members on {days_of(row.weekdays)}")
            messages.success(request, f"Thank you. You’re welcoming new members on {days_of(row.weekdays)}. You can stop any time.")
    elif row.status == Responder.Status.CONFIRMED and op == "away":
        day = next_duty(row, today)
        if day and not ResponderAway.objects.filter(person=workspace, starts__lte=day, ends__gte=day).exists():
            away = ResponderAway.objects.create(person=workspace, starts=day, ends=day, note="Said on Home", created_by=workspace)
            s.audit(workspace, "responder_away", away.pk, after={"person": workspace.pk, "starts": str(day), "ends": str(day)}, reason="Their own answer on Home")
        if day:
            messages.success(request, f"Thanks for saying. This {DAY_NAMES[day.weekday()]} goes to the rest of the rota.")
    elif row.status == Responder.Status.CONFIRMED and op == "stop":
        row.status = Responder.Status.ENDED
        row.save(update_fields=["status", "changed"])
        s.audit(workspace, "responder_status", row.pk, before=before, after={"status": row.status}, reason="Their own answer on Home")
        tell_team(row, "stopped welcoming new members")
        messages.success(request, "Stopped. Thank you for welcoming people.")
    return redirect(reverse("dashboard") + "#m-rota")


def duty_list(workspace, now=None, limit=5):
    """Switch rota_answer: for someone agreed and on duty today, the posts still waiting for a first reply, oldest first.
    None when they aren't on today."""
    from config.behaviour.features import for_web
    if not for_web("rota_answer"):
        return None
    now = now or timezone.now()
    today = timezone.localdate(now)
    if workspace.pk in away_ids(today) or not any(row.person_id == workspace.pk for row in rows_for(today)):
        return None
    items = [item for item in queue(now) if item["author"].pk != workspace.pk][:limit]
    for item in items:
        hours = item["hours"]
        item["name"] = name_of(item["author"])
        item["ago"] = "less than an hour ago" if hours < 1 else "1 hour ago" if hours == 1 else f"{hours} hours ago"
    return items
