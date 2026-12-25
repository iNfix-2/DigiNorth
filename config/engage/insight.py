"""Participation figures: the difference between opening a page, doing something useful and coming back to do more.

Counting rules come from the member-return brief. Days are Lagos (WAT) calendar days. Practice accounts, staff, views,
cheers and autosaves never count. Every rate shows its top and bottom number, and a zero bottom says "No data yet".
"""
from collections import defaultdict
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from config.operations import models as m

from . import jobs
from .followups import answered
from .models import ChangeReply, Contribution, Email, Visit
from .views import manager

TARGETS = {"contributors": 12, "repeat": 8, "coverage": 80}
SHARED_FIRST = ("post", "entry", "answer")


def day(moment):
    return timezone.localtime(moment).date()


def rate(top, bottom):
    return {"top": top, "bottom": bottom, "percent": round(100 * top / bottom) if bottom else None}


def eligible(cohort=None):
    """The members being measured: everyone who can sign in, or one cohort for a pilot."""
    people = jobs.members()
    if cohort:
        people = people.filter(operational_tasks__cohort=cohort).distinct()
    return list(people)


def figures(cohort=None, days=7, now=None):
    now = now or timezone.now()
    start = now - timedelta(days=days)
    people = eligible(cohort)
    ids = {person.pk for person in people}
    contributions = list(Contribution.objects.filter(workspace_id__in=ids).order_by("at"))
    in_period = [row for row in contributions if row.at >= start]
    first_ever = {}
    for row in contributions:
        first_ever.setdefault(row.workspace_id, row)
    reached = set(Visit.objects.filter(workspace_id__in=ids, started__gte=start).values_list("workspace_id", flat=True))
    reached |= {person.pk for person in people if person.identity.user.last_login and person.identity.user.last_login >= start}
    contributors = {row.workspace_id for row in in_period}
    new = {pk for pk, row in first_ever.items() if row.at >= start}
    # Repeat: two or more different Lagos days within the last seven days.
    week = now - timedelta(days=7)
    days_by_person = defaultdict(set)
    for row in contributions:
        if row.at >= week:
            days_by_person[row.workspace_id].add(day(row.at))
    repeat = {pk for pk, found in days_by_person.items() if len(found) >= 2}
    # Next-day return over complete days only (today is not finished yet).
    by_day = defaultdict(set)
    for row in in_period:
        by_day[day(row.at)].add(row.workspace_id)
    today = day(now)
    top = bottom = 0
    for date, who in by_day.items():
        following = date + timedelta(days=1)
        if following >= today:
            continue
        bottom += len(who)
        top += len(who & by_day.get(following, set()))
    # Response coverage: first shared contributions at least 24 hours old that got a useful reply within 24 hours.
    firsts = {}
    for row in contributions:
        if row.kind in SHARED_FIRST:
            firsts.setdefault(row.workspace_id, row)
    old_enough = [row for row in firsts.values() if row.at >= start and row.at <= now - timedelta(hours=24)]
    covered = sum(1 for row in old_enough if answered(row))
    # Outcome: after feedback, people who revised, replied to a team's change or took a new project step.
    revised = set(m.Submission.objects.filter(author_id__in=ids, version__gte=2, created__gte=start).values_list("author_id", flat=True))
    replied = set(ChangeReply.objects.filter(member_id__in=ids, created__gte=start).values_list("member_id", flat=True))
    outcome = revised | replied
    funnel = [
        ("Emailed", Email.objects.filter(workspace_id__in=ids, created__gte=start).exclude(status=Email.Status.SKIPPED).values("workspace").distinct().count()),
        ("Delivered", Email.objects.filter(workspace_id__in=ids, created__gte=start, status=Email.Status.DELIVERED).values("workspace").distinct().count()),
        ("Opened a link", Email.objects.filter(workspace_id__in=ids, created__gte=start, clicked__isnull=False).values("workspace").distinct().count()),
        ("Opened DigiNorth", len(reached)),
        ("Reached the item", Visit.objects.filter(workspace_id__in=ids, started__gte=start).exclude(source="").values("workspace").distinct().count()),
        ("First contribution", len(new)),
        ("Got feedback", sum(1 for row in old_enough if answered(row, within=None))),
        ("Contributed again", len(repeat)),
    ]
    return {
        "people": len(people), "setup": jobs.not_set_up().count(), "days": days, "start": start, "now": now,
        "reach": rate(len(reached), len(people)), "contributors": len(contributors), "new": len(new),
        "repeat": rate(len(repeat), len(people)), "next_day": rate(top, bottom), "coverage": rate(covered, len(old_enough)),
        "outcome": len(outcome), "funnel": funnel, "funnel_top": max([value for _label, value in funnel] + [1]),
        "kinds": sorted(((kind, sum(1 for row in in_period if row.kind == kind)) for kind in {row.kind for row in in_period}), key=lambda x: -x[1]),
        "targets": TARGETS, "partial": start < (contributions[0].at if contributions else now),
    }


@never_cache
@login_required
@require_safe
def participation(request):
    context = manager(request)
    cohorts = list(m.Cohort.objects.filter(scope=context["workspace"].scope).order_by("title"))
    chosen = next((row for row in cohorts if str(row.pk) == request.GET.get("cohort")), None)
    days = int(request.GET.get("days", "7")) if request.GET.get("days", "7") in ("7", "14", "30") else 7
    found = figures(chosen, days)
    return render(request, "engage/participation.html", {
        **context, "heading": "Participation", "active_nav": "Insights", "operations_page": True,
        "intro": "Who opened DigiNorth, who did something useful, and who came back to do more.",
        "f": found, "cohorts": cohorts, "cohort": chosen, "day_choices": (7, 14, 30),
    })
