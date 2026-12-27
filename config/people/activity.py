from collections import defaultdict
from datetime import datetime, timedelta, timezone as utc

from django.contrib.sessions.models import Session
from django.utils import timezone

from .approvals import LABELS
from django.utils.crypto import salted_hmac
from django.db import transaction
from .models import ApplicantIntake, RegistrationActivity, MemberActivityEvent


def session_tag(key):
    return salted_hmac("registration-activity", key, algorithm="sha256").hexdigest()


def record_event(request, user, action):
    if not user or not request.session.session_key:
        return
    intake = ApplicantIntake.objects.filter(identity__user=user).values_list("pk", flat=True).first()
    if intake:
        stamp = request.session.get("signed_in_at")
        now = timezone.now()
        with transaction.atomic():
            MemberActivityEvent.objects.create(intake_id=intake, at=now, action=action,
                started=datetime.fromtimestamp(stamp, utc.utc) if stamp else None,
                session_tag=session_tag(request.session.session_key))
            RegistrationActivity.objects.update_or_create(intake_id=intake, defaults={"last_seen": now, "action": action})



class MemberActivityMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        match = request.resolver_match
        if not match or response.status_code >= 400 or not request.user.is_authenticated:
            return response
        action = {
            "dashboard": "Opened workspace", "hub:home": "Opened Member Hub",
            "intake-checklist": "Viewed onboarding checklist", "portal-received": "Viewed submission receipt",
            "hub:digimail-settings": "Viewed DigiMail connection settings", "workspace-mail": "Used mail workspace",
            "approval-resume": "Continued from approval link", "intake-activate": "Activated account",
        }.get(match.view_name)
        if match.view_name == "portal-step":
            section = LABELS.get(match.kwargs.get("step"))
            saved = getattr(request, "saved_checklist_step", None)
            if section and (response.status_code == 200 or saved):
                verb = "Saved" if saved else "Viewed"
                action = f"{verb} checklist section · {section}"
        if action and (match.view_name != "intake-activate" or request.method == "POST"):
            record_event(request, request.user, action)
        return response


def attach_activity(rows):
    now = timezone.now()
    sessions = defaultdict(list)
    for session in Session.objects.filter(expire_date__gt=now).iterator():
        data = session.get_decoded()
        user = data.get("_auth_user_id")
        if user:
            sessions[user].append((data.get("_auth_user_hash"), data.get("signed_in_at")))
    for row in rows:
        intake = row.get("intake") or getattr(row.get("app"), "applicantintake", None)
        identity = getattr(intake, "identity", None)
        user = identity.user if identity else None
        login = user.last_login if user else None
        approval = getattr(intake, "approval", None)
        activity = getattr(intake, "activity", None)
        seen = activity.last_seen if activity else None
        responded = bool(approval and any(t and t >= approval.approved_at for t in (seen, login)))
        live = []
        if user and user.is_active and str(user.pk) in sessions:
            valid_hashes = {user.get_session_auth_hash(), *user.get_session_auth_fallback_hash()}
            live = [start for auth_hash, start in sessions[str(user.pk)] if auth_hash in valid_hashes]
        starts = [t for t in live if isinstance(t, (int, float))]
        minutes = int((now - datetime.fromtimestamp(min(starts),utc.utc)).total_seconds() // 60) if starts else None
        recent = bool(live and seen and now - seen <= timedelta(minutes=5))
        row.update(responded=responded, signed_in=bool(live), recent=recent,
                   response_label="Activity after approval" if responded else "No recorded response",
                   last_login=login, last_seen=seen, last_action=activity.action if activity else "",
                   sessions=len(live), duration=minutes)
