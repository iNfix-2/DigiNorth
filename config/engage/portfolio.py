"""My portfolio: what a member learnt, made or contributed, with who confirmed it.

Everything starts private. A member chooses, entry by entry, to show it to other DigiNorth members, after confirming.
Entries made from a record (approved work, an idea a team used, a project team place) are rechecked every time the
page opens: if the approval was withdrawn or the record is gone, the entry goes back to private and self-reported.
Raw drafts, feedback, private evidence and team-only files never appear here.
"""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from config.accounts.models import Role
from config.dashboard.layout import workspace_context
from config.operations import models as m
from config.people.models import Profile

from .community import split_words
from .models import Answer, Change, PortfolioEntry as Entry

Source, Verified, Visibility = Entry.Source, Entry.Verified, Entry.Visibility


class EntryForm(forms.ModelForm):
    class Meta:
        model = Entry
        fields = ("title", "summary", "role", "happened", "outcome")
        widgets = {"summary": forms.Textarea(attrs={"rows": 3}), "happened": forms.DateInput(attrs={"type": "date"})}
        labels = {"title": "What you did", "summary": "In a sentence or two", "happened": "When", "outcome": "What came of it"}


def evidence(workspace, source, source_id):
    """What a record says about the member, if it really is theirs: (title, role, date, outcome, verified, verified_by).
    None if the record isn't theirs or no longer counts."""
    if source == Source.WORK:
        task = m.Task.objects.filter(pk=source_id, assignee=workspace, status=m.Task.Status.APPROVED).first()
        if not task:
            return None
        review = m.WorkReview.objects.filter(submission__task=task, status=m.Task.Status.APPROVED).order_by("-created").first()
        return (task.title, "Author", timezone.localdate(review.created if review else task.completed or task.created),
                "Approved by a reviewer", Verified.REVIEWER if review else Verified.SELF, review.reviewer if review else None)
    if source == Source.ANSWER:
        answer = Answer.objects.filter(pk=source_id, member=workspace).select_related("question__project").first()
        change = Change.objects.filter(used=answer, kind=Change.Kind.CHANGE).order_by("created").first() if answer else None
        if not change:
            return None
        team = answer.question.project.title if answer.question.project_id else "DigiNorth"
        return (f"My idea was used by {team}", "Contributor", timezone.localdate(change.created), change.summary[:300],
                Verified.LEAD, change.author)
    if source == Source.PROJECT:
        row = m.ProjectMember.objects.filter(pk=source_id, participant=workspace, ended=None).select_related("project").first()
        if not row:
            return None
        return (f"Team member, {row.project.title}", row.responsibility or "Team member", timezone.localdate(row.joined),
                "", Verified.LEAD, row.project.lead)
    return None


def recheck(entry):
    """Keep recognition honest: if the record no longer supports the entry, it becomes private and self-reported."""
    if entry.source == Source.SELF:
        return entry
    found = evidence(entry.member, entry.source, entry.source_id)
    if found is None and (entry.verified != Verified.SELF or entry.visibility != Visibility.PRIVATE):
        entry.verified, entry.verified_by, entry.visibility = Verified.SELF, None, Visibility.PRIVATE
        entry.save(update_fields=["verified", "verified_by", "visibility", "updated"])
        entry.lapsed = True
    return entry


def suggestions(workspace):
    """Things the member could add: approved work, ideas a team used, project teams, not already in the portfolio."""
    have = set(workspace.portfolio.exclude(source=Source.SELF).values_list("source", "source_id"))
    found = []
    for task in m.Task.objects.filter(assignee=workspace, status=m.Task.Status.APPROVED).order_by("-completed")[:10]:
        if (Source.WORK, task.pk) not in have:
            found.append({"source": Source.WORK, "id": task.pk, "title": task.title, "why": "Approved work"})
    for answer in Answer.objects.filter(member=workspace, used_in__kind=Change.Kind.CHANGE).distinct().select_related("question__project")[:10]:
        if (Source.ANSWER, answer.pk) not in have:
            team = answer.question.project.title if answer.question.project_id else "DigiNorth"
            found.append({"source": Source.ANSWER, "id": answer.pk, "title": f"{team} used your idea", "why": answer.question.prompt})
    for row in m.ProjectMember.objects.filter(participant=workspace, ended=None).select_related("project")[:10]:
        if (Source.PROJECT, row.pk) not in have:
            found.append({"source": Source.PROJECT, "id": row.pk, "title": row.project.title, "why": "You're on the team"})
    return found


def evidence_rows(workspace, entries):
    """The member design's "Available evidence": records that can go in the portfolio, each with the words to start from,
    and records already in it (shown as "View in portfolio")."""
    rows = []
    for item in suggestions(workspace):
        found = evidence(workspace, item["source"], item["id"])
        if not found:
            continue
        title, role, happened, outcome, _verified, _by = found
        summary = ""
        if item["source"] == Source.ANSWER:
            answer = Answer.objects.filter(pk=item["id"]).first()
            summary = (answer.text or answer.choice) if answer else ""
        rows.append({**item, "title": title, "role": role, "happened": happened, "outcome": outcome, "summary": summary})
    for entry in entries:
        if entry.source != Source.SELF:
            rows.append({"title": entry.title, "entry": entry})
    return rows


def next_points(workspace):
    """One honest way to earn points next: hand in the earliest open task (points.SUBMIT, once per task)."""
    from .drafts import WRITABLE
    from .points import SUBMIT
    task = m.Task.objects.filter(assignee=workspace, status__in=WRITABLE).order_by("due", "pk").first()
    if not task:
        return None
    from config.dashboard.member_home import draft_url, work_name
    return {"label": f"Hand in {work_name(task)} to earn {SUBMIT} points", "url": draft_url(task)}


def shared(workspace):
    """Entries a member chose to show to other members, still backed by their records."""
    checked = (recheck(entry) for entry in workspace.portfolio.filter(visibility=Visibility.MEMBERS).select_related("verified_by__identity__user"))
    return [entry for entry in checked if entry.visibility == Visibility.MEMBERS]


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def portfolio(request):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    if request.method == "POST":
        return act(request, workspace)
    entries = [recheck(entry) for entry in workspace.portfolio.select_related("verified_by__identity__user")]
    if any(getattr(entry, "lapsed", False) for entry in entries):
        messages.info(request, "An entry's record changed, so it's now private and self-reported. You can still edit it.")
    preview = request.GET.get("preview") == "1"
    adding = None
    source, source_id = request.GET.get("add", ""), request.GET.get("id", "")
    if source in (Source.WORK, Source.ANSWER, Source.PROJECT) and source_id.isdigit():
        found = evidence(workspace, source, int(source_id))
        if found:
            title, role, happened, outcome, _v, _by = found
            adding = {"source": source, "id": int(source_id),
                      "form": EntryForm(initial={"title": title, "role": role, "happened": happened, "outcome": outcome})}
    profile = Profile.objects.filter(identity=workspace.identity).defer("photo").first()
    projects = m.Project.objects.filter(roster__participant=workspace, roster__ended=None).distinct().order_by("title")
    if workspace.role == Role.MEMBER:
        return render(request, "member/pages/portfolio.html", {
            **context, "heading": "Member preview" if preview else "My portfolio", "active_nav": "Portfolio", "intro": "",
            "entries": [entry for entry in entries if entry.visibility == Visibility.MEMBERS] if preview else entries,
            "preview": preview, "profile": profile, "interests": split_words(profile.interests if profile else "")[:4],
            "place": " · ".join(part for part in (profile.institution, profile.location) if part) if profile else "",
            "evidence": [] if preview else evidence_rows(workspace, entries), "next_points": next_points(workspace),
            "points": __import__("config.engage.points", fromlist=["standing"]).scores([workspace.pk]).get(workspace.pk, 0),
            "blank": EntryForm(initial={"happened": timezone.localdate()}),
        })
    return render(request, "engage/portfolio.html", {
        **context, "heading": "My portfolio", "active_nav": "Portfolio", "operations_page": True,
        "intro": "What you've learnt, made and contributed. Private until you choose to share an entry with members.",
        "entries": [entry for entry in entries if entry.visibility == Visibility.MEMBERS] if preview else entries,
        "preview": preview, "profile": profile, "projects": projects, "suggestions": [] if preview else suggestions(workspace),
        "adding": adding, "blank": EntryForm(initial={"happened": timezone.localdate()}),
        "skills": split_words(profile.skills) if profile else [],
    })


def act(request, workspace):
    op = request.POST.get("op", "")
    back = reverse("portfolio")
    if op == "add":
        source = request.POST.get("source", Source.SELF)
        source_id = int(request.POST.get("source_id") or 0)
        form = EntryForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Add a title and a date.")
            return redirect(back)
        entry = form.save(commit=False)
        entry.member = workspace
        if source != Source.SELF:
            found = evidence(workspace, source, source_id)
            if found is None:
                raise PermissionDenied
            entry.source, entry.source_id = source, source_id
            entry.verified, entry.verified_by = found[4], found[5]
            # MySQL cannot enforce the conditional unique constraint, so check here too (a double tap on "Add").
            if workspace.portfolio.filter(source=source, source_id=source_id).exists():
                messages.info(request, "That's already in your portfolio.")
                return redirect(back)
        # Ticking "Visible to members" on the add form is the member's own confirmation, as on the Share button.
        if request.POST.get("share") == "1":
            entry.visibility = Visibility.MEMBERS
        try:
            with transaction.atomic():
                entry.save()
        except IntegrityError:
            messages.info(request, "That's already in your portfolio.")
            return redirect(back)
        if entry.visibility == Visibility.MEMBERS:
            messages.success(request, "Added and shared. Other members can see it on your profile.")
        else:
            messages.success(request, "Added. It's private: only you can see it until you share it.")
        return redirect(back + f"#entry-{entry.pk}")
    entry = get_object_or_404(workspace.portfolio, pk=request.POST.get("entry"))
    if op == "edit":
        form = EntryForm(request.POST, instance=entry)
        if form.is_valid():
            form.save()
            messages.success(request, "Saved.")
    elif op == "share":
        if request.POST.get("confirm") != "1":
            messages.error(request, "Tick the box to confirm members may see this entry.")
        else:
            entry.visibility = Visibility.MEMBERS
            entry.save(update_fields=["visibility", "updated"])
            messages.success(request, "Shared. Other members can see this entry on your member card.")
    elif op == "hide":
        entry.visibility = Visibility.PRIVATE
        entry.save(update_fields=["visibility", "updated"])
        messages.success(request, "Hidden. Only you can see it now.")
    elif op == "withdraw":
        entry.delete()
        messages.success(request, "Removed from your portfolio.")
        return redirect(back)
    return redirect(back + f"#entry-{entry.pk}")
