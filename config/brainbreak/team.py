"""A new member's first team task (switch team_first): made when a lead says yes, answered in a short thread that only
the team sees, with the lead (or the person who accepted) as the named reviewer. Nothing is shared until the member
has read exactly what will be shared and confirmed it."""
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from config.behaviour.record import once
from config.dashboard.layout import workspace_context
from config.engage.models import ProjectTodo

from .models import FirstTask, FirstTaskMessage

DEFAULT = "Say hello to the team and tell them one thing you'd like to work on first."


def on():
    from config.behaviour.features import feature
    return feature("team_first")


def on_accept(row, decider, opening):
    """Called when a join request is accepted. Returns the first task's address, or "" with the switch off."""
    if not on():
        return ""
    prompt = ((opening.first_task if opening else "") or DEFAULT).strip()[:600]
    task, made = FirstTask.objects.get_or_create(member=row.member, project=row.project,
                                                 defaults={"reviewer": decider, "prompt": prompt})
    if made:
        task.todo = ProjectTodo.objects.create(project=row.project, title=("First task: " + prompt)[:200], owner=row.member,
                                               created_by=decider)
        task.save(update_fields=["todo"])
    return reverse("brainbreak:team-task", args=[task.pk])


def name_of(workspace):
    from config.engage.projects import name_of as named
    return named(workspace)


def can_see(workspace, task):
    from config.engage.teams import on_team
    return workspace.pk in (task.member_id, task.reviewer_id, task.project.lead_id) or on_team(workspace, task.project)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def task_page(request, pk):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    task = get_object_or_404(FirstTask.objects.select_related("project", "reviewer__identity__user", "member__identity__user"), pk=pk)
    if not can_see(workspace, task):
        raise PermissionDenied
    back = reverse("brainbreak:team-task", args=[task.pk])
    body = " ".join(request.POST.get("body", "").split())[:1500] if request.method == "POST" else ""
    preview = False
    if request.method == "POST":
        op = request.POST.get("op")
        if not body:
            messages.error(request, "Write your answer first.")
        elif op == "preview":
            preview = True
        elif op == "send":
            try:
                with transaction.atomic():
                    FirstTaskMessage.objects.create(task=task, author=workspace, body=body,
                                                    token=str(request.POST.get("token", ""))[:40] or uuid.uuid4().hex)
            except IntegrityError:
                return redirect(back + "#thread")  # a repeated tap: it was already sent
            from config.engage.community import tell
            if workspace.pk == task.member_id:
                if task.answered is None:
                    task.answered = timezone.now()
                    task.save(update_fields=["answered"])
                    if task.todo_id:
                        ProjectTodo.objects.filter(pk=task.todo_id, done=None).update(done=timezone.now(), done_by=workspace)
                    once("bb_first_task_done", workspace, "project", task.project_id, key=f"bb_first_task_done:{task.pk}")
                tell(task.reviewer, f"engage:first-task:{task.pk}:{timezone.now():%Y%m%d%H%M%S}",
                     f"{name_of(workspace)} answered their first task on {task.project.title}"[:160], body[:300], back, target=task.project_id)
            else:
                tell(task.member, f"engage:first-task-reply:{task.pk}:{timezone.now():%Y%m%d%H%M%S}",
                     f"{name_of(workspace)} replied to your first task"[:160], body[:300], back, target=task.project_id)
                once("bb_first_task_reply", task.member, "project", task.project_id, key=f"bb_first_task_reply:{task.pk}")
            messages.success(request, "Shared with the team.")
            return redirect(back + "#thread")
    return render(request, "brainbreak/team_task.html", {
        **context, "heading": "Your first team task", "active_nav": "Projects", "intro": "", "task": task,
        "thread": list(task.messages.select_related("author__identity__user")), "mine": workspace.pk == task.member_id,
        "reviewer": name_of(task.reviewer), "body": body, "preview": preview, "token": uuid.uuid4().hex,
        "team_url": reverse("project-page", args=[task.project_id]) + "#team"})
