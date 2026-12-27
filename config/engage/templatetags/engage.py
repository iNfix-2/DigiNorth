from django import template

register = template.Library()


@register.simple_tag
def projects_to_join(workspace, limit=3):
    """Open projects this person is not on and has not asked to join, newest first."""
    if not workspace:
        return []
    from config.engage.models import Opening
    from config.operations.models import ProjectMember
    mine = set(ProjectMember.objects.filter(participant=workspace, ended=None).values_list("project_id", flat=True))
    asked = set(workspace.join_requests.values_list("project_id", flat=True))
    rows = (Opening.objects.filter(closed=None, project__scope=workspace.scope, project__demo=workspace.identity.development_only)
            .exclude(project__lead=workspace).select_related("project__stage").order_by("-opened"))
    return [row for row in rows if row.project_id not in mine and row.project_id not in asked][:limit]


@register.filter
def initials(name):
    """Two letters for a face with no photo: Ada Bello → AB."""
    words = [word for word in str(name or "").replace("@", " ").replace(".", " ").split() if word[:1].isalpha()]
    return ("".join(word[0] for word in words[:2]) or "?").upper()


@register.filter
def closes(challenge):
    """The last day a challenge takes entries, in words: Sunday 27 December."""
    from config.engage.community import last_day
    return last_day(challenge) if challenge else ""


@register.simple_tag
def community_week(workspace, limit=6):
    """What happened in the community in the last seven days, for the home page."""
    if not workspace:
        return {"events": [], "active": 0}
    from config.engage import points
    return points.this_week(workspace, limit=limit)


@register.simple_tag
def challenge_now(workspace):
    """This week's challenge, whether this person took part, how many did, and their own standing."""
    if not workspace:
        return None
    from config.engage import points
    from config.engage.models import Post
    item = points.current_challenge(workspace)
    if item is None:
        return None
    entries = Post.objects.filter(challenge=item, hidden=None, author__scope=workspace.scope,
                                  author__identity__development_only=workspace.identity.development_only)
    return {"item": item, "entered": entries.filter(author=workspace).exists(), "count": entries.count(),
            "streak": points.streak(workspace.pk)}
