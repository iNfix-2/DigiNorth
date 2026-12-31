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

from .drafts import AREA_WHO, AREAS, BARE, STARTERS, WRITABLE, filled, form_for, open_draft, save
from .models import FirstStep, Post

LONGEST = 800
POSTS_PER_HOUR = 6
# First win (switch first_win): "Not now" puts the card aside until the next visit, and twice in all is the end of it.
SKIPS = 2
NEXT_VISIT = timedelta(hours=1)
# How long after saving the member is offered to share their first step as their hello.
SHARE_OFFER = timedelta(days=3)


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


def first_win():
    """The lighter first step is for the website only: the phone app keeps its own two-field first step."""
    from config.behaviour.features import for_web
    return for_web("first_win")


def skips(workspace):
    from config.behaviour.models import Event
    return list(Event.objects.filter(key__startswith=f"first_skip:{workspace.pk}:").order_by("at").values_list("at", flat=True))


def offer_now(workspace, now=None):
    """can_offer, and not put aside: no "Not now" in this visit, and fewer than two in all."""
    task = can_offer(workspace)
    if task is None:
        return None
    done = skips(workspace)
    if len(done) >= SKIPS or (done and (now or timezone.now()) - done[-1] < NEXT_VISIT):
        return None
    return task


def share_offer(workspace, now=None):
    """The member saved a private first step in the last 3 days, has never posted, and hasn't chosen to keep it private."""
    from config.behaviour.models import Event
    step = FirstStep.objects.filter(workspace=workspace, audience=FirstStep.Audience.PRIVATE, post=None).first()
    if (step is None or (now or timezone.now()) - step.created > SHARE_OFFER or Post.objects.filter(author=workspace).exists()
            or Event.objects.filter(key=f"first_keep:{workspace.pk}").exists()):
        return None
    return step


def first_words(workspace, step):
    """The words of the first step as they stand in the Week 1 draft now: the sentence, then why, if they wrote it."""
    from .models import Draft
    draft = Draft.objects.filter(task=step.task, author=workspace).first() if step.task_id else None
    data = (draft.data if draft else None) or {}
    who = " ".join(str(data.get("who", "")).split())
    why = " ".join(str(data.get("why", "")).split())
    return " ".join(part for part in (who, why) if part and part not in BARE)


def hello_with(workspace, step):
    """A hello built only from what the member told us and their own sentence, for them to change before it goes up."""
    from config.dashboard.member_home import hello_text
    words = first_words(workspace, step).rstrip()
    if words and words[-1] not in ".!?":
        words += "."
    return (hello_text(workspace).rstrip() + (f" A problem I've noticed: {words}" if words else "")).strip()


def light_form(workspace):
    """The chips and starters for the one-sentence first step, as the Week 1 editor shows them."""
    from .drafts import example_groups, examples_on, starter_groups
    return {"areas": AREAS, "starters": starter_groups("who", {}), "who_starters": STARTERS["who"],
            "examples": example_groups() if examples_on() else []}


def post_body(who, why):
    if not why:
        # The one-sentence first step (first_win) has no second answer: the sentence is the post.
        return f"A problem I've noticed\n\n{who}"
    return f"A problem I've noticed\n\nWho faces it: {who}\n\nWhy it matters: {why}"


def share(workspace, step, who, why):
    if Post.objects.filter(author=workspace, created__gte=timezone.now() - timedelta(hours=1)).count() >= POSTS_PER_HOUR:
        return None
    post = Post.objects.create(author=workspace, kind=Post.Kind.UPDATE, body=post_body(who, why)[:3000])
    step.post, step.audience = post, FirstStep.Audience.COMMUNITY
    step.save(update_fields=["post", "audience"])
    return post


def save_first(workspace, task, who, why, audience, area=""):
    """Persist the answers and the explicit audience together for web and mobile. The website's first win may leave out
    why (one sentence is enough) and adds the area tapped."""
    from config.behaviour.record import once
    with transaction.atomic():
        step = FirstStep.objects.create(workspace=workspace, task=task, audience=FirstStep.Audience.PRIVATE)
        draft = open_draft(workspace, task)
        data = dict(draft.data or {})
        if filled(data, "who") or filled(data, "why"):
            raise IntegrityError("part 1 already has words")
        data.update({key: value for key, value in (("who", who), ("why", why), ("area", area)) if value})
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
    if request.POST.get("do") in ("skip", "keep"):
        return put_aside(request, workspace, request.POST["do"])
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
    area = request.POST.get("area", "") if request.POST.get("area", "") in AREAS else ""
    if first_win() and request.POST.get("light") == "1":
        # One sentence is enough, and it stays private: sharing is offered after it's saved, never before.
        audience = audience or FirstStep.Audience.PRIVATE
        if not who or who in BARE:
            messages.error(request, "Finish the sentence in your own words, then save it.")
            return redirect(home + "#m-next-title")
    elif not who or not why:
        messages.error(request, "Write a few words in both boxes: who faces the problem, and why it matters to them.")
        return redirect(home + "#m-next-title")
    if audience not in FirstStep.Audience.values:
        messages.error(request, "Choose who can see it: Community, or only you.")
        return redirect(home + "#m-next-title")
    try:
        post = save_first(workspace, task, who, why, audience, area)
    except IntegrityError:
        messages.error(request, "That didn't save, so nothing was posted. Please try again, or open your Week 1 draft.")
        return redirect(home)
    if post:
        messages.success(request, "Shared in Community, and saved as part 1 of your Week 1 draft.")
    elif first_win() and request.POST.get("light") == "1":
        messages.success(request, "Saved. That's the first part of your Week 1. Only you can see it.")
    else:
        messages.success(request, "Saved privately as part 1 of your Week 1 draft. Only you can see it.")
    return redirect(home)


def put_aside(request, workspace, what):
    """Not now on the first step (at most twice), or Keep it private on the offer to share it as a hello."""
    from config.behaviour.record import once
    if what == "skip":
        number = len(skips(workspace)) + 1
        if number <= SKIPS:
            once("first_skip", workspace, key=f"first_skip:{workspace.pk}:{number}", detail=str(number))
        messages.info(request, "No problem. It's here when you want it.")
    else:
        once("first_keep", workspace, key=f"first_keep:{workspace.pk}")
        messages.info(request, "Kept private. You can share it from your Week 1 whenever you like.")
    return redirect("dashboard")


def adopt_entry(workspace, post, area=""):
    """A 'Map one problem' entry from someone with no first step yet: it is their first step, shared, and part 1 of their
    Week 1 draft when that part is still empty. Words already in the draft are never touched."""
    from config.behaviour.record import once
    task = can_offer(workspace)
    if task is None:
        return
    area = area if area in AREAS else ""
    try:
        with transaction.atomic():
            FirstStep.objects.create(workspace=workspace, task=task, audience=FirstStep.Audience.COMMUNITY, post=post)
            draft = open_draft(workspace, task)
            data = dict(draft.data or {})
            if filled(data, "who") or filled(data, "why"):
                raise IntegrityError("part 1 already has words")
            data.update({key: value for key, value in (("who", " ".join(post.body.split())[:LONGEST]), ("area", area)) if value})
            saved, _row = save(draft, data, draft.version, step=1)
            if not saved:
                raise IntegrityError("the draft changed while saving")
    except IntegrityError:
        return
    once("first_step", workspace, "task", task.pk, key=f"first_step:{workspace.pk}", detail="challenge")


def link_hello(workspace, post):
    """The member posted their hello from the first-step offer: the private first step is now shared, as that post."""
    from config.behaviour.record import once
    with transaction.atomic():
        step = FirstStep.objects.select_for_update().filter(workspace=workspace, audience=FirstStep.Audience.PRIVATE, post=None).first()
        if step is None:
            return
        step.post, step.audience = post, FirstStep.Audience.COMMUNITY
        step.save(update_fields=["post", "audience"])
    once("first_step_shared", workspace, "post", post.pk, key=f"first_step_shared:{workspace.pk}", detail="hello")


def share_now(workspace):
    """A member who kept their first step private chooses to share it now, with the words as they are in the draft.
    Returns (post, None), or (None, why it wasn't shared). The website and the phone app both use it."""
    from config.behaviour.record import once
    from .models import Draft
    step = FirstStep.objects.filter(workspace=workspace, audience=FirstStep.Audience.PRIVATE, post=None).first()
    if step is None:
        return None, "There's nothing private to share."
    draft = Draft.objects.filter(task=step.task, author=workspace).first() if step.task_id else None
    data = (draft.data if draft else None) or {}
    who, why = " ".join(str(data.get("who", "")).split())[:LONGEST], " ".join(str(data.get("why", "")).split())[:LONGEST]
    # The one-sentence first step has only who; the two-answer one needs both, as before.
    if not who or (not why and who in BARE):
        return None, "Part 1 of your Week 1 draft is empty now, so there's nothing to share."
    with transaction.atomic():
        step = FirstStep.objects.select_for_update().get(pk=step.pk)
        if step.post_id:
            return step.post, None
        post = share(workspace, step, who, why)
    if post is None:
        return None, "That's a lot of posts in one hour. Please wait a little before sharing."
    once("first_step_shared_later", workspace, "post", post.pk, key=f"first_step_shared_later:{workspace.pk}")
    return post, None


def share_later(request, workspace):
    post, problem = share_now(workspace)
    if problem:
        (messages.info if post is None and problem.startswith("There's nothing") else messages.error)(request, problem)
        return redirect("dashboard")
    messages.success(request, "Shared in Community.")
    return redirect("community-post", pk=post.pk)
