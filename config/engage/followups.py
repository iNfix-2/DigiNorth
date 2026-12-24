"""What is stopping members from taking part, as queues the team works through (from the member-return brief).

Finish setup · No return · Access issue · Feedback needed · Project lead unavailable · Needs review · Orientation.
Each row says who or what, the issue, how long it has waited, who owns it, the next action and the follow-up date.
Contact outside DigiNorth (a call, WhatsApp) is logged by hand as an OutreachNote. It counts as contact, never as taking
part. Personal emails go only after the team previews the list and the words and confirms. Nothing is sent by itself.
"""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Max, Min
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from config.accounts.models import SignInLink
from config.operations import models as m
from config.people.models import Membership

from . import delivery, jobs
from .emails import first_name, frame, member_footer, member_footer_text, plain_text, site
from .models import Answer, Change, Comment, Contribution, Email, JoinRequest, Opening, OutreachNote, Post, Visit
from .views import manager

QUEUES = (("setup", "Finish setup"), ("noreturn", "No return"), ("access", "Access issue"), ("feedback", "Feedback needed"),
          ("lead", "Project lead unavailable"), ("review", "Needs review"), ("orientation", "Orientation"))
OUTREACH = ("Hi {first_name}, it's John from DigiNorth. What's one problem you wish someone would solve at school or in your "
            "community? One sentence is enough. You can reply here, even if you haven't signed in. I'll help you find someone "
            "to explore it with.")
SHARED = ("post", "entry", "answer")   # first contributions someone should answer (not drafts, not replies to others)


def name_of(workspace):
    return workspace.identity.user.get_full_name() or workspace.identity.email


def approved_at(workspace):
    return (Membership.objects.filter(identity=workspace.identity, scope=workspace.scope).aggregate(at=Min("activated_at"))["at"]
            or workspace.identity.user.date_joined)


def notes_by_member():
    found = {}
    for note in OutreachNote.objects.select_related("by__identity__user").order_by("created"):
        found[(note.member_id, note.issue)] = note
    return found


def row(issue, who, waiting_since, owner, action, url, member=None, detail=""):
    return {"issue": issue, "who": who, "since": waiting_since, "owner": owner, "action": action, "url": url,
            "member": member, "detail": detail}


def queues(now=None):
    """{queue key: [rows]} built from the records as they are now."""
    from .questions import active_recently
    now = now or timezone.now()
    found = {key: [] for key, _ in QUEUES}
    for intake in jobs.not_set_up():
        approval = intake.approval
        found["setup"].append(row("setup", intake.name or intake.email, approval.approved_at, name_of(approval.actor) if approval.actor_id else "",
                                  "Preview setup message", reverse("engage-preview", args=["setup"]) + f"?intake={intake.pk}",
                                  detail=intake.email))
    for workspace in jobs.members():
        start = approved_at(workspace)
        login = workspace.identity.user.last_login
        visited = Visit.objects.filter(workspace=workspace, started__gte=start).exists()
        if not visited and (login is None or login < start):
            found["noreturn"].append(row("noreturn", name_of(workspace), start, "", "Review personal outreach",
                                         reverse("return-outreach") + f"?member={workspace.pk}", member=workspace))
    week = now - timedelta(days=7)
    stuck = (SignInLink.objects.filter(created__gte=week, used=None, expires__lt=now).select_related("user")
             .values("user").annotate(last=Max("created")))
    from config.accounts.models import EmailIdentity
    for item in stuck:
        identity = EmailIdentity.objects.filter(user_id=item["user"]).select_related("user").first()
        if identity and not (identity.user.last_login and identity.user.last_login > item["last"]):
            workspace = jobs.members().filter(identity=identity).first()
            found["access"].append(row("access", identity.user.get_full_name() or identity.email, item["last"], "",
                                       "Resolve access", reverse("return-outreach") + (f"?member={workspace.pk}&issue=access" if workspace else ""),
                                       member=workspace, detail="Asked for a sign-in link that was never used"))
    from config.guide.models import GuideEvent
    for event in GuideEvent.objects.filter(kind="report", created__gte=now - timedelta(days=14)).select_related("identity__user").order_by("-created")[:30]:
        workspace = jobs.members().filter(identity=event.identity).first() if event.identity_id else None
        who = event.identity.user.get_full_name() or event.identity.email if event.identity_id else "Someone signed out"
        found["access"].append(row("access", who, event.created, "", "Resolve access",
                                   reverse("return-outreach") + (f"?member={workspace.pk}&issue=access" if workspace else ""),
                                   member=workspace, detail=f"Reported a problem: {event.detail[:120]}"))
    for workspace_id, first in (Contribution.objects.filter(kind__in=SHARED).values("workspace").annotate(first=Min("at"))
                                .values_list("workspace", "first")):
        if first > now - timedelta(hours=24):
            continue
        contribution = Contribution.objects.filter(workspace_id=workspace_id, kind__in=SHARED, at=first).select_related("workspace__identity__user").first()
        if contribution and not answered(contribution, within=None):
            found["feedback"].append(row("feedback", name_of(contribution.workspace), contribution.at, "", "Assign responder",
                                         link_for(contribution), member=contribution.workspace,
                                         detail=f"First {contribution.kind} has had no useful reply"))
    for opening in Opening.objects.filter(closed=None).select_related("project__lead__identity__user", "backup__identity__user"):
        project = opening.project
        pending = JoinRequest.objects.filter(project=project, decided=None, created__lte=now - timedelta(hours=48))
        if pending.exists() or not active_recently(project.lead, now):
            oldest = pending.order_by("created").first()
            found["lead"].append(row("lead", project.title, oldest.created if oldest else None, name_of(project.lead),
                                     "Assign backup or pause", reverse("open-projects") + "#manage",
                                     detail=f"{pending.count()} request(s) waiting over 2 days" if pending.exists() else "Lead hasn't been around for 2 weeks"))
    for task in (m.Task.objects.filter(demo=False, status__in=(m.Task.Status.SUBMITTED, m.Task.Status.REVIEW))
                 .select_related("assignee__identity__user", "reviewer__identity__user")):
        handed = task.submissions.aggregate(at=Max("created"))["at"]
        found["review"].append(row("review", name_of(task.assignee), handed, name_of(task.reviewer) if task.reviewer_id else "Unassigned",
                                   "Open submission", reverse("operations:detail", args=["task", task.pk]), detail=task.title))
    from config.people.models import Requirement
    from config.people.onboarding import is_available
    for requirement in Requirement.objects.filter(source=Requirement.Source.ORIENTATION):
        if not is_available(requirement):
            found["orientation"].append(row("orientation", requirement.title, None, "", "Fix requirement",
                                            reverse("people:index"), detail="No session or material yet, so members can't complete it"))
    notes = notes_by_member()
    for key, rows in found.items():
        for item in rows:
            note = notes.get((item["member"].pk, key)) if item["member"] else None
            item["note"] = note
            item["follow_up"] = note.follow_up if note else None
            if note and not item["owner"]:
                item["owner"] = name_of(note.by)
        rows.sort(key=lambda item: item["since"] or now)
    return found


def answered(contribution, within=timedelta(hours=24)):
    """Did a first shared contribution get a useful reply (in time)? Self-replies never count."""
    end = contribution.at + within if within else None
    if contribution.object_type == "post":
        replies = Comment.objects.filter(post_id=contribution.object_id, hidden=None).exclude(author_id=contribution.workspace_id)
        useful = replies.filter(useful__isnull=False) | replies.filter(author__role="management")
        return useful.filter(created__lte=end).exists() if end else useful.exists()
    if contribution.object_type == "question":
        answer = Answer.objects.filter(question_id=contribution.object_id, member_id=contribution.workspace_id).first()
        changes = Change.objects.filter(question_id=contribution.object_id, created__gte=answer.created if answer else contribution.at)
        return changes.filter(created__lte=end).exists() if end else changes.exists()
    return True


def link_for(contribution):
    if contribution.object_type == "post":
        return reverse("community-post", args=[contribution.object_id])
    if contribution.object_type == "question":
        return reverse("question-review", args=[contribution.object_id])
    if contribution.object_type == "comment":
        post = Comment.objects.filter(pk=contribution.object_id).values_list("post_id", flat=True).first()
        return reverse("community-post", args=[post]) + f"#comment-{contribution.object_id}" if post else reverse("community-feed")
    return reverse("engagement")


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def board(request):
    context = manager(request)
    if request.method == "POST":
        member = get_object_or_404(jobs.members(), pk=request.POST.get("member"))
        issue = request.POST.get("issue", "")
        if issue not in dict(QUEUES) or request.POST.get("channel") not in OutreachNote.Channel.values:
            messages.error(request, "Choose how you got in touch.")
        else:
            day = request.POST.get("follow_up", "")
            OutreachNote.objects.create(member=member, issue=issue, channel=request.POST["channel"], note=request.POST.get("note", "")[:300],
                                        replied=request.POST.get("replied") == "1", follow_up=day or None, by=context["workspace"])
            messages.success(request, f"Noted for {name_of(member)}. It counts as contact, not as taking part.")
        return redirect(reverse("return-queues") + f"?show={issue}")
    found = queues()
    show = request.GET.get("show", "noreturn")
    show = show if show in found else "noreturn"
    return render(request, "engage/followups.html", {
        **context, "heading": "Participation follow-ups", "active_nav": "Insights", "operations_page": True,
        "intro": "What is stopping members from taking part, and who is following it up.",
        "tabs": [(key, label, len(found[key])) for key, label in QUEUES], "show": show, "rows": found[show],
        "channels": OutreachNote.Channel.choices, "today": timezone.localdate(),
    })


def outreach_email(workspace, text):
    hello = escape(text.format(first_name=first_name(workspace) or "there"))
    body = f'<tr><td style="padding:4px 28px 4px;font-size:16px;line-height:1.6;color:#41516a">{hello}</td></tr>'
    title = "A quick question from DigiNorth"
    button = ("Open DigiNorth", site(reverse("dashboard")))
    plain = text.format(first_name=first_name(workspace) or "there")
    return (title, frame(title, "", body, button, member_footer(workspace, "personal"), preheader=plain[:110]),
            plain_text(title, plain, [], button, member_footer_text(workspace, "personal")))


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def outreach(request):
    """Preview the people and the words, leave anyone out, confirm, then send. Never automatic."""
    context = manager(request)
    now = timezone.now()
    found = queues(now)
    issue = request.GET.get("issue") or request.POST.get("issue") or "noreturn"
    issue = issue if issue in ("noreturn", "access") else "noreturn"
    recent = set(Email.objects.filter(kind=Email.Kind.PERSONAL, created__gte=now - timedelta(days=7)).values_list("workspace_id", flat=True)) | set(
        OutreachNote.objects.filter(created__gte=now - timedelta(days=7)).values_list("member_id", flat=True))
    people = [item["member"] for item in found[issue] if item["member"]]
    chosen = request.GET.get("member")
    if chosen:
        people = [person for person in people if str(person.pk) == chosen] or people
    audience = [{"member": person, "contacted": person.pk in recent} for person in people]
    text = request.POST.get("text", OUTREACH)[:900]
    if request.method == "POST":
        if request.POST.get("confirm") != "1":
            messages.error(request, "Tick the box to confirm before sending.")
        elif "{first_name}" not in text and "{first_name" in text:
            messages.error(request, "Check the {first_name} placeholder.")
        else:
            picked = set(request.POST.getlist("send"))
            sent = 0
            week = f"{timezone.localtime(now):%G-W%V}"
            for item in audience:
                person = item["member"]
                if str(person.pk) not in picked or item["contacted"] or delivery.unsubscribed(person, Email.Kind.PERSONAL):
                    continue
                row_ = delivery.queue(Email.Kind.PERSONAL, f"personal:{person.pk}:{week}", person.identity.email,
                                      lambda pk, w=person: outreach_email(w, text), workspace=person, queued_by=context["workspace"])
                sent += bool(row_)
            messages.success(request, f"{sent} personal email{'s' if sent != 1 else ''} written. They go out within ten minutes.")
            return redirect(reverse("return-queues") + f"?show={issue}")
    sample = outreach_email(audience[0]["member"], text) if audience else None
    return render(request, "engage/outreach.html", {
        **context, "heading": "Personal outreach", "active_nav": "Insights", "operations_page": True,
        "intro": "Check who it goes to and what it says. People contacted in the last week are left out.",
        "audience": audience, "text": text, "sample": sample, "issue": issue,
    })
