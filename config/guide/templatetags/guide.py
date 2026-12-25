"""The guidance around every dashboard page: the trail, the page explanation, the help panel and the tours."""
from django import template
from django.middleware.csrf import get_token
from django.templatetags.static import static
from django.urls import reverse

from config.behaviour.features import feature
from config.operations.shared_mail import ADDRESS

from ..journey import progress_for
from ..models import TourStep
from ..palette import actions
from ..pages import all_terms, crumbs, explain, find_guide, page_key, with_terms
from ..views import can_edit

register = template.Library()

WELCOME = {
    "member": "Your workspace is where you learn, work on tasks, join projects and meet other members. A quick tour shows you where everything is.",
    "ambassador": "Your workspace is where you support your members, record outreach and hand in your reports. A quick tour shows you where everything is.",
    "management": "Your workspace is where you run DigiNorth: people, programs, work, meetings and mail. A quick tour shows you where everything is.",
}


# Release 1 (switch tour_short): members get three stops instead of seven. The rest of the menu explains itself.
SHORT_MEMBER_TOUR = [
    {"target": "[data-tour=next-step]", "title": "Your next step",
     "text": "This card always shows the one thing worth doing next. It changes as you go."},
    {"target": "[data-tour=nav-community]", "title": "Where members talk",
     "text": "Community is where members share problems, ask questions and reply to each other. Replies to you also appear under the bell."},
    {"target": "[data-tour=help]", "title": "Help is always here",
     "text": "Open Help & support for an explanation of the page you are on, answers to common questions, or to ask a person."},
]


def terms_for(request):
    if not hasattr(request, "_guide_terms"):
        request._guide_terms = all_terms()
    return request._guide_terms


def steps(tour, role):
    return [{"target": row.target, "title": row.title, "text": row.text}
            for row in TourStep.objects.filter(tour=tour, role__in=[role, ""]).order_by("order", "pk")]


def welcome_tour(role):
    if role == "member" and feature("tour_short"):
        return SHORT_MEMBER_TOUR
    return steps("welcome", role)


@register.simple_tag(takes_context=True)
def guide_frame(context):
    request, workspace = context.get("request"), context.get("workspace")
    if not request or not workspace or not getattr(request, "user", None) or not request.user.is_authenticated:
        return None
    key = page_key(request, context)
    role = workspace.role
    progress = progress_for(workspace.identity)
    guide = find_guide(key, role)
    editor = can_edit(workspace)
    first = workspace.identity.user.first_name.strip()
    page_tour = steps(key, role) if key and key != "home" else []
    # Members' Home follows the approved member design: no pop-up over the first action. The tour stays in Help.
    welcome = key == "home" and not progress.welcomed and role != "member"
    once = feature("guide_once")
    config = {
        "page": key, "role": role, "csrf": get_token(request), "sprite": static("images/icons.svg"),
        "urls": {"help": reverse("guide-help"), "event": reverse("guide-event"), "report": reverse("guide-report"), "draft": reverse("guide-draft"),
                 "home": reverse("dashboard"), "search": reverse("operations:search"), "manage": reverse("guide-manage") if editor else ""},
        "tour": page_tour,
        "welcome_tour": welcome_tour(role) if key == "home" else [],
        "guide_once": once,
        "welcome": {"title": f"Welcome to DigiNorth{', ' + first if first else ''}", "text": WELCOME.get(role, WELCOME["member"])} if welcome else None,
        "actions": actions(workspace, context.get("navigation") or [], editor),
        "support": ADDRESS,
    }
    return {
        "key": key, "guide": guide, "folded": key in progress.folded, "once": once,
        "purpose": with_terms(guide.purpose, terms_for(request)) if guide else "",
        "can_do": [with_terms(line.strip(), terms_for(request)) for line in guide.can_do.splitlines() if line.strip()] if guide else [],
        "strip": bool(guide) and key not in ("home", "mail"),
        "has_tour": bool(page_tour), "crumbs": crumbs(context, key), "config": config,
    }


@register.simple_tag(takes_context=True)
def term(context, key, word=""):
    """A word with an ⓘ beside it that explains it in place: {% term "cohort" %} or {% term "cohort" "cohorts" %}."""
    request = context.get("request")
    found = terms_for(request).get(key) if request else None
    if not found:
        return word or key
    return explain(word or found.name, found)
