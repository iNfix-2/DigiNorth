"""The member workspace's navigation: one list for the sidebar, the bottom bar and the More sheet."""
from django import template
from django.urls import reverse

register = template.Library()

PEOPLE_PAGES = {"members", "member-card"}


@register.simple_tag(takes_context=True)
def member_menu(context):
    """Sidebar groups for a member, with the active row and a count only where it means something (work to do)."""
    workspace = context.get("workspace")
    request = context.get("request")
    if not workspace:
        return {}
    page = getattr(getattr(request, "resolver_match", None), "url_name", "") or ""
    current = context.get("active_nav") or ""
    tab = request.GET.get("tab", "") if request else ""
    if page in PEOPLE_PAGES:
        current = "People"
    elif page == "open-projects" and tab == "saved":
        current = "Saved"
    elif page == "dashboard":
        current = "Home"
    elif current == "Account":
        current = "Settings"
    elif current == "People":
        current = ""          # the member's own profile lives in the account menu
    from config.engage.drafts import WRITABLE
    from config.operations.models import Task
    todo = Task.objects.filter(assignee=workspace, demo=workspace.identity.development_only, status__in=WRITABLE).count()

    def item(label, icon, url, key=None, count=0, note=""):
        return {"label": label, "icon": icon, "url": url, "active": current == (key or label), "count": count, "note": note,
                "tour": (key or label).lower()}

    main = [
        item("Home", "house", reverse("dashboard")),
        item("My work", "clipboard-list", reverse("operations:index", args=["work"]), "Work", todo),
        item("Community", "messages-square", reverse("community-feed")),
        item("Projects", "folder-kanban", reverse("open-projects")),
        item("Meetings", "calendar-days", reverse("operations:index", args=["meetings"])),
        item("Programs", "graduation-cap", reverse("operations:index", args=["programs"])),
        item("People", "users-round", reverse("members")),
    ]
    personal = [
        item("My portfolio", "briefcase-business", reverse("portfolio"), "Portfolio"),
        item("Saved", "bookmark", reverse("open-projects") + "?tab=saved", "Saved"),
        item("Settings", "settings", reverse("operations:account")),
    ]
    from config.behaviour.features import feature
    learning = feature("learning")
    if learning:
        main.insert(2, item("Learn", "book-open", reverse("learn")))
    if feature("menu_lite"):
        # Release 1: six places in the main menu. The program moves to Personal as "My program"; Opportunities is
        # the "For you" tab inside Projects, so the More sheet stops listing it twice. Nothing becomes unreachable.
        program = main.pop(6 if learning else 5)
        personal.insert(0, dict(program, label="My program"))
        by_label = {row["label"]: row for row in main + personal}
        more = [by_label["Meetings"], by_label["People"], by_label["My program"], by_label["My portfolio"], by_label["Saved"],
                by_label["Settings"]]
    else:
        by_label = {row["label"]: row for row in main + personal}
        more = [by_label["Meetings"], by_label["Programs"], by_label["People"], by_label["My portfolio"], by_label["Saved"],
                by_label["Settings"],
                item("Opportunities", "compass", reverse("open-projects") + "?tab=for-you", "Opportunities", note="Recommended projects")]
    if learning:
        # Release 2: Learn takes the fourth place on phones; Projects moves to the top of More.
        more.insert(0, by_label["Projects"])
        bottom = [dict(by_label["Home"]), dict(by_label["My work"], label="Work"), by_label["Learn"], by_label["Community"]]
    else:
        bottom = [dict(by_label["Home"]), dict(by_label["My work"], label="Work"), by_label["Community"], by_label["Projects"]]
    in_more = any(row["active"] for row in more)
    return {"main": main, "personal": personal, "more": more, "bottom": bottom, "more_active": in_more}


@register.simple_tag(takes_context=True)
def face_of(context, person):
    """A person's photo (only when this member may see it) or their initials."""
    from config.dashboard.member_home import faces, initials_of, person_name
    workspace = context.get("workspace")
    if person is None or workspace is None:
        return {"photo": "", "initials": "DN"}
    if not hasattr(person, "face_url"):
        faces(workspace, [person])
    return {"photo": person.face_url, "initials": initials_of(person_name(person))}


@register.filter
def since(moment):
    """'Just now', '18 min ago', '3 hr ago', 'Today', 'Yesterday', 'Monday', '12 Dec': how the member design writes times."""
    from django.utils import timezone
    if not moment:
        return ""
    now = timezone.localtime()
    local = timezone.localtime(moment)
    seconds = (now - local).total_seconds()
    if seconds < 60:
        return "Just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 6 * 3600:
        return f"{int(seconds // 3600)} hr ago"
    days = (now.date() - local.date()).days
    if days == 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if 1 < days < 7:
        return f"{local:%A}"
    return f"{local.day} {local:%b}" + (f" {local.year}" if local.year != now.year else "")
