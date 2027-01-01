from functools import wraps
import base64
import hashlib
import hmac
import json
from datetime import date
from zoneinfo import ZoneInfo

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from django.views.decorators.csrf import csrf_exempt

from config.accounts.models import Role
from config.dashboard.layout import workspace_context
from config.people.access import visible_members
from config.people.models import Invitation
from config.people.rows import member_row
from config.people.selectors import search_people

from . import models as m, policies as p
from .screens import DESCRIPTIONS, KIND_NAMES, calendar_grid, in_order, listings, nothing_yet, record_row, record_title
from .details import describe
from .reporting import insights


def workspace_page(view):
    @never_cache
    @login_required
    @wraps(view)
    def checked(request, *args, **kwargs):
        context = workspace_context(request)
        if context is None:
            return render(request, "accounts/no_workspace.html", status=403)
        context.update(operations_page=True, operations_demo=context["workspace"].identity.development_only)
        with timezone.override(ZoneInfo("Africa/Lagos")):
            return view(request, context, *args, **kwargs)
    return checked


def chosen_day(request):
    """The date picked on the calendar, or None."""
    try:
        return date.fromisoformat(request.GET.get("day", ""))
    except ValueError:
        return None


@workspace_page
@require_safe
def index(request, context, module):
    if module not in p.MODULES:
        raise Http404
    workspace = context["workspace"]
    context.update(heading=p.MODULES[module], active_nav=p.MODULES[module], module=module,
                   intro=DESCRIPTIONS[module][workspace.role])
    if module == "insights":
        return insights(request, context)
    if workspace.role == Role.MEMBER and not request.GET:
        from config.dashboard.member_pages import PAGES as MEMBER_PAGES
        if module in MEMBER_PAGES:
            return MEMBER_PAGES[module](request, context)
    tabs, metrics, side, actions = listings(workspace, module)
    tab = request.GET.get("tab", next(iter(tabs)))
    if tab not in tabs:
        raise Http404
    _, kind, queryset = tabs[tab]
    search = request.GET.get("q", "").strip()[:160]
    if search:
        field = {"version": "program__name__icontains", "catalog": "program__name__icontains", "enrollment": "cohort__title__icontains", "program": "name__icontains", "stage": "name__icontains"}.get(kind, "title__icontains")
        match = Q(**{field: search})
        if kind == "enrollment":
            match |= Q(member__identity__user__first_name__icontains=search) | Q(member__identity__user__last_name__icontains=search)
        if kind == "task":
            reference = search.upper().removeprefix("DN-")
            if reference.isascii() and reference.isdecimal() and len(reference) <= 18:
                match |= Q(pk=int(reference))
        queryset = queryset.filter(match)
    work_filters = None
    status = request.GET.get("status", "")
    statuses = []
    if kind == "task":
        work_filters = forms.Form(request.GET)
        for name, label, choices in (
            ("priority", "Priority", m.Task._meta.get_field("priority").choices),
            ("submission_status", "Submission status", [("", "Any submission status"),
             *[(state, state.label) for state in (m.Task.Status.SUBMITTED, m.Task.Status.REVIEW, m.Task.Status.REVISION, m.Task.Status.APPROVED)]]),
        ):
            work_filters.fields[name] = forms.ChoiceField(required=False, label=label, choices=choices)
        work_filters.fields["priority"].choices = [("", "All priorities"), *work_filters.fields["priority"].choices]
        work_filters.fields["due"] = forms.DateField(required=False, label="Due date", widget=forms.DateInput(attrs={"type": "date"}))
        if workspace.role == Role.MANAGEMENT:
            for name, roles in (("assignee", p.work_actors(workspace)), ("reviewer", p.reviewers(workspace))):
                field = forms.ModelChoiceField(required=False, queryset=roles, empty_label=f"All {name}s")
                field.label_from_instance = p.actor_name
                work_filters.fields[name] = field
        work_filters.is_valid()
        for key, lookup in (("priority", "priority"), ("due", "due__date"), ("assignee", "assignee"), ("reviewer", "reviewer")):
            if value := work_filters.cleaned_data.get(key):
                queryset = queryset.filter(**{lookup: value})
        if value := work_filters.cleaned_data.get("submission_status"):
            viewable = Q(assignee=workspace)
            if p.reviewers(workspace).filter(pk=workspace.pk).exists():
                viewable |= Q(reviewer=workspace)
            if workspace.role == Role.AMBASSADOR and p.can_manage(workspace, "work"):
                viewable |= Q(created_by=workspace)
            if workspace.role != Role.MANAGEMENT or not p.can_manage(workspace, "work"):
                queryset = queryset.filter(viewable)
            queryset = queryset.filter(submissions__status=value).distinct()
        statuses = list(m.Task.Status.choices) + [("overdue", "Overdue"), ("pending", "Pending"), ("awaiting", "Awaiting review")]
        if status == "overdue":
            queryset = queryset.filter(due__lt=timezone.now()).exclude(status__in=m.Task.INACTIVE)
        elif status == "pending":
            queryset = queryset.filter(status__in=[m.Task.Status.ASSIGNED, m.Task.Status.REVISION])
        elif status == "awaiting":
            queryset = queryset.filter(status__in=[m.Task.Status.SUBMITTED, m.Task.Status.REVIEW])
        elif status in m.Task.Status.values:
            queryset = queryset.filter(m.Task.COMPLETED) if status == m.Task.Status.APPROVED else queryset.filter(status=status)
    elif kind == "idea":
        statuses = list(m.Idea.Status.choices) + [("awaiting", "Awaiting review")]
        if status == "awaiting":
            queryset = queryset.filter(status__in=[m.Idea.Status.SUBMITTED, m.Idea.Status.REVIEW, m.Idea.Status.SHORTLISTED])
        elif status in m.Idea.Status.values:
            queryset = queryset.filter(status=status)
    day = None
    if module == "meetings":
        side["calendar"] = calendar_grid(request, p.records(workspace, "meeting"))
        day = chosen_day(request)
        if day:
            queryset = queryset.filter(starts__date=day)
    if tab == "tasks":
        side.pop("links", None)
    more_filters = [field for field in work_filters or () if field.data]
    page = Paginator(in_order(kind, tab, queryset), 15).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    query["tab"] = tab
    nothing, nothing_link, nothing_why = nothing_yet(workspace, kind, tab)
    return render(request, "operations/index.html", {
        **context, "actions": actions, "metrics": metrics, "side": side, "tab": tab,
        "beside": any(side.get(part) for part in ("calendar", "photo", "meter", "bars", "trend", "links")),
        "tabs": [(key, label, rows.count()) for key, (label, _, rows) in tabs.items()],
        "rows": [record_row(kind, row, workspace) for row in page], "page": page, "query": query.urlencode(),
        "work_filters": work_filters, "statuses": statuses, "status": status, "search": search,
        "more_filters": len(more_filters), "day": day, "filtering": bool(search or status or more_filters or day),
        "nothing": nothing, "nothing_link": nothing_link, "nothing_why": nothing_why,
    })


def member_task_opens_draft(task):
    """A task the writing page can show: open for work (and started, if it has a start), or handed in. A cancelled or
    archived task, or one that hasn't started yet, keeps its record page."""
    if task.status in m.Task.ACCEPTS_WORK:
        return not task.starts or task.starts <= timezone.now()
    return task.status in (m.Task.Status.SUBMITTED, m.Task.Status.REVIEW, m.Task.Status.APPROVED)


@workspace_page
@require_safe
def detail(request, context, kind, pk):
    if kind not in p.KINDS:
        raise Http404
    workspace = context["workspace"]
    item = get_object_or_404(p.records(workspace, kind), pk=pk)
    module = p.KINDS[kind]
    if workspace.role == Role.MEMBER and kind == "meeting" and not request.GET:
        from config.dashboard.member_pages import meetings as member_meetings
        context.update(module=module)
        return member_meetings(request, context, meeting=item)
    if workspace.role == Role.MEMBER and kind == "task" and not request.GET and member_task_opens_draft(item):
        # Switch work_links: a member's own task opens their writing page from any older link too (the welcome email,
        # My work, a bookmark), so there is one way into their work. ?view=record still shows this page.
        from config.engage.drafts import member_task_link
        url = member_task_link(workspace, item)
        if url:
            return redirect(url)
    return render(request, "operations/detail.html", {
        **context, "heading": record_title(kind, item, workspace), "kind_name": KIND_NAMES.get(kind, kind.capitalize()), "active_nav": p.MODULES[module],
        "module": module, "kind": kind, **describe(workspace, kind, item),
    })


@workspace_page
@require_safe
def download(request, context, pk):
    workspace = context["workspace"]
    item = get_object_or_404(m.Evidence.objects.defer("data"), pk=pk)
    if item.task_id or item.submission_id:
        task_id = item.task_id or item.submission.task_id
        task = get_object_or_404(p.records(workspace, "task"), pk=task_id)
        allowed = p.can_view_work(workspace, task)
    elif item.idea_id:
        allowed = p.records(workspace, "idea").filter(pk=item.idea_id).exists()
    elif item.coordination_id:
        parent = item.coordination
        if parent.meeting_id:
            meeting = p.records(workspace, "meeting").filter(pk=parent.meeting_id).first()
            allowed = bool(meeting and p.can_coordinate(workspace, meeting))
        else:
            allowed = ((workspace.role == Role.AMBASSADOR or p.can_manage(workspace, "programs"))
                       and p.records(workspace, "cohort").filter(pk=parent.cohort_id).exists())
    else:
        activities = m.Outreach.objects.filter(campaign__in=p.records(workspace, "campaign"))
        if workspace.role != Role.MANAGEMENT:
            activities = activities.filter(ambassador=workspace)
        allowed = activities.filter(pk=item.outreach_id).exists()
    if not allowed:
        raise Http404
    if item.file:
        try:
            stream = item.file.open("rb")
        except FileNotFoundError as error:
            raise Http404 from error
        response = FileResponse(stream, as_attachment=True, filename=item.filename, content_type="application/octet-stream")
        response["X-Content-Type-Options"] = "nosniff"
        return response
    extension = "pdf" if item.filename.lower().endswith(".pdf") else "txt"
    return HttpResponse(bytes(item.data), content_type="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="evidence-{pk}.{extension}"', "X-Content-Type-Options": "nosniff",
    })


@workspace_page
@require_safe
def resource_download(request, context, pk):
    workspace = context["workspace"]
    item = get_object_or_404(m.ProgramResource.objects.select_related("version__program"), pk=pk)
    if not p.records(workspace, "resource").filter(pk=pk).exists() or not item.file:
        raise Http404
    try:
        stream = item.file.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error
    response = FileResponse(stream, as_attachment=True, filename=item.file.name.rsplit("/", 1)[-1],
                            content_type="application/octet-stream")
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_safe
def healthz(request):
    """A deliberately minimal probe for a load balancer or uptime monitor."""
    try:
        connection.ensure_connection()
    except Exception:
        return HttpResponse("unavailable", status=503, content_type="text/plain", headers={"Cache-Control": "no-store"})
    return HttpResponse("ok", content_type="text/plain", headers={"Cache-Control": "no-store"})


@csrf_exempt
@require_http_methods(["POST"])
def resend_webhook(request):
    secret = settings.RESEND_WEBHOOK_SECRET
    if not secret:
        return HttpResponse("Webhook unavailable", status=503)
    if len(request.body) > settings.RESEND_WEBHOOK_MAX_BYTES:
        return HttpResponse("Webhook payload too large", status=413)
    if request.content_type != "application/json":
        return HttpResponse("Expected JSON", status=415)
    webhook_id, timestamp, signature = (request.headers.get(key, "") for key in ("svix-id", "svix-timestamp", "svix-signature"))
    if not webhook_id or not timestamp or not signature:
        return HttpResponse("Missing webhook signature", status=400)
    encoded = secret.split("_", 1)[-1]
    encoded += "=" * (-len(encoded) % 4)
    try:
        key = base64.b64decode(encoded)
    except (ValueError, TypeError):
        return HttpResponse("Invalid webhook configuration", status=503)
    expected = base64.b64encode(hmac.new(key, f"{webhook_id}.{timestamp}.".encode() + request.body, hashlib.sha256).digest()).decode()
    if not any(hmac.compare_digest(value.split(",", 1)[-1], expected) for value in signature.split()):
        return HttpResponse("Invalid webhook signature", status=400)
    try:
        payload = json.loads(request.body)
    except json.JSONDecodeError:
        return HttpResponse("Invalid JSON", status=400)
    if not isinstance(payload, dict):
        return HttpResponse("Invalid payload", status=400)
    if payload.get("type") == "email.received":
        from .shared_mail import receive
        try:
            receive(payload.get("data", {}))
        except Exception:
            return HttpResponse("Inbound processing unavailable", status=503)
        return HttpResponse("ok")
    event, _ = m.ProviderWebhookEvent.objects.get_or_create(event_id=webhook_id, defaults={
        "event_type": payload.get("type", "unknown"), "provider_id": payload.get("data", {}).get("email_id", ""), "payload": payload,
    })
    from .mail_delivery import webhook as mail_webhook
    mail_webhook(event.event_type, event.provider_id)
    from config.engage.delivery import webhook as engage_webhook
    engage_webhook(event.event_type, event.provider_id)
    if event.event_type in ("email.sent","email.delivered") and event.provider_id:
        m.SharedMail.objects.filter(provider_id=event.provider_id,folder="scheduled").update(folder="sent")
    status = {"email.delivered": m.NotificationEmail.Status.DELIVERED,
              "email.bounced": m.NotificationEmail.Status.SUPPRESSED,
              "email.complained": m.NotificationEmail.Status.SUPPRESSED,
              "email.failed": m.NotificationEmail.Status.FAILED}.get(event.event_type)
    if status and event.provider_id:
        from config.people.models import RegistrationApproval
        RegistrationApproval.objects.filter(provider_id=event.provider_id).update(delivery=event.event_type.split(".")[-1])
        from config.people.portal import record_delivery
        record_delivery(event.provider_id, event.event_type)
        m.NotificationEmail.objects.filter(provider_id=event.provider_id).update(status=status)
        invitation_status = {
            m.NotificationEmail.Status.DELIVERED: Invitation.EmailStatus.DELIVERED,
            m.NotificationEmail.Status.SUPPRESSED: Invitation.EmailStatus.SUPPRESSED,
            m.NotificationEmail.Status.FAILED: Invitation.EmailStatus.FAILED,
        }[status]
        Invitation.objects.filter(provider_email_id=event.provider_id).update(email_status=invitation_status)
        # Appointment emails use the same provider lifecycle, while retaining
        # their separate delivery records and templates.
        from config.people.models import Appointment
        Appointment.objects.filter(provider_email_id=event.provider_id).update(email_status=invitation_status)
    return HttpResponse("ok")


def notice_queryset(workspace):
    access = Q(pk__in=[])
    for kind in p.KINDS:
        access |= Q(kind=kind, target__in=p.records(workspace, kind).order_by().values("pk"))
    if p.reviews_applications(workspace):
        access |= Q(kind="application")
    ended_support = Q(kind="member", event_key__startswith="support:", event_key__contains=":ended:")
    return workspace.operations_notices.filter(access | ended_support | Q(kind="community"))


NEEDS_YOU = ("community:comment:", "review:", "project-member:", "idea-review:", "engage:", "join-request:", "submission:", "blocker:")


def needs_you():
    """Notices about the person themselves: a reply, a decision, a request waiting for them."""
    from django.db.models import Q
    query = Q()
    for prefix in NEEDS_YOU:
        query |= Q(event_key__startswith=prefix)
    return query


@workspace_page
@require_safe
def inbox(request, context):
    everything = notice_queryset(context["workspace"])
    items, unread, category = everything, request.GET.get("unread") == "1", request.GET.get("module", "")
    show = request.GET.get("show", "")
    if show == "needs":
        items = items.filter(needs_you())
    elif show == "updates":
        items = items.exclude(needs_you())
    if unread:
        items = items.filter(read__isnull=True)
    if category in p.MODULES:
        items = items.filter(module=category)
    page = Paginator(items.order_by("-created", "-pk"), 20).get_page(request.GET.get("page"))
    used = set(everything.order_by().values_list("module", flat=True).distinct())
    query = request.GET.copy()
    query.pop("page", None)
    member = context["workspace"].role == Role.MEMBER
    return render(request, "member/pages/notifications.html" if member else "operations/notices.html", {
        **context, "heading": "Notifications", "active_nav": "Notifications", "page": page, "query": query.urlencode(), "unread": unread, "module_filter": category,
        "unread_count": everything.filter(read__isnull=True).count(), "show": show,
        "needs_count": everything.filter(needs_you(), read__isnull=True).count(),
        "areas": [(key, name) for key, name in p.MODULES.items() if key in used],
    })


@workspace_page
@require_POST
def mark_notifications_read(request, context):
    notice_queryset(context["workspace"]).filter(read__isnull=True).update(read=timezone.now())
    return redirect("operations:inbox")


class AccountForm(forms.Form):
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)


@workspace_page
@require_http_methods(["GET", "POST"])
def account(request, context):
    from config.accounts.digimail import allowed_member

    user = request.user
    form = AccountForm(request.POST if request.method == "POST" else None,
                       initial={"first_name": user.first_name, "last_name": user.last_name})
    if request.method == "POST" and form.is_valid():
        user.first_name, user.last_name = form.cleaned_data["first_name"], form.cleaned_data["last_name"]
        user.save(update_fields=["first_name", "last_name"])
        messages.success(request, "Account settings saved.")
        return redirect("operations:account")
    if context["workspace"].role == Role.MEMBER:
        return member_settings(request, context, form, settings.DIGIMAIL_LOGIN_ENABLED and allowed_member(user))
    return render(request, "operations/form.html", {
        **context, "heading": "Account settings", "active_nav": "Account", "intro": f"You sign in with {context['workspace'].identity.email}",
        "form": form, "fields": form.visible_fields(), "back": reverse("dashboard"), "back_label": "Home",
        "button": "Save name", "password_change_url": reverse("password_change"),
        "digimail_enabled": settings.DIGIMAIL_LOGIN_ENABLED and allowed_member(user),
    })


# The member design's Settings page names each notification area by what it tells you about.
MEMBER_AREAS = {"community": "Replies and challenges", "work": "Task feedback", "innovation": "Project decisions", "meetings": "Meetings",
                "programs": "Programs", "people": "My membership", "reminders": "Reminders"}


def preference_emails():
    from config.engage.models import Email
    return [(Email.Kind.ALERT, "Something for you", "When someone replies to you, uses your idea or asks for your feedback, and you haven't seen it."),
            (Email.Kind.WEEKLY, "Weekly summary", "Monday morning: your open work, the next meeting and what changed."),
            (Email.Kind.REPLIES, "Daily replies", "One email a day with replies on the community feed."),
            (Email.Kind.QUIET, "While you were away", "One email after a week away, only if something is waiting for you."),
            (Email.Kind.NEWS, "What's new", "Updates about new features and activity.")]


def preference_rows(workspace):
    """Every area and channel with its current switch, and every email with whether it's on. Saving the preferences form
    sets each switch from the page, so a page must show all of them."""
    from config.engage.models import Unsubscribe
    values = {(row.category, row.channel): row.enabled for row in workspace.notification_preferences.all()}
    rows = [{"category": category, "label": MEMBER_AREAS.get(category, category.title()),
             "channels": [{"name": channel, "label": label, "enabled": values.get((category, channel), True)}
                          for channel, label in m.NotificationPreference.CHANNEL_CHOICES]}
            for category, _ in m.NotificationPreference.CATEGORY_CHOICES]
    stopped = set(Unsubscribe.objects.filter(workspace=workspace).values_list("kind", flat=True))
    emails = [{"kind": kind, "label": label, "hint": hint, "on": kind not in stopped} for kind, label, hint in preference_emails()]
    return rows, emails


def member_settings(request, context, form, digimail):
    rows, emails = preference_rows(context["workspace"])
    rows.sort(key=lambda row: list(MEMBER_AREAS).index(row["category"]) if row["category"] in MEMBER_AREAS else 99)
    return render(request, "member/pages/settings.html", {
        **context, "heading": "Settings", "active_nav": "Settings", "intro": "Control what reaches you and when.",
        "form": form, "rows": rows, "emails": emails, "digimail_enabled": digimail,
        "channels": [label for _, label in m.NotificationPreference.CHANNEL_CHOICES],
    })


@workspace_page
@require_http_methods(["GET", "POST"])
def notification_preferences(request, context):
    workspace = context["workspace"]
    categories = [value for value, _ in m.NotificationPreference.CATEGORY_CHOICES]
    channels = [value for value, _ in m.NotificationPreference.CHANNEL_CHOICES]
    from config.engage.models import Unsubscribe
    emails = preference_emails()
    if request.method == "POST":
        for category in categories:
            for channel in channels:
                enabled = request.POST.get(f"{category}:{channel}") == "on"
                m.NotificationPreference.objects.update_or_create(workspace=workspace, category=category,
                    channel=channel, defaults={"enabled": enabled})
        for kind, _label, _hint in emails:
            if request.POST.get(f"email:{kind}") == "on":
                Unsubscribe.objects.filter(workspace=workspace, kind=kind).delete()
            else:
                Unsubscribe.objects.get_or_create(workspace=workspace, kind=kind)
        messages.success(request, "Notification preferences saved.")
        if workspace.role == Role.MEMBER:
            return redirect(reverse("operations:account") + "#notifications")
        return redirect("operations:notification-preferences")
    if workspace.role == Role.MEMBER:
        return redirect(reverse("operations:account") + "#notifications")
    rows, emails = preference_rows(workspace)
    return render(request, "operations/preferences.html", {**context, "heading": "Notification preferences", "active_nav": "Account",
        "channels": [label for _, label in m.NotificationPreference.CHANNEL_CHOICES], "rows": rows, "emails": emails})




@workspace_page
@require_POST
def notice(request, context, pk):
    workspace = context["workspace"]
    item = get_object_or_404(workspace.operations_notices, pk=pk)
    if item.kind == "application" and p.reviews_applications(workspace):
        item.read = timezone.now()
        item.save(update_fields=["read"])
        return redirect("portal-detail", pk=item.target)
    if item.kind == "community":
        # Replies, cheers and new challenges in the community feed: the link is always a page on this site.
        item.read = timezone.now()
        item.save(update_fields=["read"])
        local = item.link.startswith("/") and not item.link.startswith("//")
        return redirect(item.link if local else reverse("community-feed"))
    if item.kind not in p.KINDS or not p.records(workspace, item.kind).filter(pk=item.target).exists():
        raise Http404
    item.read = timezone.now()
    item.save(update_fields=["read"])
    if item.kind == "member":
        if item.event_key.startswith("support:") and ":ended:" in item.event_key:
            return redirect("people:index")
        return redirect(item.link or reverse("people:member", args=[item.target]))
    if item.kind == "project" and item.link:
        # A join request opens where the lead answers it; a new member's notice opens their first team task.
        from config.accounts.member_links import member_destination
        if member_destination(item.link.split("#")[0]):
            return redirect(item.link)
    if item.kind == "task":
        # A member's own task opens their writing page (switch work_links); everyone else gets the record page.
        from config.engage.drafts import member_task_link
        url = member_task_link(workspace, p.records(workspace, "task").get(pk=item.target))
        if url:
            return redirect(url)
    return redirect("operations:detail", kind=item.kind, pk=item.target)


@workspace_page
@require_safe
def search(request, context):
    workspace = context["workspace"]
    query = request.GET.get("q", "").strip()[:160]
    results = []
    if query:
        if workspace.role != Role.MEMBER:
            # Names and member IDs for everyone who supports members; email addresses for management only, as in People.
            people = search_people(visible_members(workspace), "", query, email=workspace.role == Role.MANAGEMENT)
            results.extend(member_row(member) for member in people.order_by("identity__user__last_name", "pk")[:8])
        for kind in ("task", "meeting", "cohort", "idea", "project", "campaign", "publication", "partnership"):
            results.extend(record_row(kind, item) for item in p.records(workspace, kind).filter(title__icontains=query).order_by("-pk")[:8])
    return render(request, "operations/search.html", {**context, "heading": "Search", "active_nav": "Search", "query": query, "rows": results})

