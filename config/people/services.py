from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.urls import reverse

from config.accounts.models import Role, RoleAssignment
from config.accounts.access import available_roles

from . import models as m
from .access import eligible_ambassadors, memberships
from .onboarding import onboarding


APPLICATION_TRANSITIONS = {
    m.ApplicationStatus.SUBMITTED: (m.ApplicationStatus.REVIEW,),
    m.ApplicationStatus.REVIEW: (m.ApplicationStatus.CLARIFY, m.ApplicationStatus.ACCEPTED,
                                 m.ApplicationStatus.WAITLISTED, m.ApplicationStatus.REJECTED),
    m.ApplicationStatus.CLARIFY: (m.ApplicationStatus.REVIEW,),
    m.ApplicationStatus.WAITLISTED: (m.ApplicationStatus.REVIEW, m.ApplicationStatus.ACCEPTED,
                                     m.ApplicationStatus.REJECTED),
}
APPOINTMENT_TRANSITIONS = {
    m.AppointmentStatus.PENDING: (m.AppointmentStatus.REVOKED,),
    m.AppointmentStatus.AWAITING_ACTIVATION: (m.AppointmentStatus.REVOKED,),
    m.AppointmentStatus.ACTIVE: (m.AppointmentStatus.SUSPENDED, m.AppointmentStatus.ENDED, m.AppointmentStatus.REVOKED),
    m.AppointmentStatus.SUSPENDED: (m.AppointmentStatus.ACTIVE, m.AppointmentStatus.ENDED, m.AppointmentStatus.REVOKED),
}
CASE_TRANSITIONS = {
    m.CaseStatus.OPEN: (m.CaseStatus.PROGRESS, m.CaseStatus.WAITING, m.CaseStatus.ESCALATED, m.CaseStatus.RESOLVED),
    m.CaseStatus.PROGRESS: (m.CaseStatus.WAITING, m.CaseStatus.ESCALATED, m.CaseStatus.RESOLVED),
    m.CaseStatus.WAITING: (m.CaseStatus.PROGRESS, m.CaseStatus.ESCALATED, m.CaseStatus.RESOLVED),
    m.CaseStatus.RESOLVED: (m.CaseStatus.CLOSED,),
}


def record(workspace, action, target, *, previous=None, current=None, reason="", token=None):
    m.AuditEvent.objects.create(actor=workspace, action=action, target=target, previous=previous or {},
                                current=current or {}, reason=reason, token=token)


def run_action(workspace, action, token, callback):
    with transaction.atomic():
        # The workspace row serialises replays and coordinates with role revocation.
        locked = RoleAssignment.objects.select_for_update().get(pk=workspace.pk)
        if not available_roles().filter(pk=locked.pk).exists():
            raise PermissionDenied
        if token and m.AuditEvent.objects.filter(actor=locked, token=token).exists():
            return
        return callback(locked, token)


def appointment_roles(workspace):
    grants = set(workspace.people_grants.values_list("capability", flat=True))
    return [role for role, grant in ((Role.AMBASSADOR, m.Capability.APPOINT),
                                     (Role.MANAGEMENT, m.Capability.APPOINT_MANAGEMENT)) if grant in grants]


def assign_ambassador(workspace, member, data, token):
    ambassador_id = data["ambassador"].pk
    RoleAssignment.objects.select_for_update().get(pk=ambassador_id)
    if not eligible_ambassadors(workspace).filter(pk=ambassador_id).exclude(identity=member.identity).exists():
        raise ValidationError("Choose an eligible ambassador other than this member.")
    member = m.Membership.objects.select_for_update().get(pk=member.pk)
    assignments = m.SupportAssignment.objects.filter(
        member=member, ambassador__scope=workspace.scope, ambassador__role=Role.AMBASSADOR,
    )
    selected = assignments.filter(ambassador_id=ambassador_id).first()
    if not data["active"]:
        if not selected or not selected.active:
            raise ValidationError("This assignment is already inactive.")
        end_support(workspace, selected, data["reason"], token)
        return
    if member.status != m.MembershipStatus.ACTIVE:
        raise ValidationError("An active membership is required for a new assignment.")
    others = assignments.filter(active=True).exclude(ambassador_id=ambassador_id)
    if others.exists() and not data["reason"]:
        raise ValidationError("Enter a reason to reassign this member.")
    reassigned = others.exists()
    for other in others.select_for_update():
        end_support(workspace, other, data["reason"])
    previous = {"active": selected.active, "status": selected.status} if selected else {}
    created = selected is None
    if created:
        selected = m.SupportAssignment(member=member, ambassador_id=ambassador_id)
    elif not selected.active:
        selected.started_at = timezone.now()
    status_changed = not created and selected.active and selected.status != data["status"]
    selected.active, selected.ended_at, selected.status = True, None, data["status"]
    selected.save()
    record(workspace, "assign", member.pk, previous=previous,
           current={"active": True, "ambassador": ambassador_id, "status": selected.status,
                    "started_at": str(selected.started_at or "")}, reason=data["reason"], token=token)
    _support_notifications(selected, "reassigned" if reassigned else "updated" if status_changed else "assigned")


def end_support(workspace, assignment, reason, token=None):
    if not reason:
        raise ValidationError("Enter a reason to end this assignment.")
    assignment.active, assignment.ended_at = False, timezone.now()
    assignment.save(update_fields=["active", "ended_at"])
    record(workspace, "assign", assignment.member_id,
           previous={"active": True, "ambassador": assignment.ambassador_id,
                     "started_at": str(assignment.started_at or "")},
           current={"active": False, "ambassador": assignment.ambassador_id,
                    "ended_at": str(assignment.ended_at)}, reason=reason, token=token)
    _support_notifications(assignment, "ended")


def _support_notifications(assignment, event):
    """Notify only the two participants of an authorised support relationship."""
    from config.operations.services import inform

    assignment = m.SupportAssignment.objects.select_related(
        "member__identity__user", "ambassador__identity__user",
    ).get(pk=assignment.pk)
    appointment = m.Appointment.objects.filter(assignment=assignment.ambassador).only("responsibility").first()
    responsibilities = appointment.responsibility if appointment and appointment.responsibility else "Member support and guidance"
    member_name = assignment.member.name
    scope = assignment.member.get_scope_display()
    status = assignment.get_status_display()
    when = timezone.localtime(assignment.ended_at or assignment.started_at or timezone.now()).strftime("%d %b %Y")
    link = reverse("people:member", args=[assignment.member_id])
    stamp = (assignment.ended_at or assignment.started_at or timezone.now()).isoformat()
    event_key = f"support:{assignment.pk}:{event}:{stamp}"
    if event == "assigned":
        ambassador_title, member_title = "New Member Assignment", "Ambassador support assigned"
    elif event == "reassigned":
        ambassador_title, member_title = "Member reassigned to you", "Your ambassador support has changed"
    elif event == "ended":
        ambassador_title = member_title = "Ambassador assignment ended"
    else:
        ambassador_title = member_title = "Member assignment updated"
    details = (f"Member: {member_name}\nAssignment date: {when}\nResponsibilities: {responsibilities}\n"
               f"Support status: {status}\nOperational scope: {scope}")
    ended = event == "ended"
    inform(assignment.ambassador, "member", assignment.member_id, event_key, ambassador_title,
           body=details, link=link, allow_historical_member=ended)
    member_workspace = RoleAssignment.objects.filter(
        identity=assignment.member.identity, scope=assignment.ambassador.scope,
        role=Role.MEMBER, active=True,
    ).first()
    if member_workspace:
        inform(member_workspace, "member", assignment.member_id, event_key, member_title,
               body=details, link=link, allow_historical_member=ended)


def appoint(workspace, member, data, token):
    role = data["role"]
    if (role not in appointment_roles(workspace) or member.identity_id == workspace.identity_id
            or member.identity.user.is_superuser or member.identity.user.is_staff):
        raise PermissionDenied
    if not memberships(workspace).filter(pk=member.pk).exists():
        raise PermissionDenied
    m.Membership.objects.select_for_update().get(pk=member.pk)
    assignment, created = RoleAssignment.objects.select_for_update().get_or_create(
        identity=member.identity, scope=workspace.scope, role=role, defaults={"active": False},
    )
    appointment = m.Appointment.objects.select_for_update().filter(assignment=assignment).first()
    if not created and not appointment:
        raise ValidationError("This role is managed through account provisioning.")
    if assignment.people_grants.exists():
        raise ValidationError("This assignment already holds capabilities and cannot be reappointed here.")
    if assignment.active or (appointment and appointment.status not in (m.AppointmentStatus.ENDED, m.AppointmentStatus.REVOKED)):
        raise ValidationError("This person already has an assignment or open appointment for that role.")
    previous = {}
    if appointment:
        previous = {"status": appointment.status, "responsibility": appointment.responsibility,
                    "effective": appointment.effective.isoformat(), "appointed": appointment.appointed.isoformat(),
                    "appointed_by": appointment.appointed_by_id, "reason": appointment.reason,
                    "expires_on": str(appointment.expires_on or "")}
    else:
        appointment = m.Appointment(assignment=assignment)
    # Appointment creation is deliberately non-privileged. The recipient must
    # accept and complete password-confirmed activation before this workspace
    # becomes available.
    assignment.active = False
    assignment.save(update_fields=["active"])
    appointment.appointed_by = workspace
    appointment.responsibility, appointment.reason = data["responsibility"], data["reason"]
    appointment.status = m.AppointmentStatus.PENDING
    appointment.effective, appointment.appointed = data["effective"], timezone.now()
    appointment.expires_on = data["expires_on"]
    appointment.token_hash = ""
    appointment.expires_at = None
    appointment.accepted_at = None
    appointment.activated_at = None
    appointment.declined_at = None
    appointment.revoked_at = None
    appointment.email_status = m.Invitation.EmailStatus.NOT_SENT
    appointment.sent_at = None
    appointment.provider_email_id = ""
    appointment.delivery_error = ""
    appointment.delivery_attempts = 0
    appointment.save()
    record(workspace, "appointment", appointment.pk, previous=previous,
           current={"status": appointment.status, "role": role, "effective": str(appointment.effective),
                    "expires_on": str(appointment.expires_on or "")},
           reason=data["reason"], token=token)
    return appointment


def update_appointment(workspace, pk, data, token):
    item = m.Appointment.objects.select_for_update().get(pk=pk, assignment__scope=workspace.scope)
    assignment = RoleAssignment.objects.select_for_update().get(pk=item.assignment_id)
    if (assignment.role not in appointment_roles(workspace) or assignment.identity_id == workspace.identity_id
            or assignment.identity.user.is_superuser or assignment.identity.user.is_staff):
        raise PermissionDenied
    old, status = item.status, data["status"]
    if status not in APPOINTMENT_TRANSITIONS.get(old, ()):
        raise ValidationError("That appointment transition is unavailable.")
    if status == m.AppointmentStatus.ACTIVE and item.effective > timezone.localdate():
        raise ValidationError("The effective date has not arrived.")
    if status == m.AppointmentStatus.ACTIVE and item.expires_on and item.expires_on < timezone.localdate():
        raise ValidationError("This appointment has expired.")
    assignment.active = status == m.AppointmentStatus.ACTIVE
    assignment.save(update_fields=["active"])
    if status in (m.AppointmentStatus.REVOKED, m.AppointmentStatus.ENDED):
        assignment.people_grants.all().delete()
        for support in assignment.people_support.filter(active=True).select_for_update():
            end_support(workspace, support, data["reason"])
    item.status = status
    item.save(update_fields=["status"])
    record(workspace, "appointment", pk, previous={"status": old}, current={"status": status},
           reason=data["reason"], token=token)

