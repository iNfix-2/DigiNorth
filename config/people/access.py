from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef

from config.accounts.access import available_roles
from config.accounts.models import Role

from .models import Invitation, Membership, SupportAssignment


def memberships(workspace):
    records = Membership.objects.filter(scope=workspace.scope)
    if workspace.identity.development_only and workspace.role == Role.MANAGEMENT:
        invitations = Invitation.objects.filter(
            person_id=OuterRef("pk"), status=Invitation.Status.ACCEPTED,
            invited_by__identity__development_only=True,
        )
        records = records.filter(Exists(invitations), identity__development_only=False)
    else:
        records = records.filter(identity__development_only=workspace.identity.development_only)
    return records.select_related("identity__user", "program")


def assignments(workspace):
    return SupportAssignment.objects.filter(
        ambassador=workspace, active=True, member__in=memberships(workspace),
        ambassador__in=available_roles(),
    ).select_related("member__identity__user", "member__program", "ambassador__identity__user")


def eligible_ambassadors(workspace):
    return available_roles().filter(
        scope=workspace.scope, role=Role.AMBASSADOR, identity__development_only=False,
    ).select_related("identity__user").order_by("identity__user__last_name", "pk")


def active_support():
    return SupportAssignment.objects.filter(active=True, ambassador__in=available_roles()).select_related(
        "ambassador__identity__user",
    )


def require(workspace, role, capability=None):
    if workspace.role != role or (capability and not workspace.people_grants.filter(capability=capability).exists()):
        raise PermissionDenied


def visible_members(workspace):
    records = memberships(workspace)
    if workspace.role == Role.MEMBER:
        return records.filter(identity=workspace.identity)
    if workspace.role == Role.AMBASSADOR:
        return records.filter(pk__in=assignments(workspace).values("member_id"))
    return records

