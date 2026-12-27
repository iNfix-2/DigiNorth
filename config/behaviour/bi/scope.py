"""Who may see Behavioural Intelligence, and which members they see. Checked on every request, never cached."""
import hashlib
from dataclasses import dataclass

from django.core.exceptions import PermissionDenied

from config.accounts.models import Role, RoleAssignment, Scope as Area
from config.dashboard.layout import workspace_context

from .. import populations as pop


@dataclass
class Scope:
    workspace: RoleAssignment
    context: dict
    member_ids: set
    session_tag: str

    @property
    def name(self):
        user = self.workspace.identity.user
        return user.get_full_name() or self.workspace.identity.email


def can_use(workspace):
    """Management for the whole ecosystem only: the same rule as Behaviour and the engagement pages. Ambassadors,
    coordinators, responders and members are refused, and so are practice (development-only) identities."""
    return bool(workspace and workspace.active and workspace.role == Role.MANAGEMENT and workspace.scope == Area.ECOSYSTEM
                and not workspace.identity.development_only and workspace.identity.user.is_active)


def session_tag(request):
    key = request.session.session_key or ""
    return hashlib.sha256(f"bi:{key}".encode()).hexdigest()[:16]


def from_request(request):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    if not can_use(workspace):
        raise PermissionDenied
    if not request.session.session_key:
        request.session.save()
    return Scope(workspace=workspace, context=context, member_ids=pop.member_ids(), session_tag=session_tag(request))
