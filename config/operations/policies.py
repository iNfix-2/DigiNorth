from django.core.exceptions import PermissionDenied
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from config.accounts.access import available_roles
from config.accounts.models import Role, RoleAssignment
from config.people.access import memberships, visible_members
from config.people.models import Application, ApplicationStatus, Capability, Invitation, ProgramReference

from . import models as m


MODULES = {
    "work": "Work", "meetings": "Meetings", "programs": "Programs",
    "innovation": "Innovation", "community": "Community", "insights": "Insights",
}
KINDS = {
    "task": "work", "meeting": "meetings", "cohort": "programs", "enrollment": "programs",
    "version": "programs", "catalog": "programs", "program": "programs", "stage": "innovation", "idea": "innovation", "project": "innovation",
    "campaign": "community", "partnership": "community", "publication": "community",
    "invitation": "people",
    "member": "people",
    "resource": "programs",
}
GRANTS = {
    "work": Capability.WORK, "meetings": Capability.MEETINGS, "programs": Capability.PROGRAMS,
    "innovation": Capability.INNOVATION, "community": Capability.COMMUNITY,
    "review": Capability.WORK_REVIEW, "reports": Capability.REPORTS,
}


def can_manage(workspace, module):
    roles = (Role.MANAGEMENT, Role.AMBASSADOR) if module == "work" else (Role.MANAGEMENT,)
    return workspace.active and workspace.role in roles and workspace.people_grants.filter(
        capability=GRANTS[module],
    ).exists()


def require_manager(workspace, module):
    if not can_manage(workspace, module):
        raise PermissionDenied


def scoped(model, workspace):
    return model.objects.filter(scope=workspace.scope, demo=workspace.identity.development_only)


def actors(workspace):
    return RoleAssignment.objects.filter(
        active=True, identity__user__is_active=True, scope=workspace.scope,
        identity__development_only=workspace.identity.development_only,
    ).select_related("identity__user")


def work_actors(workspace):
    return actors(workspace).filter(pk__in=available_roles().values("pk"))


def assignees(workspace):
    # Management may assign genuine registered people in its operational scope
    # even when the Management account is a development identity.  This is
    # deliberately narrower than actors()/scoped(): it neither mixes general
    # operational records nor changes recipients in unrelated workflows.
    population = (
        RoleAssignment.objects.filter(
            active=True, identity__user__is_active=True, scope=workspace.scope,
            identity__development_only=False,
        )
        if workspace.role == Role.MANAGEMENT
        else work_actors(workspace)
    )
    candidates = population.filter(pk__in=available_roles().values("pk"), role__in=(Role.MEMBER, Role.AMBASSADOR))
    # One person can hold both work roles. Prefer their active ambassador
    # assignment so a person is never offered twice for the same scope.
    active_ambassador = population.filter(
        pk__in=available_roles().values("pk"),
        identity_id=OuterRef("identity_id"), role=Role.AMBASSADOR,
    )
    return candidates.annotate(has_ambassador_role=Exists(active_ambassador)).filter(
        Q(role=Role.AMBASSADOR) | Q(role=Role.MEMBER, has_ambassador_role=False),
    ).order_by("identity__user__first_name", "identity__user__last_name", "identity__email", "pk")


def reviewers(workspace):
    return work_actors(workspace).filter(
        role__in=(Role.MANAGEMENT, Role.AMBASSADOR), people_grants__capability=GRANTS["review"],
    )


def actor_name(actor):
    return actor.identity.user.get_full_name() or actor.identity.email


def assignee_name(actor):
    return f"{actor_name(actor)} ({actor.get_role_display()})"


def available_applications(workspace):
    return Application.objects.filter(
        program__scope=workspace.scope, status=ApplicationStatus.ACCEPTED,
        applicant__development_only=workspace.identity.development_only,
    ).select_related("applicant__user", "program")


def records(workspace, kind):
    management = workspace.role == Role.MANAGEMENT
    if kind == "invitation":
        if not management or not workspace.people_grants.filter(capability=Capability.INVITE).exists():
            return Invitation.objects.none()
        return Invitation.objects.filter(scope=workspace.scope,
            invited_by__identity__development_only=workspace.identity.development_only,
            invited_by__people_grants__capability=Capability.INVITE).distinct()
    if kind == "member":
        return visible_members(workspace)
    if kind == "task":
        # An assignment, review assignment, or task created by this workspace
        # is an explicit grant of access across the development/genuine
        # identity boundary.  Everything else remains population-partitioned.
        query = m.Task.objects.filter(scope=workspace.scope).filter(
            Q(demo=workspace.identity.development_only) | Q(assignee=workspace)
            | Q(reviewer=workspace) | Q(created_by=workspace)
        )
        if management and can_manage(workspace, "work"):
            return query.select_related("assignee__identity__user", "reviewer__identity__user")
        visible = Q(assignee=workspace)
        if not management:
            visible |= Q(team_visible=True, project__in=records(workspace, "project"))
        if workspace.role in (Role.MANAGEMENT, Role.AMBASSADOR) and workspace.people_grants.filter(capability=GRANTS["review"]).exists():
            visible |= Q(reviewer=workspace)
        visible &= ~Q(status=m.Task.Status.DRAFT)
        if can_manage(workspace, "work"):
            visible |= Q(created_by=workspace)
        query = query.filter(visible)
        return query.select_related("assignee__identity__user", "reviewer__identity__user")
    if kind == "meeting":
        query = scoped(m.Meeting, workspace)
        if not management:
            query = query.filter(Q(audience=m.Meeting.Audience.SCOPE) | Q(registrations__participant=workspace)
                                 | Q(coordinators=workspace)).distinct()
        return query.select_related("created_by__identity__user")
    if kind == "cohort":
        query = scoped(m.Cohort, workspace)
        if workspace.role == Role.AMBASSADOR:
            query = query.filter(coordinators=workspace)
        elif workspace.role == Role.MEMBER:
            query = query.filter(enrollments__member__identity=workspace.identity)
        return query.select_related("version__program").distinct()
    if kind == "enrollment":
        query = m.Enrollment.objects.filter(cohort__in=records(workspace, "cohort"), member__in=memberships(workspace))
        if workspace.role == Role.MEMBER:
            query = query.filter(member__identity=workspace.identity)
        return query.select_related("cohort__version__program", "member__identity__user", "track")
    if kind == "program":
        query = ProgramReference.objects.filter(scope=workspace.scope)
        return query if management else query.filter(versions__in=records(workspace, "version")).distinct()
    if kind == "stage":
        query = scoped(m.ProjectStage, workspace)
        return query if management else query.none()
    if kind == "catalog":
        query = m.ProgramVersion.objects.filter(
            program__scope=workspace.scope, demo=workspace.identity.development_only, active=True,
        )
        return query.select_related("program") if workspace.role == Role.MEMBER else query.none()
    if kind == "version":
        query = m.ProgramVersion.objects.filter(program__scope=workspace.scope, demo=workspace.identity.development_only)
        if not management:
            query = query.filter(cohorts__in=records(workspace, "cohort")).distinct()
        return query.select_related("program")
    if kind == "resource":
        query = m.ProgramResource.objects.filter(version__program__scope=workspace.scope,
            version__demo=workspace.identity.development_only)
        if management:
            return query
        if workspace.role == Role.MEMBER:
            return query.filter(published=True, archived=False, version__active=True,
                                version__cohorts__enrollments__member__identity=workspace.identity).distinct()
        return query.filter(published=True, archived=False, version__active=True,
                            version__cohorts__coordinators=workspace).distinct()
    if kind == "idea":
        query = scoped(m.Idea, workspace)
        if management:
            query = query.exclude(status=m.Idea.Status.DRAFT)
        else:
            query = query.filter(created_by=workspace)
        return query.select_related("created_by__identity__user")
    if kind == "project":
        query = scoped(m.Project, workspace)
        if not management:
            query = query.filter(Q(lead=workspace) | Q(mentor=workspace) |
                                 Q(roster__participant=workspace, roster__ended__isnull=True)).distinct()
        return query.select_related("stage", "lead__identity__user", "mentor__identity__user", "idea")
    if kind == "campaign":
        query = scoped(m.Campaign, workspace)
        if not management:
            query = query.filter(ambassadors=workspace) if workspace.role == Role.AMBASSADOR else query.none()
        return query
    if kind == "partnership":
        query = scoped(m.Partnership, workspace)
        return query if management else query.none()
    if kind == "publication":
        query = scoped(m.Publication, workspace)
        if not management:
            query = query.filter(audience__in=["all", workspace.role], published__lte=timezone.now(), archived=False)
            query = query.exclude(kind=m.Publication.Kind.OPPORTUNITY, deadline__lt=timezone.now())
        return query
    raise KeyError(kind)



def locked_records(workspace, kind):
    authorised = records(workspace, kind)
    # Keep deduplication and permission joins in the subquery. PostgreSQL only
    # locks the concrete rows selected by the outer query.
    return authorised.model._default_manager.filter(
        pk__in=authorised.order_by().values("pk"),
    ).select_for_update()

def can_coordinate(workspace, meeting):
    return can_manage(workspace, "meetings") or (
        workspace.role == Role.AMBASSADOR and meeting.coordinators.filter(pk=workspace.pk).exists()
    )


def can_review(workspace, task):
    return (workspace.pk == task.reviewer_id and workspace.scope == task.scope
            and workspace.identity_id != task.assignee.identity_id
            and reviewers(workspace).filter(pk=workspace.pk).exists())


def can_manage_task(workspace, task):
    return can_manage(workspace, "work") and (workspace.role == Role.MANAGEMENT or task.created_by_id == workspace.pk)


def can_view_work(workspace, task):
    return (task.assignee_id == workspace.pk or can_manage_task(workspace, task)
            or can_review(workspace, task))



def reviews_applications(workspace):
    return (workspace.role == Role.MANAGEMENT and workspace.scope == "ecosystem" and not workspace.identity.development_only
            and workspace.people_grants.filter(capability=Capability.REVIEW).exists())


def visible_notices(workspace):
    candidates = list(workspace.operations_notices.filter(read__isnull=True).order_by("-created")[:40])
    allowed = {}
    for kind in {item.kind for item in candidates}:
        if kind == "application" and reviews_applications(workspace):
            allowed[kind] = {item.target for item in candidates if item.kind == kind}
        if kind in KINDS:
            ids = [item.target for item in candidates if item.kind == kind]
            allowed[kind] = set(records(workspace, kind).filter(pk__in=ids).values_list("pk", flat=True))
    return [item for item in candidates if (
        item.target in allowed.get(item.kind, ())
        or (item.kind == "member" and item.event_key.startswith("support:") and ":ended:" in item.event_key)
        or item.kind == "community"
    )][:8]

