"""The management follow-up list uses the same owners and dates as All registrations."""
from collections import defaultdict
from datetime import date
from email.utils import getaddresses

from django.db.models import Q
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_safe

from config.operations.models import MailDelivery, SharedMail, Task
from config.operations.policies import records
from .models import PortalEvent
from .portal import manager
from .registration_report import registration_rows
from .views import people_view


def correspondence(addresses):
    """Match by registered sender. Only call it a reply when the thread and recipient match."""
    threads = defaultdict(set)
    for delivery in MailDelivery.objects.filter(
        email__in=addresses, sent_at__isnull=False
    ).values_list("email", "mail__thread", "mail__key"):
        email, thread, key = delivery
        threads[email.casefold()].add(thread or key)
    sent = SharedMail.objects.filter(Q(folder="sent") | Q(original_folder="sent")).values_list("address", "recipients", "thread", "key")
    for address, recipients, thread, key in sent.iterator():
        for _, email in getaddresses([address, *(recipients or [])]):
            if email.casefold() in addresses:
                threads[email.casefold()].add(thread or key)

    incoming = SharedMail.objects.filter(
        Q(folder__in=("inbox", "archive")) | Q(folder__regex=r"^f[0-9]+$"),
        author__isnull=True, address__in=addresses,
    ).exclude(original_folder="sent").only("address", "subject", "created", "folder", "thread").order_by("-created", "-pk")
    messages = defaultdict(list)
    for mail in incoming:
        address = mail.address.casefold()
        messages[address].append((mail, mail.thread in threads[address]))
    return messages


def build_rows(actor):
    entries = registration_rows()
    messages = correspondence({row["email"].casefold() for row in entries})
    tasks = defaultdict(list)
    for task in records(actor, "task").filter(project__isnull=False).exclude(status__in=Task.INACTIVE).select_related(
        "assignee__identity", "project", "reviewer__identity"
    ).order_by("due", "pk"):
        tasks[task.assignee.identity.email.casefold()].append(task)

    projects = {p.title: p for p in records(actor, "project").filter(milestones__isnull=True)}
    confirmations = defaultdict(set)
    for application_id, note in PortalEvent.objects.filter(note__contains=" — awaiting owner confirmation.").values_list("application_id", "note"):
        confirmations[application_id].add(note.partition(" — awaiting owner confirmation.")[0])
    today = timezone.localdate()
    rows = []
    for entry in entries:
        app = entry.get("app")
        intake = entry.get("intake")
        address = entry["email"].casefold()
        actions = []
        issue = entry["account_issue"]
        if issue:
            actions.append((issue, ""))
        elif entry["email_state"] == "bounced":
            actions.append(("Verify a replacement email using the registered phone number.", ""))
        for title in sorted(confirmations.get(getattr(app, "pk", None), ())):
            project = projects.get(title)
            if project:
                actions.append((f"{title} — confirm participation, first deliverable and date.", reverse("operations:detail", args=["project", project.pk])))
        for task in tasks.get(address, ()):
            instruction = "Review submitted work" if task.status in (Task.Status.REVIEW, Task.Status.SUBMITTED) else "Check assignment progress"
            deadline = timezone.localdate(task.due).strftime("%d %b %Y") if task.due else "Unscheduled"
            actions.append((f"{instruction} · {task.project.title} · {task.title} · task due {deadline}", reverse("operations:detail", args=["task", task.pk])))
        if not actions:
            actions.append((entry["action"], ""))
        history = messages[address]
        reply = next((m for m, matched in history if matched), None)
        latest = history[0][0] if history else None
        reviewer = entry["reviewer"]
        rows.append(dict(name=entry["name"], email=entry["email"], actions=actions, due=entry["follow_up"],
                         overdue=bool(entry["follow_up"] and entry["follow_up"] < today),
                         owner=reviewer.identity.email if reviewer else "Unassigned",
                         reply=reply, latest=latest, issue=issue or entry["email_state"]=="bounced",
                         url=reverse("portal-detail", args=[app.pk]) if app else reverse("registration-activity", args=[intake.reference])))
    return sorted(rows, key=lambda r: (r["due"] or date.max, r["name"].casefold()))


@people_view
@require_safe
def followups(request, context):
    rows = build_rows(manager(context))
    filters = {"all": ("Everyone", rows), "replied": ("Email replies", [r for r in rows if r["reply"]]),
               "received": ("Other incoming mail", [r for r in rows if r["latest"] and r["latest"] != r["reply"]]),
               "issues": ("Account issues", [r for r in rows if r["issue"]]),
               "due": ("Due now", [r for r in rows if r["due"] and r["due"] <= timezone.localdate()])}
    selected = request.GET.get("show", "all")
    if selected not in filters:
        selected = "all"
    query = request.GET.get("q", "").strip()[:150]
    shown = filters[selected][1]
    if query:
        shown = [r for r in shown if query.casefold() in " ".join([r["name"], r["email"], *(label for label, _ in r["actions"])]).casefold()]
    return render(request, "portal/followups.html", {
        **context, "heading": "Follow-ups", "rows": shown, "q": query, "selected": selected,
        "tabs": [(key, label, len(items)) for key, (label, items) in filters.items()],
    })
