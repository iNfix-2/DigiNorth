import hashlib

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods

from config.accounts.access import WORKSPACE_SESSION_KEY
from config.accounts.models import RoleAssignment

from . import models as m
from .forms import ActivationForm
from .invitations import token_matches
from .services import record


def _appointment(token):
    if not token or len(token) > 100:
        return None
    return m.Appointment.objects.select_related("assignment__identity__user", "appointed_by").filter(
        token_hash=hashlib.sha256(token.encode()).hexdigest()).first()


def _valid(item, token):
    return bool(item and item.expires_at and item.expires_at > timezone.now() and token_matches(item, token))


def _available_for_activation(item):
    today = timezone.localdate()
    return item.effective <= today and not (item.expires_on and item.expires_on < today)


def _manager_notice(item, event, title):
    from config.operations.models import Notice
    for workspace in RoleAssignment.objects.filter(role="management", scope=item.assignment.scope, active=True).distinct():
        Notice.objects.get_or_create(workspace=workspace, event_key=f"appointment:{item.pk}:{event}", defaults={
            "module": "people", "kind": "appointment", "target": item.pk, "title": title,
        })


@never_cache
@login_required
@csrf_protect
@require_http_methods(["GET", "POST"])
def review(request, token):
    item = _appointment(token)
    if not _valid(item, token) or item.status != m.AppointmentStatus.PENDING:
        return render(request, "accounts/invitation_state.html", {"state": "Appointment unavailable", "message": "This appointment link is invalid, expired, or has already been used."}, status=400)
    if item.assignment.identity.user_id != request.user.pk:
        raise PermissionDenied
    if request.method == "POST":
        choice = request.POST.get("decision")
        if choice not in ("accept", "decline"):
            return render(request, "people/appointment_review.html", {"appointment": item, "error": "Choose whether to accept or decline."}, status=400)
        with transaction.atomic():
            item = m.Appointment.objects.select_for_update().get(pk=item.pk)
            if not _valid(item, token) or item.status != m.AppointmentStatus.PENDING:
                raise ValidationError("This appointment is no longer available.")
            if choice == "decline":
                item.status, item.declined_at, item.token_hash = m.AppointmentStatus.DECLINED, timezone.now(), ""
                item.save(update_fields=["status", "declined_at", "token_hash"])
                record(item.assignment, "appointment_declined", item.pk, current={"status": item.status})
                _manager_notice(item, "declined", "An appointment was declined")
                messages.info(request, "You declined the DigiNorth appointment.")
                return redirect("dashboard")
            item.status, item.accepted_at = m.AppointmentStatus.AWAITING_ACTIVATION, timezone.now()
            item.save(update_fields=["status", "accepted_at"])
            record(item.assignment, "appointment_accepted", item.pk, current={"status": item.status})
            _manager_notice(item, "accepted", "An appointment was accepted and awaits activation")
        return redirect("invitations:appointment_activate", token=token)
    return render(request, "people/appointment_review.html", {"appointment": item})


@never_cache
@login_required
@csrf_protect
@require_http_methods(["GET", "POST"])
def activate(request, token):
    item = _appointment(token)
    if not _valid(item, token) or item.status != m.AppointmentStatus.AWAITING_ACTIVATION:
        return render(request, "accounts/invitation_state.html", {"state": "Appointment unavailable", "message": "This appointment cannot be activated."}, status=400)
    if item.assignment.identity.user_id != request.user.pk:
        raise PermissionDenied
    if not _available_for_activation(item):
        return render(request, "accounts/invitation_state.html", {
            "state": "Appointment not yet active",
            "message": "This appointment cannot be activated before its effective date or after it has expired.",
        }, status=400)
    form = ActivationForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            item = m.Appointment.objects.select_for_update().select_related("assignment").get(pk=item.pk)
            if not _valid(item, token) or item.status != m.AppointmentStatus.AWAITING_ACTIVATION:
                raise ValidationError("This appointment is no longer available.")
            user = item.assignment.identity.user
            user.set_password(form.cleaned_data["password1"])
            user.save(update_fields=["password"])
            RoleAssignment.objects.filter(identity=item.assignment.identity, active=True, is_default=True).update(is_default=False)
            assignment = item.assignment
            assignment.active, assignment.is_default = True, True
            assignment.save(update_fields=["active", "is_default"])
            item.status, item.activated_at, item.token_hash = m.AppointmentStatus.ACTIVE, timezone.now(), ""
            item.save(update_fields=["status", "activated_at", "token_hash"])
            record(assignment, "appointment_activated", item.pk, current={"status": item.status})
            _manager_notice(item, "activated", "An appointment was activated")
        update_session_auth_hash(request, request.user)
        request.session[WORKSPACE_SESSION_KEY] = assignment.pk
        messages.success(request, "Your new DigiNorth workspace is active.")
        return redirect("dashboard")
    return render(request, "accounts/appointment_activate.html", {"appointment": item, "form": form})
