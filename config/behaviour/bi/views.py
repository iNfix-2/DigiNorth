"""Behavioural Intelligence pages and JSON endpoints. Management (whole ecosystem) only, checked on every request."""
import json
import os
import uuid

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from . import followups as F
from . import improve as I
from . import payload as P
from . import scope as S
from .followups import Problem

PAGES = P.PAGES


def as_json(data, status=200):
    response = JsonResponse(data, status=status, json_dumps_params={"separators": (",", ":")})
    response["Cache-Control"] = "no-store"
    return response


def guarded(view):
    """Login, manager scope, JSON errors. Writes must be POST with the CSRF token (Django's middleware) and a token."""
    @never_cache
    @login_required
    def wrapper(request, *args, **kwargs):
        try:
            scope = S.from_request(request)
        except PermissionDenied:
            return as_json({"error": "You don't have access to Behavioural Intelligence.", "code": "access"}, 403)
        try:
            return view(request, scope, *args, **kwargs)
        except Problem as problem:
            return as_json({"error": problem.message, "field": problem.field, **problem.extra}, problem.status)
    wrapper.__name__ = view.__name__
    return wrapper


def body(request):
    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        raise Problem("The request could not be read.")
    if not isinstance(data, dict):
        raise Problem("The request could not be read.")
    return data


def token_of(data):
    try:
        return uuid.UUID(str(data.get("token")))
    except (TypeError, ValueError):
        raise Problem("Missing request token. Reload the page and try again.")


@never_cache
@login_required
@require_GET
def shell(request, page="home"):
    if page not in PAGES:
        raise Http404
    try:
        scope = S.from_request(request)
    except PermissionDenied:
        raise
    from . import assistant
    boot = {"page": page, "base": reverse("bi-home"), "api": reverse("bi-data").rsplit("data/", 1)[0],
            "assistant": assistant.status(), "dashboard": reverse("dashboard"), "behaviour": reverse("behaviour"),
            "dataLabel": os.environ.get("DIGINORTH_BI_DATA_LABEL", "Live records")[:40]}
    return render(request, "behaviour/bi.html", {"boot": boot, "page": page})


@guarded
@require_GET
def data(request, scope):
    found, _snap, _obs = P.build(scope, request.GET)
    return as_json(found)


@guarded
@require_POST
def write(request, scope, what):
    d = body(request)
    token = token_of(d)
    ops = {
        "followup": lambda: F.save_first_reply(scope, int(d.get("post") or 0), d, token),
        "reply": lambda: F.reply_and_resolve(scope, int(d.get("post") or 0), d, token),
        "support-new": lambda: F.create_support(scope, d, token),
        "support": lambda: F.save_support(scope, int(d.get("id") or 0), d, token),
        "rota": lambda: rota(scope, d, token),
        "note-new": lambda: I.save_note(scope, d, token),
        "note": lambda: I.save_note(scope, d, token, pk=int(d.get("id") or 0)),
        "test-new": lambda: I.save_test(scope, d, token),
        "test": lambda: I.save_test(scope, d, token, pk=int(d.get("id") or 0)),
        "test-start": lambda: I.start_test(scope, int(d.get("id") or 0), token),
        "test-result": lambda: I.record_outcome(scope, int(d.get("id") or 0), d, token),
        "question": lambda: question(scope, d, token),
        "alerts": lambda: (P.mark_read(scope, list(d.get("keys") or [])), {"ok": True})[1],
        "preview": lambda: preview(request, d),
    }
    if what not in ops:
        raise Http404
    try:
        return as_json(ops[what]())
    except (TypeError, ValueError):
        raise Problem("Some of the details were not valid.")


def rota(scope, d, token):
    from datetime import date, timedelta
    from config.engage.models import Responder
    try:
        day = date.fromisoformat(str(d.get("day")))
    except ValueError:
        raise Problem("Choose a day.")
    today = timezone.localdate()
    if not today <= day < today + timedelta(days=F.DAYS):
        raise Problem("Choose one of the next 14 days.")
    kind = d.get("kind") if d.get("kind") in Responder.Kind.values else None
    if not kind:
        raise Problem("Choose primary or backup.")
    person = F.person_for(d.get("person"), F.allowed_people()) if d.get("person") else None
    status = d.get("status") if d.get("status") in (Responder.Status.PROPOSED, Responder.Status.CONFIRMED) else None
    if status and not person:
        current = F.shift(day, kind)
        person = current.person if current else None
        if not person:
            raise Problem("Choose who covers this shift first.")
    F.set_shift(scope.workspace, day, kind, person, status=status, token=token)
    return {"ok": True}


def question(scope, d, token):
    """Plan a starter question: text, owner and opening date, kept as a draft. Publishing is a separate step elsewhere."""
    from datetime import datetime, time
    from config.engage.models import Question
    from .period import WAT
    prompt = (d.get("title") or "").strip()[:200]
    if not prompt:
        raise Problem("Write the question.", field="title")
    owner = F.person_for(d.get("owner"), F.allowed_people())
    if not owner:
        raise Problem("Choose who owns the question.", field="owner")
    try:
        opens = datetime.combine(datetime.fromisoformat(str(d.get("date"))).date(), time(9, 0), tzinfo=WAT)
    except ValueError:
        raise Problem("Choose an opening date.", field="date")
    if opens.date() < timezone.localdate():
        raise Problem("Choose today or a later date.", field="date")
    if F.done(scope.workspace, token):
        return {"ok": True, "repeat": True}
    pk = d.get("id")
    row = Question.objects.filter(pk=int(pk), status=Question.Status.DRAFT).first() if pk and str(pk).isdigit() else None
    if row:
        before = {"owner": row.owner_id, "opens": row.opens.isoformat()}
        row.prompt, row.owner, row.opens = prompt, owner, opens
        row.save(update_fields=["prompt", "owner", "opens"])
    else:
        before = None
        row = Question.objects.create(prompt=prompt, owner=owner, opens=opens, status=Question.Status.DRAFT, created_by=scope.workspace)
    F.record(scope.workspace, "question_plan", row.pk, before, {"owner": owner.pk, "opens": opens.isoformat(), "status": "draft"}, token=token)
    return {"ok": True, "id": row.pk}


def preview(request, d):
    """The Week 1 member preview: kept in this manager's session only. It creates no post, draft, task or queue item."""
    who, why = (d.get("who") or "").strip()[:100], (d.get("why") or "").strip()[:300]
    if not who or not why:
        raise Problem("Fill in both lines.", field="who" if not who else "why")
    state = {"who": who, "why": why, "shared": bool(d.get("share")), "at": timezone.now().isoformat()}
    request.session["bi_preview"] = state
    return {"ok": True, "preview": state}


@guarded
@require_POST
def export(request, scope):
    d = body(request)
    found, _snap, _obs = P.build(scope, d.get("params") or {})
    F.record(scope.workspace, "export", scope.workspace.pk, None, {"window": found["period"]["label"], "rows": "overview"},
             token=token_of(d))
    stamp = f"{found['period']['from']}_to_{found['period']['to']}"
    response = HttpResponse(P.csv_report(found), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="DigiNorth_Behavioural_Overview_{stamp}.csv"'
    response["Cache-Control"] = "no-store"
    return response


@guarded
@require_GET
def preview_state(request, scope):
    return as_json({"preview": request.session.get("bi_preview")})


@guarded
@require_POST
def ask(request, scope):
    from . import assistant
    d = body(request)
    return as_json(assistant.turn(request, scope, d))


@guarded
@require_POST
def ask_reset(request, scope):
    from . import assistant
    assistant.reset(request, scope)
    return as_json({"ok": True})


@guarded
@require_GET
def selection(request, scope, key):
    from . import assistant
    return as_json(assistant.open_selection(request, scope, key))
