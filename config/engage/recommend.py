"""Up to three projects worth a member's time, each with the reason it was suggested.

Simple rules, as the brief asks: open projects that are visibly alive (an update in the last three weeks, or a named
contact who has been around), with room on the team and a first task. Ranked by the member's interests and skills,
with ties rotated each day so the same teams don't always come first. "Not for me" hides a project until the member
changes their interests.
"""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from config.dashboard.layout import workspace_context
from config.operations import models as m
from config.people.models import Profile

from .models import Dismissal, Opening, Post

WORDS_TO_SKIP = {"and", "the", "for", "with", "who", "can", "some", "any", "our", "your", "you", "a", "an", "of", "to", "in", "on", "or"}


def words(text):
    return {word.strip(".,;:()!?").lower() for word in (text or "").replace("/", " ").split()
            if len(word.strip(".,;:()!?")) > 2 and word.strip(".,;:()!?").lower() not in WORDS_TO_SKIP}


def recommend(workspace, limit=3, now=None):
    from .dashboard_links import project_extras
    from .projects import contact_for, contact_visits, scoped_projects, team_sizes
    from .questions import active_recently, recent_visitors
    now = now or timezone.now()
    profile = Profile.objects.filter(identity=workspace.identity).defer("photo").first()
    mine = words(profile.interests if profile else "") | words(profile.skills if profile else "")
    changed = profile.updated if profile and profile.updated else None
    hidden = {row.target for row in Dismissal.objects.filter(member=workspace, kind="project") if not changed or row.created > changed}
    saved = set(Dismissal.objects.filter(member=workspace, kind="saved").values_list("target", flat=True))
    teams = set(m.ProjectMember.objects.filter(participant=workspace, ended=None).values_list("project_id", flat=True))
    asked = set(workspace.join_requests.values_list("project_id", flat=True))
    questions, changes, _following = project_extras(workspace)
    posted = set(Post.objects.filter(project__isnull=False, created__gte=now - timedelta(days=21), hidden=None).values_list("project_id", flat=True))
    found = []
    openings = list(Opening.objects.filter(closed=None, project__in=scoped_projects(workspace))
                    .select_related("project__lead__identity__user", "responder__identity__user", "backup__identity__user"))
    sizes = team_sizes([opening.project_id for opening in openings])
    # The backup answers when the contact is away, so both may need checking.
    recent = contact_visits(openings, now) | recent_visitors([opening.backup for opening in openings if opening.backup_id], now)
    for opening in openings:
        project = opening.project
        if project.pk in hidden or project.pk in teams or project.pk in asked or workspace.pk in (project.lead_id, project.mentor_id):
            continue
        team = sizes.get(project.pk, 0) + 1
        if opening.capacity and team >= opening.capacity:
            continue
        question = questions.get(project.pk)
        if not (question or opening.first_task.strip()):
            continue
        contact, _away = contact_for(opening, project, recent)
        alive = project.pk in posted or project.pk in changes or active_recently(contact, now, recent)
        if not alive:
            continue
        theirs = words(opening.roles) | words(opening.looking_for) | words(project.objectives)
        match = sorted({a for a in mine for b in theirs if a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)))})
        if match:
            reason = f"Matches your interest in {match[0]}"
        elif question:
            reason = "A two-minute question, good for a first try"
        else:
            reason = "Has a small first task for newcomers"
        score = 3 * len(match) + (2 if question else 0) + (1 if project.pk in changes else 0)
        rotate = (project.pk + now.timetuple().tm_yday) % 7
        found.append({"project": project, "opening": opening, "question": question, "reason": reason, "contact": contact,
                      "saved": project.pk in saved, "minutes": question.minutes if question else 30,
                      "try": reverse("question", args=[question.pk]) if question else reverse("open-projects") + f"#project-{project.pk}",
                      "rank": (-score, rotate)})
    found.sort(key=lambda row: row["rank"])
    return found[:limit]


def choose_for(workspace, project, op):
    """Save a project for later (save, unsave), or say a suggestion is not for me (dismiss). Returns what to tell them.
    Used by the website and the phone app."""
    if op == "save":
        Dismissal.objects.get_or_create(member=workspace, kind="saved", target=project.pk)
        return f"Saved {project.title}. It stays on Projects to join for when you're ready."
    if op == "unsave":
        Dismissal.objects.filter(member=workspace, kind="saved", target=project.pk).delete()
        return ""
    if op == "dismiss":
        row, created = Dismissal.objects.get_or_create(member=workspace, kind="project", target=project.pk)
        if not created:
            row.created = timezone.now()
            row.save(update_fields=["created"])
        return f"We won't suggest {project.title} again unless you change your interests."
    return ""


@login_required
@require_POST
def choose(request):
    """Save a suggestion for later, or say it's not for me."""
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    from .projects import scoped_projects
    project = get_object_or_404(scoped_projects(workspace), pk=request.POST.get("project"))
    said = choose_for(workspace, project, request.POST.get("op"))
    if said:
        messages.success(request, said)
    target = request.POST.get("next", "")
    return redirect(target if target.startswith("/") and not target.startswith("//") else reverse("dashboard"))
