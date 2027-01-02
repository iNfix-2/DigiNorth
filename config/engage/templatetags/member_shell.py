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
    from config.streaming.views import live_on
    if live_on() and not workspace.identity.development_only:
        live = item("Live sessions", "video", reverse("live-watch"))
        main.append(live)
        more.insert(0, live)
    from config.brainbreak.engine import can_play
    if can_play(workspace):
        # Brain Break (switch brain_break): after Community in the sidebar, first in More on phones. Nothing else moves.
        brain = item("Brain Break", "lightbulb", reverse("brainbreak:library"))
        main.insert(main.index(by_label["Community"]) + 1, brain)
        more.insert(0, brain)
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


# ---- Pictures, icons and gentle motion (switch illustrations) --------------------------------------------------------
# Every drawing is decorative (alt=""): the words beside it say the same thing, so nothing is lost when it's off.
ART = {"hello", "problem", "learn", "mentor", "team", "tasks", "inbox", "saved", "celebrate", "feedback", "calendar"}
# Home's next step: which drawing goes with which kind of action (dashboard/member_home.pick()).
ART_FOR_ACTION = {"setup": "team", "revision": "feedback", "notice": "hello", "due": "tasks", "ready": "celebrate",
                  "draft": "problem", "hello": "hello", "intro": "hello", "first-share": "problem", "problem": "problem",
                  "portfolio": "celebrate", "help": "mentor", "question": "team", "first-light": "problem", "first-saved": "saved",
                  "application": "problem"}
# The icon beside each page title, by the page's place in the menu.
PAGE_ICONS = {"Work": "clipboard-list", "Learn": "book-open", "Community": "messages-square", "Projects": "folder-kanban",
              "Meetings": "calendar-days", "Programs": "graduation-cap", "Portfolio": "award", "Saved": "bookmark",
              "Settings": "settings", "Notifications": "bell", "People": "users-round", "Innovation": "lightbulb"}
# Week 1 areas (engage.drafts.AREAS) and their icons.
AREA_ICONS = {"School and learning": "graduation-cap", "Health": "heart-pulse", "Farming and food": "sprout",
              "Transport": "bus", "Money and jobs": "wallet", "Power and environment": "zap", "Something else": "sparkles"}


def pictures_on():
    from config.behaviour.features import feature
    return feature("illustrations")


@register.simple_tag
def lively():
    """' m-lively' on the member page body when the switch is on: the CSS for pictures and motion hangs off it."""
    return " m-lively" if pictures_on() else ""


@register.simple_tag
def art_for(kind):
    """The drawing for Home's next-step card, or '' (the card then keeps its original drawing)."""
    return ART_FOR_ACTION.get(kind, "") if pictures_on() else ""


@register.simple_tag
def spot(name, icon_name):
    """An empty page's picture: the drawing when the switch is on, otherwise the small icon in a circle, as before."""
    from django.templatetags.static import static
    from django.utils.html import format_html
    from config.operations.templatetags.ui import icon
    if pictures_on() and name in ART:
        return format_html('<img class="m-pic" src="{}" alt="" width="170" height="140" loading="lazy">',
                           static(f"images/member/art/{name}.svg"))
    return format_html('<span class="m-circle">{}</span>', icon(icon_name))


@register.simple_tag
def page_badge(nav):
    """The coloured icon tile beside a member page's title, or '' when the switch is off or the page has none."""
    from django.utils.html import format_html
    from config.operations.templatetags.ui import icon
    name = PAGE_ICONS.get(nav or "")
    if not name or not pictures_on():
        return ""
    return format_html('<span class="m-badge" aria-hidden="true">{}</span>', icon(name))


@register.simple_tag
def area_icon(area):
    """An icon in front of a Week 1 area chip, or '' when the switch is off."""
    from config.operations.templatetags.ui import icon
    name = AREA_ICONS.get(area)
    return icon(name) if name and pictures_on() else ""


# Confirmations for something a member actually achieved. Only these get the small celebration; every other
# confirmation keeps the plain toast. The wording comes from the views (drafts, projects, learning, challenges).
MILESTONES = ("Submitted.", "You're on the ", "Your project is ready.", "Step finished.", "You're in!",
              "Thank you. You're listed as a mentor.", "Saved. That's the first part of your Week 1.", "Handed in.")


@register.simple_tag
def toast_kind(message):
    """'celebrate' for a real milestone's confirmation when the switch is on, otherwise ''."""
    text = str(message)
    return "celebrate" if pictures_on() and text.startswith(MILESTONES) else ""


@register.simple_tag
def reply_starters():
    """Switch reply_starters: the sentence starts under a reply box (an empty list when it's off)."""
    from config.engage.community import reply_starters as starts
    return starts()
