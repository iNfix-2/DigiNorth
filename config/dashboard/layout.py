from config.accounts.access import WORKSPACE_SESSION_KEY, authorised_workspaces
from config.people.models import Profile
from config.operations.policies import visible_notices

from .demo import MEMBER_NAVIGATION, NAVIGATION


def workspace_context(request):
    from config.streaming.views import live_on  # here, not at the top: those views import this module
    workspaces = list(authorised_workspaces(request.user))
    if not workspaces:
        request.session.pop(WORKSPACE_SESSION_KEY, None)
        return None
    selected = request.session.get(WORKSPACE_SESSION_KEY)
    workspace = next((item for item in workspaces if item.pk == selected), workspaces[0])
    if selected != workspace.pk:
        request.session[WORKSPACE_SESSION_KEY] = workspace.pk
    user = request.user
    profile_name = user.get_full_name()
    name = profile_name or workspace.get_role_display()
    return {
        "studio_enabled": live_on() and workspace.role == "management" and not workspace.identity.development_only,
        "workspace": workspace, "workspaces": workspaces, "role_label": workspace.get_role_display(),
        "name": name, "initials": "".join(part[0].upper() for part in name.split()[:2]),
        "has_profile_name": bool(profile_name),
        "has_photo": Profile.objects.filter(identity=workspace.identity, photo__isnull=False).exists(),
        "navigation": list(MEMBER_NAVIGATION) if workspace.role == "member" else [item for item in NAVIGATION if item[0] not in ("Mail", "Learning") or (workspace.role == "management" and workspace.scope == "ecosystem" and not workspace.identity.development_only)], "notifications": visible_notices(workspace),
    }

