"""The Engagement page, the switches for the emails, and the small requests that record visits and clicks."""
import json
from collections import defaultdict
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST, require_safe

from config.accounts.models import Role, Scope
from config.dashboard.layout import workspace_context
from config.guide.models import PageGuide

from . import jobs
from .emails import GO_SALT, STOP_SALT, member_email, setup_email
from .models import Email, Switch, Unsubscribe, Visit

LONGEST_VISIT = 4 * 60 * 60


def local_path(path):
    return isinstance(path, str) and path.startswith("/") and not path.startswith("//") and "\\" not in path and len(path) <= 300


# ---- Recording visits -----------------------------------------------------------------------------------------------

def device_of(agent):
    """phone, tablet or computer, read from the browser's description, which is then thrown away."""
    agent = (agent or "").lower()
    if not agent:
        return ""
    if "ipad" in agent or "tablet" in agent or ("android" in agent and "mobile" not in agent):
        return "tablet"
    if "mobi" in agent or "iphone" in agent or "android" in agent:
        return "phone"
    return "computer"


@login_required
@require_POST
def visit(request):
    context = workspace_context(request)
    if context is None:
        return JsonResponse({"error": "No workspace"}, status=403)
    try:
        data = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "Unreadable"}, status=400)
    path = str(data.get("path", ""))[:300]
    if not local_path(path):
        return JsonResponse({"error": "Not a page on this site"}, status=400)
    row = Visit.objects.create(workspace=context["workspace"], path=path, page=str(data.get("page", ""))[:60],
                               title=str(data.get("title", ""))[:160], source=str(request.session.pop("engage_source", ""))[:16],
                               device=device_of(request.META.get("HTTP_USER_AGENT", "")))
    return JsonResponse({"id": row.pk})


@login_required
@require_POST
def visit_time(request, pk):
    """How long someone has been active on the page. Sent every minute and when they leave, so it only ever grows."""
    row = Visit.objects.filter(pk=pk, workspace__identity__user=request.user).first()
    if row is None:
        return JsonResponse({"error": "Unknown visit"}, status=404)
    raw = request.POST.get("seconds")
    if raw is None:
        try:
            raw = json.loads(request.body or b"{}").get("seconds")
        except ValueError:
            raw = None
    try:
        seconds = int(raw)
    except (TypeError, ValueError):
        return JsonResponse({"error": "Seconds missing"}, status=400)
    # Never more than the time since the page opened, and never more than four hours for one page.
    elapsed = int((timezone.now() - row.started).total_seconds()) + 5
    seconds = max(0, min(seconds, elapsed, LONGEST_VISIT))
    if seconds > row.seconds:
        Visit.objects.filter(pk=row.pk, seconds__lt=seconds).update(seconds=seconds)
    return JsonResponse({"ok": True})


# ---- Links in the emails --------------------------------------------------------------------------------------------

@never_cache
@require_GET
def go(request, token):
    """Every button in these emails comes here first: note the click, then open the page."""
    try:
        email_id, path = signing.loads(token, salt=GO_SALT)
    except (signing.BadSignature, ValueError, TypeError):
        return redirect("dashboard")
    if not local_path(path):
        return redirect("dashboard")
    email = Email.objects.filter(pk=email_id).only("pk", "kind", "clicked").first() if email_id else None
    if email:
        if email.clicked is None:
            Email.objects.filter(pk=email.pk, clicked=None).update(clicked=timezone.now())
        request.session["engage_source"] = email.kind
    return redirect(path)


@never_cache
@csrf_exempt
@require_http_methods(["GET", "POST"])
def stop(request, token):
    """Stop one kind of these emails. Signed, so it works without signing in, and mail apps can use it in one click."""
    try:
        found = signing.loads(token, salt=STOP_SALT)
    except (signing.BadSignature, ValueError, TypeError):
        raise Http404
    if isinstance(found, list) and len(found) == 3 and found[0] == "intake":
        return stop_intake(request, token, found[1])
    try:
        workspace_id, kind = found
    except (ValueError, TypeError):
        raise Http404
    if kind == "pause":
        return pause(request, token, workspace_id)
    if kind not in Email.Kind.values:
        raise Http404
    noun = dict(Email.Kind.choices)[kind].lower()
    if request.method == "POST" and request.POST.get("again"):
        Unsubscribe.objects.filter(workspace_id=workspace_id, kind=kind).delete()
    elif request.method == "POST":
        Unsubscribe.objects.get_or_create(workspace_id=workspace_id, kind=kind)
    done = Unsubscribe.objects.filter(workspace_id=workspace_id, kind=kind).exists()
    if done:
        state, message = "Done: no more of these emails", f"You won't get the “{noun}” email any more. Reminders about your own tasks and meetings still arrive."
    elif request.method == "POST":
        state, message = "You'll get these emails again", f"We'll send you the “{noun}” email again."
    else:
        state, message = f"Stop the “{noun}” email?", "You can turn it back on from this page at any time."
    return render(request, "engage/stop.html", {"state": state, "message": message, "done": done, "token": token})


# "Pause my emails" (the plan's fix 6b): everything but the weekly summary stops, until they turn it back on here. Reminders
# about their own tasks and meetings are separate and still arrive. The same opt-out rows as "Stop", one per kind.
PAUSED = (Email.Kind.QUIET, Email.Kind.REPLIES, Email.Kind.NEWS, Email.Kind.ALERT, Email.Kind.PERSONAL)


def pause(request, token, workspace_id):
    if request.method == "POST" and request.POST.get("again"):
        Unsubscribe.objects.filter(workspace_id=workspace_id, kind__in=PAUSED).delete()
    elif request.method == "POST":
        for kind in PAUSED:
            Unsubscribe.objects.get_or_create(workspace_id=workspace_id, kind=kind)
    done = Unsubscribe.objects.filter(workspace_id=workspace_id, kind__in=PAUSED).count() == len(PAUSED)
    if done:
        state, message = "Paused", "You’ll only get the weekly summary, and reminders about your own tasks and meetings. Come back whenever suits you."
    elif request.method == "POST":
        state, message = "Your emails are back on", "We’ll send you DigiNorth emails again."
    else:
        state, message = "Pause your DigiNorth emails?", ("You’ll still get the weekly summary, and reminders about your own tasks and meetings. "
                                                          "You can turn the rest back on from this page at any time.")
    return render(request, "engage/stop.html", {"state": state, "message": message, "done": done, "token": token,
                                                "go": "Pause my emails", "back": "Turn my emails back on"})


def stop_intake(request, token, intake_id):
    """Someone approved without an account stops the activity emails. Kept on the outreach opt-out list, by address."""
    from config.operations.models import OutreachOptOut
    from config.people.models import ApplicantIntake
    intake = ApplicantIntake.objects.filter(pk=intake_id).first()
    if intake is None:
        raise Http404
    address = intake.email.lower()
    if request.method == "POST" and request.POST.get("again"):
        OutreachOptOut.objects.filter(email__iexact=address).delete()
    elif request.method == "POST":
        OutreachOptOut.objects.get_or_create(email=address)
    done = OutreachOptOut.objects.filter(email__iexact=address).exists()
    if done:
        state, message = "Done: no more of these emails", "You won't get DigiNorth activity emails any more."
    elif request.method == "POST":
        state, message = "You'll get these emails again", "We'll send you DigiNorth activity emails again."
    else:
        state, message = "Stop DigiNorth activity emails?", "You can turn them back on from this page at any time."
    return render(request, "engage/stop.html", {"state": state, "message": message, "done": done, "token": token})


# ---- Browser alerts while DigiNorth is open in a tab ----------------------------------------------------------------

@never_cache
@login_required
@require_GET
def alerts(request):
    """What is new for the signed-in person since the numbers the page last saw: unread notices and posts by others.

    The page asks every minute or two and shows a browser alert for each new thing when its tab is in the background."""
    from django.db.models import Max
    from config.operations.policies import visible_notices
    from .emails import snippet
    from .news import local_link
    from .points import name_of, posts_for
    context = workspace_context(request)
    if context is None:
        return JsonResponse({"error": "No workspace"}, status=403)
    workspace = context["workspace"]

    def number(key):
        try:
            return max(0, int(request.GET.get(key, 0)))
        except (TypeError, ValueError):
            return 0
    # No numbers yet means the page has just opened: it only learns where things stand, so nothing old is announced.
    after_notice, after_post = number("n"), (number("p") if "p" in request.GET else None)
    notices = visible_notices(workspace)
    items = [{"id": f"n{row.pk}", "title": row.title, "body": snippet(row.body, 120),
              "link": row.link if local_link(row.link) else reverse("operations:inbox")}
             for row in notices if row.pk > after_notice][:4]
    visible_posts = posts_for(workspace).filter(hidden=None)
    if after_post is not None:
        fresh = (visible_posts.filter(pk__gt=after_post, created__gte=timezone.now() - timedelta(days=1))
                 .exclude(author__identity=workspace.identity).select_related("author__identity__user").order_by("-pk")[:3])
        items += [{"id": f"p{row.pk}", "title": f"{name_of(row.author)} posted on DigiNorth", "body": snippet(row.body, 120),
                   "link": reverse("community-post", args=[row.pk])} for row in fresh]
    return JsonResponse({"unread": len(notices), "items": items,
                         "n": workspace.operations_notices.aggregate(top=Max("pk"))["top"] or 0,
                         "p": visible_posts.aggregate(top=Max("pk"))["top"] or 0})


@require_GET
def alerts_worker(request):
    """The small background script that lets phones show DigiNorth alerts. It only shows alerts and opens links."""
    script = """self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL((event.notification.data && event.notification.data.url) || "/dashboard/", self.location.origin);
  if (url.origin !== self.location.origin) return;
  event.waitUntil((async () => {
    const open = await self.clients.matchAll({type: "window", includeUncontrolled: true});
    const tab = open.find((client) => new URL(client.url).origin === self.location.origin);
    if (tab) { await tab.focus(); tab.postMessage({diginorthGo: url.href}); return; }
    await self.clients.openWindow(url.href);
  })());
});
"""
    response = HttpResponse(script, content_type="text/javascript; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    return response


# ---- The Engagement page --------------------------------------------------------------------------------------------

def manager(request):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    if workspace.role != Role.MANAGEMENT or workspace.scope != Scope.ECOSYSTEM or workspace.identity.development_only:
        raise PermissionDenied
    return context


def page_names():
    names = dict(PageGuide.objects.filter(role__in=["", "member"]).order_by("role").values_list("key", "title"))
    names.update({"home": "Home page", "mail": "Mail", "open-projects": "Projects to join", "people": "My profile",
                  "community-feed": "Community feed", "community-post": "A community post", "members": "Members",
                  "member-card": "A member's card", "challenges": "Challenges", "challenge": "A challenge"})
    return names


@never_cache
@login_required
@require_GET
def engagement(request):
    context = manager(request)
    period = request.GET.get("period", "7")
    period = period if period in ("7", "30") else "7"
    days = int(period)
    now = timezone.now()
    since = now - timedelta(days=days)
    people = list(jobs.members())
    by_id = {w.pk: w for w in people}
    per = defaultdict(lambda: {"days": set(), "seconds": 0, "visits": 0, "last": None})
    pages = defaultdict(lambda: [0, 0])
    from_email = 0
    for workspace_id, started, seconds, page, source in (Visit.objects.filter(workspace_id__in=by_id, started__gte=since)
                                                          .values_list("workspace_id", "started", "seconds", "page", "source")):
        row = per[workspace_id]
        row["days"].add(timezone.localtime(started).date())
        row["seconds"] += seconds
        row["visits"] += 1
        pages[page or "other"][0] += seconds
        pages[page or "other"][1] += 1
        from_email += bool(source)
    last = {w.pk: jobs.last_seen(w) for w in people}
    away = [w for w in people if not last[w.pk] or last[w.pk] < now - timedelta(days=7)]
    visitors = [pk for pk in per if per[pk]["visits"]]
    total_minutes = sum(per[pk]["seconds"] for pk in visitors) // 60
    returning = sum(1 for pk in visitors if len(per[pk]["days"]) >= 2)

    today = timezone.localdate()
    chart = []
    for back in range(days - 1, -1, -1):
        day = today - timedelta(days=back)
        chart.append((f"{day.day} {day:%b}", sum(1 for pk in visitors if day in per[pk]["days"])))

    names = page_names()
    top_pages = sorted(((names.get(key, key.replace("-", " ").capitalize()), seconds // 60, count) for key, (seconds, count) in pages.items()),
                       key=lambda item: (-item[1], -item[2]))[:8]

    latest = {}
    for email in Email.objects.filter(workspace_id__in=by_id).exclude(status=Email.Status.SKIPPED).order_by("created"):
        latest[email.workspace_id] = email
    show = request.GET.get("show", "")
    rows = []
    for workspace in people:
        found = per.get(workspace.pk, {"days": set(), "seconds": 0, "visits": 0})
        rows.append({"name": workspace.identity.user.get_full_name() or workspace.identity.email, "last": last[workspace.pk],
                     "days": len(found["days"]), "minutes": found["seconds"] // 60, "visits": found["visits"],
                     "email": latest.get(workspace.pk), "away": workspace in away})
    if show == "away":
        rows = [row for row in rows if row["away"]]
    rows.sort(key=lambda row: (row["last"] is None, -(row["last"].timestamp() if row["last"] else 0)))

    emails = Email.objects.filter(created__gte=since)
    switches = {row.key: row for row in Switch.objects.select_related("changed_by__identity__user")}
    kinds = []
    for key, (name, text) in jobs.SWITCHES.items():
        sent = emails.filter(kind=key) if key != "reminders" else None
        counts = sent.aggregate(written=Count("pk", filter=~Q(status=Email.Status.SKIPPED)),
                                sent=Count("pk", filter=Q(status__in=[Email.Status.ACCEPTED, Email.Status.DELIVERED])),
                                clicked=Count("pk", filter=Q(clicked__isnull=False))) if sent is not None else None
        kinds.append({"key": key, "name": name, "text": text, "switch": switches.get(key), "counts": counts,
                      "preview": key in ("weekly", "quiet", "news")})
    from config.operations.models import Notice
    kinds[0]["reminders"] = Notice.objects.filter(event_key__startswith="reminder:", created__gte=since).count()

    waiting = list(jobs.not_set_up())
    reminded = {}
    for email in Email.objects.filter(kind=Email.Kind.SETUP, intake__in=waiting).order_by("created"):
        reminded[email.intake_id] = email
    from .delivery import unreachable
    setup_rows = [{"intake": intake, "email": reminded.get(intake.pk), "bounced": unreachable(intake.email)} for intake in waiting]
    can_remind = sum(1 for row in setup_rows if not row["bounced"] and not (row["email"] and row["email"].created >= now - timedelta(days=7)))

    stats = [("Members who visited", f"{len(visitors)} of {len(people)}", "users", ""),
             ("Came back on 2 or more days", returning, "calendar-check", ""),
             ("Active minutes per visitor", total_minutes // len(visitors) if visitors else 0, "timer", ""),
             ("Visits from these emails", from_email, "mail", ""),
             ("Away for 7 days or more", len(away), "circle-alert", "?show=away&period=" + period)]
    from config.mobile.activity import summary
    app = summary(since, list(by_id))
    stats.append(("Members who used the phone app", app["members"], "users", ""))
    first_visit = Visit.objects.order_by("started").values_list("started", flat=True).first()
    return render(request, "engage/engagement.html", {
        **context, "heading": "Engagement", "active_nav": "Insights", "operations_page": True,
        "intro": "Who comes to DigiNorth, how long they stay and what brings them back.",
        "period": period, "metrics": stats, "chart": chart, "top_pages": top_pages, "rows": rows, "show": show,
        "kinds": kinds, "setup_rows": setup_rows, "can_remind": can_remind, "first_visit": first_visit,
        "preview_people": people, "app": app,
    })


@login_required
@require_POST
def switch(request, key):
    context = manager(request)
    if key not in jobs.SWITCHES:
        raise Http404
    on = request.POST.get("on") == "1"
    row, _ = Switch.objects.get_or_create(key=key)
    row.on, row.changed_by = on, context["workspace"]
    row.save()
    name = jobs.SWITCHES[key][0]
    if on:
        when = {"weekly": " The next ones go out on Monday from 8 am.", "quiet": " They go out between 9 am and 7 pm.",
                "reminders": " They start within ten minutes.", "replies": " They go out between 9 am and 8 pm, at most one a day.",
                "alerts": " They go out 15 minutes after something happens, between 7 am and 9 pm.",
                "rhythm": " Questions open on the days their teams scheduled."}.get(key, "")
        messages.success(request, f"{name} is on.{when}")
    else:
        messages.success(request, f"{name} is off. Nothing more of this kind will be written.")
    return redirect(reverse("engagement") + "#emails")


@login_required
@require_POST
def remind_setup(request):
    context = manager(request)
    written, skipped = jobs.setup_reminders(context["workspace"])
    if written:
        messages.success(request, f"{written} setup reminder{'s' if written != 1 else ''} written. They go out within ten minutes; "
                                  "each has a new link that works for seven days.")
    else:
        messages.info(request, "Nobody to remind: everyone left was reminded in the last seven days or their address bounced.")
    return redirect(reverse("engagement") + "#setup")


@never_cache
@login_required
@require_GET
def preview(request, kind):
    """Exactly what one person would get, with working links that are not counted as clicks."""
    context = manager(request)
    now = timezone.now()
    if kind == "setup":
        intake = get_object_or_404(jobs.not_set_up(), pk=request.GET.get("intake"))
        content = setup_email(intake, 0, reverse("index"))
        who = intake.name
    elif kind in ("weekly", "quiet"):
        workspace = get_object_or_404(jobs.members(), pk=request.GET.get("member"))
        seen = jobs.last_seen(workspace) or now - timedelta(days=7)
        content = member_email(workspace, kind, 0, since=now - timedelta(days=7) if kind == "weekly" else seen, last_seen=seen)
        who = workspace.identity.user.get_full_name() or workspace.identity.email
    elif kind == "news":
        from .news import LOOK_BACK, launch_email, news_email
        workspace = get_object_or_404(jobs.members(), pk=request.GET.get("member"))
        since = max([moment for moment in (jobs.last_seen(workspace), now - LOOK_BACK) if moment])
        content = news_email(workspace, 0, since, now) or launch_email(workspace, 0)
        who = workspace.identity.user.get_full_name() or workspace.identity.email
    else:
        raise Http404
    return render(request, "engage/preview.html", {**context, "heading": "Email preview", "active_nav": "Insights", "operations_page": True,
                                                   "intro": f"What {who} would get.", "content": content, "kind": kind})


@never_cache
@login_required
@require_safe
def open_notice(request, pk):
    """Open a notification from a link (Home, an alert email). It is marked read only now, when the signed-in person opens
    it: sending or previewing the email never does. Someone signed out is asked to sign in first and comes back here."""
    from config.dashboard.layout import workspace_context
    from config.operations import models as m
    from config.operations import policies as p
    context = workspace_context(request)
    if context is None:
        raise Http404
    workspace = context["workspace"]
    item = get_object_or_404(workspace.operations_notices, pk=pk)
    if item.read is None:
        item.read = timezone.now()
        item.save(update_fields=["read"])
    local = item.link.startswith("/") and not item.link.startswith("//")
    if item.kind == "community":
        return redirect(item.link if local else reverse("community-feed"))
    if item.kind in p.KINDS and p.records(workspace, item.kind).filter(pk=item.target).exists():
        if item.kind == "member" and local:
            return redirect(item.link)
        if item.kind == "task":
            # A member's own task opens their writing page (switch work_links); everyone else gets the record page.
            from .drafts import member_task_link
            url = member_task_link(workspace, p.records(workspace, "task").get(pk=item.target))
            if url:
                return redirect(url)
        return redirect("operations:detail", kind=item.kind, pk=item.target)
    return redirect("operations:inbox")


@login_required
@require_POST
def home_tap(request):
    """Switch for_you_today: which Home block someone tapped. Only the block's name is kept, never what is in it."""
    from config.behaviour.features import for_web
    from config.behaviour.models import Event
    from config.behaviour.record import once
    from config.dashboard.member_home import HOME_BLOCKS
    context = workspace_context(request)
    block = request.POST.get("block", "")
    if context is None or not for_web("for_you_today") or block not in HOME_BLOCKS:
        return JsonResponse({"error": "Not recorded"}, status=400)
    workspace = context["workspace"]
    if Event.objects.filter(kind="home_tap", workspace=workspace, at__gte=timezone.now() - timedelta(hours=1)).count() < 60:
        once("home_tap", workspace, "home", None, detail=block)
    return JsonResponse({"ok": True})
