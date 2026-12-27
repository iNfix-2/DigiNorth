"""The two-minute first step on Home: one problem a member has noticed, in two short fields.

The member chooses who sees it before anything is saved: Community (members and staff can read and reply) or only them.
Either way it becomes part 1 of their Week 1 draft. It never overwrites words already in that draft, never changes a
deadline, and can be saved only once (FirstStep is one row per member), so a double tap cannot post twice. A private
first step can be shared later, by the member, from Home.
"""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from config.accounts.models import Role
from config.dashboard.layout import workspace_context
from config.operations import models as m

from .drafts import WRITABLE, filled, form_for, open_draft, save
from .models import FirstStep, Post

LONGEST = 800
POSTS_PER_HOUR = 6


def week1_for(workspace):
    tasks = m.Task.objects.filter(assignee=workspace, demo=workspace.identity.development_only, status__in=WRITABLE).order_by("due", "pk")
    return next((task for task in tasks if form_for(task) == "week1"), None)


def can_offer(workspace):
    """Offer the card only to a member with Week 1 open, no first step yet and nothing written in part 1."""
    from config.behaviour.features import feature
    if workspace.role != Role.MEMBER or not feature("first_share") or FirstStep.objects.filter(workspace=workspace).exists():
        return None
    task = week1_for(workspace)
    if task is None:
        return None
    from .models import Draft
    draft = Draft.objects.filter(task=task, author=workspace).first()
    if draft and (filled(draft.data or {}, "who") or filled(draft.data or {}, "why")):
        return None
    return task


def post_body(who, why):
    return f"A problem I've noticed\n\nWho faces it: {who}\n\nWhy it matters: {why}"


def share(workspace, step, who, why):
    if Post.objects.filter(author=workspace, created__gte=timezone.now() - timedelta(hours=1)).count() >= POSTS_PER_HOUR:
        return None
    post = Post.objects.create(author=workspace, kind=Post.Kind.UPDATE, body=post_body(who, why)[:3000])
    step.post, step.audience = post, FirstStep.Audience.COMMUNITY
    step.save(update_fields=["post", "audience"])
    return post


def save_first(workspace, task, who, why, audience):
    """Persist both answers and the explicit audience together for web and mobile."""
    from config.behaviour.record import once
    with transaction.atomic():
        step = FirstStep.objects.create(workspace=workspace, task=task, audience=FirstStep.Audience.PRIVATE)
        draft = open_draft(workspace, task)
        data = dict(draft.data or {})
        if filled(data, "who") or filled(data, "why"):
            raise IntegrityError("part 1 already has words")
        data.update({"who": who, "why": why})
        saved, _row = save(draft, data, draft.version, step=1)
        if not saved:
            raise IntegrityError("the draft changed while saving")
        post = share(workspace, step, who, why) if audience == FirstStep.Audience.COMMUNITY else None
        if audience == FirstStep.Audience.COMMUNITY and post is None:
            raise IntegrityError("too many posts")
    once("first_step", workspace, "task", task.pk, key=f"first_step:{workspace.pk}", detail=audience)
    return post


@login_required
@require_POST
def first_step(request):
    context = workspace_context(request)
    if context is None or context["workspace"].role != Role.MEMBER:
        raise PermissionDenied
    workspace = context["workspace"]
    home = reverse("dashboard")
    if request.POST.get("do") == "share":
        return share_later(request, workspace)
    existing = FirstStep.objects.filter(workspace=workspace).first()
    if existing:
        messages.info(request, "Your first step is already saved. Nothing new was posted.")
        return redirect(home)
    task = can_offer(workspace)
    if task is None:
        messages.info(request, "Part 1 of your Week 1 draft already has your words, so nothing was changed.")
        return redirect(home)
    who = " ".join(request.POST.get("who", "").split())[:LONGEST]
    why = " ".join(request.POST.get("why", "").split())[:LONGEST]
    audience = request.POST.get("audience", "")
    if not who or not why:
        messages.error(request, "Write a few words in both boxes: who faces the problem, and why it matters to them.")
        return redirect(home + "#m-next-title")
    if audience not in FirstStep.Audience.values:
        messages.error(request, "Choose who can see it: Community, or only you.")
        return redirect(home + "#m-next-title")
    try:
        post = save_first(workspace, task, who, why, audience)
    except IntegrityError:
        messages.error(request, "That didn't save, so nothing was posted. Please try again, or open your Week 1 draft.")
        return redirect(home)
    if post:
        messages.success(request, "Shared in Community, and saved as part 1 of your Week 1 draft.")
    else:
        messages.success(request, "Saved privately as part 1 of your Week 1 draft. Only you can see it.")
    return redirect(home)


def share_later(request, workspace):
    """A member who kept their first step private chooses to share it now, with the words as they are in the draft."""
    from config.behaviour.record import once
    from .models import Draft
    step = FirstStep.objects.filter(workspace=workspace, audience=FirstStep.Audience.PRIVATE, post=None).first()
    if step is None:
        messages.info(request, "There's nothing private to share.")
        return redirect("dashboard")
    draft = Draft.objects.filter(task=step.task, author=workspace).first() if step.task_id else None
    data = (draft.data if draft else None) or {}
    who, why = " ".join(str(data.get("who", "")).split())[:LONGEST], " ".join(str(data.get("why", "")).split())[:LONGEST]
    if not who or not why:
        messages.error(request, "Part 1 of your Week 1 draft is empty now, so there's nothing to share.")
        return redirect("dashboard")
    with transaction.atomic():
        step = FirstStep.objects.select_for_update().get(pk=step.pk)
        if step.post_id:
            return redirect("dashboard")
        post = share(workspace, step, who, why)
    if post is None:
        messages.error(request, "That's a lot of posts in one hour. Please wait a little before sharing.")
        return redirect("dashboard")
    once("first_step_shared_later", workspace, "post", post.pk, key=f"first_step_shared_later:{workspace.pk}")
    messages.success(request, "Shared in Community.")
    return redirect("community-post", pk=post.pk)
