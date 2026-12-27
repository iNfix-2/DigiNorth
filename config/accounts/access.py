from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Case, Exists, IntegerField, OuterRef, Q, Value, When
from django.utils import timezone

from .models import Role, RoleAssignment

WORKSPACE_SESSION_KEY = "diginorth_workspace"
WORKSPACE_TIME_ZONE = ZoneInfo("Africa/Lagos")


def development_accounts_enabled():
    return settings.DEBUG and settings.DIGINORTH_DEV_ACCOUNTS


def available_roles():
    from config.people.models import AppointmentStatus, Membership, MembershipStatus

    membership = Membership.objects.filter(
        identity_id=OuterRef("identity_id"), scope=OuterRef("scope"), status=MembershipStatus.ACTIVE,
    )
    today = timezone.localdate(timezone=WORKSPACE_TIME_ZONE)
    return RoleAssignment.objects.filter(active=True, identity__user__is_active=True).filter(
        ~Q(role=Role.MEMBER) | Exists(membership),
    ).filter(
        Q(appointment__isnull=True) | (
            Q(appointment__status=AppointmentStatus.ACTIVE, appointment__effective__lte=today)
            & (Q(appointment__expires_on__isnull=True) | Q(appointment__expires_on__gte=today))
        ),
    )


def authorised_workspaces(user):
    assignments = available_roles().filter(identity__user=user)
    if not development_accounts_enabled():
        assignments = assignments.filter(identity__development_only=False)
    role_order = Case(
        *(When(role=role, then=Value(index)) for index, role in enumerate(Role.values)),
        output_field=IntegerField(),
    )
    return assignments.order_by("-is_default", role_order, "pk")
