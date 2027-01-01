"""Brain Break on the website: the library, a game's level map, the play page and its small JSON API, and the steps
from a solved puzzle to Week 1 and a project."""
import json
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from config.behaviour.record import once
from config.dashboard.layout import workspace_context
from config.engage.models import JoinRequest, Opening
from config.engage.views import device_of, manager

from . import bridge, catalogue, daily, engine
from .catalogue import Invalid
from .models import Preference

SOURCES = {"email", "push", "home", "library", "map", "daily", "result", "next"}


def for_staff(request):
    """A management account opening Brain Break: its settings page, with a note on how to play. Members are unaffected."""
    try:
        manager(request)
    except PermissionDenied:
        return None
    messages.info(request, "Brain Break is played from a member account. Switch to one to play; these are its settings.")
    return redirect("brainbreak:manage")


def member(request):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    if not engine.can_play(context["workspace"]):
        raise Http404
    return context, context["workspace"]


def page(context, heading, **extra):
    return {**context, "heading": heading, "active_nav": "Brain Break", "intro": "", **extra}


def source_of(request):
    value = request.GET.get("from", "")
    return value if value in SOURCES else ""


@never_cache
@login_required
def library(request):
    if (to_settings := for_staff(request)) is not None:
        return to_settings
    context, workspace = member(request)
    today = daily.card(workspace)
    summaries = [engine.game_summary(workspace, game) for game in engine.games()]
    skill, state = request.GET.get("skill", ""), request.GET.get("progress", "")
    shown = [row for row in summaries if (not skill or row["skill"] == skill)
             and (not state or (state == "new" and not row["started"]) or (state == "playing" and row["started"] and not row["mastered"])
                  or (state == "mastered" and row["mastered"]))]
    going = [engine.game_summary(workspace, game) for game in engine.continuing(workspace)]
    return render(request, "brainbreak/library.html", page(
        context, "Brain Break", today=today, games=shown, all_games=summaries, continuing=[row for row in going if not row["mastered"]] if len(summaries) > 1 else [],
        skills=sorted({row["skill"] for row in summaries}), skill=skill, state=state, totals=engine.totals(workspace),
        week1=bridge.week1_action(workspace)))


@never_cache
@login_required
def game_page(request, game_id):
    if (to_settings := for_staff(request)) is not None:
        return to_settings
    context, workspace = member(request)
    game = catalogue.game(game_id)
    if game is None or game not in engine.games():
        raise Http404
    return render(request, "brainbreak/game.html", page(context, game.title, game=game, map=engine.level_map(workspace, game)))


@never_cache
@login_required
def play(request, game_id, level, stage):
    if (to_settings := for_staff(request)) is not None:
        return to_settings
    context, workspace = member(request)
    try:
        game, built = engine.require(workspace, game_id, level, stage)
    except engine.Locked as exc:
        messages.info(request, str(exc))
        return redirect("brainbreak:game", game_id=game_id) if catalogue.game(game_id) else redirect("brainbreak:library")
    source = source_of(request)
    attempt = engine.open_attempt(workspace, game_id, level, stage, source=source, device=device_of(request.headers.get("User-Agent")))
    if source in ("email", "push", "daily"):
        once("bb_link_open", workspace, "bb_stage", None, key=f"bb_link_open:{workspace.pk}:{daily.today().isoformat()}:{source}",
             detail=built.key)
    data = engine.payload(game, built, attempt)
    already = data["best"] > 0
    pref = Preference.objects.filter(member=workspace).first()
    api = reverse("brainbreak:api", args=[game_id, level, stage, "op"]).removesuffix("op/")
    return render(request, "brainbreak/play.html", page(
        context, game.title, game=game, built=built, data=data, data_json=json.dumps(data), api=api, already=already,
        level_name=catalogue.LEVEL_NAMES[level], sound=bool(pref and pref.sound),
        next_url=daily.stage_url(game_id, *following, "next") if (following := engine.after(level, stage, engine.skipped(game_id))) else "",
        topic=game.topic, week1=bridge.week1_action(workspace, game), today=daily.card(workspace)))


@never_cache
@login_required
def daily_link(request, day):
    """A link from the email, push or Home for one date. It keeps working later: a solved stage opens for replay."""
    if (to_settings := for_staff(request)) is not None:
        return to_settings
    context, workspace = member(request)
    try:
        when = date.fromisoformat(day)
    except ValueError:
        raise Http404
    source = source_of(request) or "daily"
    row = daily.pick(workspace, when) if when <= daily.today() else None
    if row is None:
        return redirect("brainbreak:library")
    try:
        engine.require(workspace, row.game, row.level, row.stage)
    except engine.Locked:
        return redirect("brainbreak:library")
    if when < daily.today() and daily.done(workspace, row):
        messages.info(request, "You've solved this one. Replay it, or try today's Brain Break from the library.")
    return redirect(daily.stage_url(row.game, row.level, row.stage, source))


def reply(data, status=200):
    return JsonResponse(data, status=status)


@never_cache
@require_POST
def api(request, game_id, level, stage, op):
    """save, hint, complete or restart, as JSON. The client sends its moves; the server replays them and decides."""
    if not request.user.is_authenticated:
        return reply({"error": "Sign in to keep playing."}, 401)
    context = workspace_context(request)
    workspace = context and context["workspace"]
    if not engine.can_play(workspace):
        return reply({"error": "Brain Break isn't available."}, 404)
    try:
        body = json.loads(request.body or b"{}")
        moves, revision = body.get("moves", []), int(body.get("revision", 0))
        seconds = int(body.get("seconds") or 0)
    except (ValueError, TypeError):
        return reply({"error": "Check the supplied fields."}, 400)
    try:
        if op == "save":
            attempt = engine.save(workspace, game_id, level, stage, moves, revision, seconds)
            return reply({"revision": attempt.revision, "saved": True})
        if op == "hint":
            attempt, text = engine.hint(workspace, game_id, level, stage, moves, revision)
            return reply({"revision": attempt.revision, "hints": attempt.hints, "hint": text})
        if op == "restart":
            attempt = engine.save(workspace, game_id, level, stage, [], revision, seconds)
            return reply({"revision": attempt.revision, "saved": True})
        if op == "complete":
            result = engine.complete(workspace, game_id, level, stage, moves, revision, seconds)
            game = catalogue.game(game_id)
            data = result.as_dict()
            if result.next:
                data["nextUrl"] = daily.stage_url(game_id, *result.next, "next")
                data["nextTitle"] = catalogue.stage_of(game_id, *result.next).title
                data["nextLevelName"] = catalogue.LEVEL_NAMES[result.next[0]]
            data["mapUrl"] = reverse("brainbreak:game", args=[game_id])
            data["projectsUrl"] = reverse("brainbreak:projects") + f"?game={game_id}"
            data["lit"] = game.topic.get("lit", "Solved!")
            data["question"] = game.topic.get("question", "")
            data["week1"] = bridge.week1_action(workspace, game) if engine.on(engine.SUGGEST) else None
            data["invite"] = result.first and data["week1"] is not None and data["week1"]["state"] in ("start", "resume", "ready", "revision")
            if data["invite"]:
                once("bb_week1_invite", workspace, "bb_stage", None, key=f"bb_week1_invite:{workspace.pk}:{result.key}", detail=result.key)
            return reply(data)
    except engine.Locked as exc:
        return reply({"error": str(exc)}, 403)
    except engine.Stale as exc:
        attempt = exc.attempt
        return reply({"error": "This game was saved on another device or tab. Carry on from there.", "conflict": True,
                      "attempt": {"revision": attempt.revision, "moves": attempt.moves, "hints": attempt.hints} if attempt else None},
                     409)
    except Invalid as exc:
        return reply({"error": str(exc), "invalid": True}, 422)
    raise Http404


@never_cache
@login_required
def week1(request):
    """From a game to Week 1: note which game it came from (so the draft can suggest), then open the draft."""
    context, workspace = member(request)
    game = catalogue.game(request.GET.get("game", ""))
    if game:
        request.session["bb_game"] = game.id
    task = bridge.week1_task(workspace)
    if task is None:
        return redirect(reverse("brainbreak:projects") + (f"?game={game.id}" if game else ""))
    once("bb_week1_open", workspace, "task", task.pk, key=f"bb_week1_open:{workspace.pk}:{task.pk}", detail=game.id if game else "")
    try:
        step = int(request.GET.get("step", ""))
    except ValueError:
        step = None
    return redirect(bridge.draft_url(task, step))


@never_cache
@login_required
def projects(request):
    context, workspace = member(request)
    game = catalogue.game(request.GET.get("game", "")) or engine.last_game(workspace)
    rows = bridge.matches(workspace, game) if engine.on(engine.SUGGEST) else []
    from config.dashboard.member_home import live_questions
    question = live_questions(workspace).first() if not rows else None
    return render(request, "brainbreak/projects.html", page(context, "Teams to join", game=game, rows=rows, question=question,
                                                            week1=bridge.week1_action(workspace, game)))


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def join(request, pk):
    """Ask to join, with a role and a note. The member sees what the lead will see and confirms; the request itself goes
    through the usual Projects workflow, which checks duplicates, capacity and who decides."""
    context, workspace = member(request)
    from config.engage.projects import scoped_projects
    from config.operations import models as m
    opening = get_object_or_404(Opening.objects.select_related("project", "project__lead__identity__user"),
                                project__in=scoped_projects(workspace), project_id=pk)
    project = opening.project
    roles = [line.strip() for line in opening.roles.splitlines() if line.strip()] or ["Team member"]
    existing = JoinRequest.objects.filter(project=project, member=workspace).first()
    size = project.roster.filter(ended=None).count()
    state = ("member" if project.lead_id == workspace.pk or m.ProjectMember.objects.filter(project=project, participant=workspace, ended=None).exists()
             else "pending" if existing and existing.decided is None
             else "accepted" if existing and existing.accepted
             else "declined" if existing and existing.accepted is False
             else "closed" if opening.closed
             else "full" if opening.capacity and size + 1 >= opening.capacity
             else "open")
    role = request.POST.get("role", "") if request.method == "POST" else ""
    note = request.POST.get("message", "").strip()[:600] if request.method == "POST" else ""
    preview = request.method == "POST" and state == "open" and role in roles
    if request.method == "POST" and state == "open" and role not in roles:
        messages.error(request, "Choose the role you'd like first.")
    from config.engage.projects import name_of
    return render(request, "brainbreak/join.html", page(
        context, f"Join {project.title}", project=project, opening=opening, roles=roles, state=state, existing=existing,
        role=role, note=note, preview=preview, lead_name=name_of(project.lead), me=name_of(workspace),
        back=reverse("brainbreak:join", args=[project.pk])))


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def preferences(request):
    context, workspace = member(request)
    pref, _made = Preference.objects.get_or_create(member=workspace)
    if request.method == "POST":
        pref.email = request.POST.get("email") == "1"
        pref.push = request.POST.get("push") == "1"
        pref.sound = request.POST.get("sound") == "1"
        pref.save()
        messages.success(request, "Saved. You'll get at most one Brain Break reminder a day, and none on days you've already played.")
        return redirect("brainbreak:preferences")
    return render(request, "brainbreak/preferences.html", page(context, "Brain Break reminders", pref=pref))
