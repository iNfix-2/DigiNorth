"""Brain Break settings for management: who sees it, today's game, retiring a game or stage, and which teams a game
points to. Switches stay on the Behaviour page, where each change is audited. Every change here is audited too.

In staging (debug on, no email key) the page also shows the outbox: the reminder emails and phone notices that would
have gone out. Nothing there is ever delivered."""
from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from config.behaviour.features import FEATURES, feature
from config.engage.models import Email
from config.engage.views import manager
from config.operations import services as s
from config.operations.models import Cohort, Notice, Project

from . import catalogue, daily, reminders
from .models import Featured, GameState, PilotCohort, ProjectMatch

SWITCHES = ("brain_break", "bb_remind", "bb_suggest", "team_first")


def staging():
    """The outbox shows only where nothing can be delivered: debug on and no email key."""
    return settings.DEBUG and not settings.RESEND_API_KEY


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def page(request):
    context = manager(request)
    me = context["workspace"]
    if request.method == "POST":
        act(request, me)
        return redirect(reverse("brainbreak:manage") + "#" + request.POST.get("op", ""))
    today = daily.today()
    chosen = dict(Featured.objects.filter(day__gte=today, day__lt=today + timedelta(days=14)).values_list("day", "game"))
    out = set(GameState.objects.filter(retired__isnull=False).values_list("game", "level", "stage"))
    data = {
        **context, "heading": "Brain Break settings", "active_nav": "Insights", "operations_page": True,
        "intro": "Who sees Brain Break, which game is today's, and which teams a game points to. Changes apply from the next page anyone opens.",
        "switches": [{"key": key, "label": FEATURES[key][1], "on": feature(key)} for key in SWITCHES],
        "pilots": PilotCohort.objects.select_related("cohort").order_by("cohort__title"),
        "cohorts": Cohort.objects.filter(status__in=("planned", "active")).exclude(pk__in=PilotCohort.objects.values("cohort_id")).order_by("title"),
        "days": [{"day": day, "game": daily.featured(day), "chosen": day in chosen} for day in (today + timedelta(days=n) for n in range(14))],
        "games": [{"game": game, "retired": (game.id, 0, 0) in out,
                   "stages": [{"level": level, "stage": stage, "title": game.stage(level, stage).title, "retired": (game.id, level, stage) in out}
                              for level, stage in catalogue.order()]} for game in catalogue.GAMES],
        "matches": ProjectMatch.objects.select_related("project").order_by("game", "project__title"),
        "projects": Project.objects.filter(opening__closed__isnull=True, opening__waiting_check=False).order_by("title"),
        "staging": staging(),
    }
    if data["staging"]:
        emails = Email.objects.filter(kind=reminders.EMAIL_KIND).select_related("workspace__identity__user").order_by("-pk")
        shown = request.GET.get("email", "")
        data.update(outbox=emails[:20], shown=emails.filter(pk=shown).first() if shown.isdigit() else None,
                    pushes=Notice.objects.filter(event_key__startswith="engage:brainbreak:").select_related("workspace__identity__user").order_by("-pk")[:20])
    return render(request, "brainbreak/manage.html", data)


def act(request, me):
    op, post = request.POST.get("op", ""), request.POST
    if op == "pilot-add":
        cohort = Cohort.objects.filter(pk=post.get("cohort", "0") if post.get("cohort", "").isdigit() else 0).first()
        if cohort:
            PilotCohort.objects.get_or_create(cohort=cohort, defaults={"added_by": me})
            s.audit(me, "brainbreak_pilot", cohort.pk, after={"cohort": cohort.pk, "pilot": True})
            messages.success(request, f"{cohort.title} can now see Brain Break. Members outside the listed cohorts can't.")
    elif op == "pilot-remove":
        row = PilotCohort.objects.filter(pk=post.get("pilot", "0") if post.get("pilot", "").isdigit() else 0).select_related("cohort").first()
        if row:
            s.audit(me, "brainbreak_pilot", row.cohort_id, before={"cohort": row.cohort_id, "pilot": True})
            row.delete()
            messages.success(request, f"{row.cohort.title} removed." + ("" if PilotCohort.objects.exists() else " No cohorts are listed, so every member sees Brain Break when it's on."))
    elif op == "featured":
        try:
            day = date.fromisoformat(post.get("day", ""))
        except ValueError:
            day = None
        game = post.get("game", "")
        if day is None or day < daily.today():
            messages.error(request, "Choose today or a later date.")
        elif game == "":
            Featured.objects.filter(day=day).delete()
            s.audit(me, "brainbreak_featured", 0, after={"day": day.isoformat(), "game": ""})
            messages.success(request, f"{day:%-d %B}: back to the usual turn.")
        elif any(row.id == game for row in catalogue.GAMES):
            Featured.objects.update_or_create(day=day, defaults={"game": game, "chosen_by": me})
            s.audit(me, "brainbreak_featured", 0, after={"day": day.isoformat(), "game": game})
            messages.success(request, f"{day:%-d %B}: {catalogue.game(game).title}. Members who already got that day's pick keep theirs.")
    elif op in ("retire", "restore"):
        game = post.get("game", "")
        try:
            level, stage = int(post.get("level", "0")), int(post.get("stage", "0"))
        except ValueError:
            return
        if not any(row.id == game for row in catalogue.GAMES) or (level, stage) != (0, 0) and (level, stage) not in catalogue.order():
            return
        row, _new = GameState.objects.get_or_create(game=game, level=level, stage=stage)
        row.retired = timezone.now() if op == "retire" else None
        row.note, row.changed_by = post.get("note", "")[:200], me
        row.save()
        s.audit(me, f"brainbreak_{op}", 0, after={"game": game, "level": level, "stage": stage}, reason=row.note)
        what = catalogue.game(game).title + ("" if (level, stage) == (0, 0) else f", level {level} stage {stage}")
        messages.success(request, f"{what}: {'retired. Progress and stars are kept' if op == 'retire' else 'back in play'}.")
    elif op == "match-add":
        game, project = post.get("game", ""), Project.objects.filter(pk=post.get("project", "0") if post.get("project", "").isdigit() else 0).first()
        if project and any(row.id == game for row in catalogue.GAMES):
            try:
                ProjectMatch.objects.get_or_create(game=game, project=project, defaults={"added_by": me})
            except IntegrityError:
                pass
            s.audit(me, "brainbreak_match", project.pk, after={"game": game, "project": project.pk})
            messages.success(request, f"{project.title} is suggested first after {catalogue.game(game).title}.")
    elif op == "match-remove":
        row = ProjectMatch.objects.filter(pk=post.get("match", "0") if post.get("match", "").isdigit() else 0).first()
        if row:
            s.audit(me, "brainbreak_match", row.project_id, before={"game": row.game, "project": row.project_id})
            row.delete()
            messages.success(request, "Removed. Teams are still suggested by what they're about.")
    elif op == "outbox-run" and staging():
        written = reminders.send_daily(timezone.now())
        messages.success(request, f"{written} reminder{'s' if written != 1 else ''} written to the outbox. Nothing was delivered."
                         if written or reminders.SEND_FROM <= timezone.localtime(timezone.now(), daily.LAGOS).hour < reminders.SEND_UNTIL
                         else "Reminders are only written between 9 am and 7 pm Lagos time.")
