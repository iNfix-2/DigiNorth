import re
from urllib.parse import urlsplit

from django.urls import Resolver404, resolve

QUERY = re.compile(r"^[A-Za-z0-9_=&.\-+]*$")
FRAGMENT = re.compile(r"^[A-Za-z0-9_\-]*$")
PAGES = {
    "dashboard", "admin-followups", "intake-checklist", "operations:account", "operations:inbox", "operations:notice",
    "operations:notification-preferences", "hub:home", "hub:digimail-settings", "open-projects", "community-feed",
    "community-post", "members", "member-card", "challenges", "challenge", "people:index", "people:action", "work-draft", "question",
    "question-review", "portfolio", "engagement", "participation", "work-draft-preview", "feedback-reply", "question-lead", "notice-open",
    "project-page", "member-welcome",
    "brainbreak:library", "brainbreak:daily", "brainbreak:play", "brainbreak:game", "brainbreak:week1", "brainbreak:projects",
    "brainbreak:join", "brainbreak:team-task", "brainbreak:preferences",
}
MODULES = {"meetings", "innovation", "community", "work", "programs"}
RECORDS = {"task", "project", "enrollment", "meeting", "cohort"}


def member_destination(path):
    """Return the address only if it is one of DigiNorth's own pages a person may be sent back to, else "".

    A plain query (?show=questions) and a fragment (#comment-12) are kept, so a link can open the exact item."""
    if not isinstance(path, str) or not path or len(path) > 300 or not path.startswith("/") or path.startswith("//"):
        return ""
    if any(c in path for c in "\\\r\n\t %@"):
        return ""
    parts = urlsplit(path)
    if parts.scheme or parts.netloc or not QUERY.match(parts.query) or not FRAGMENT.match(parts.fragment):
        return ""
    try:
        route = resolve(parts.path)
    except Resolver404:
        return ""
    if route.view_name in PAGES:
        return path
    if route.view_name == "operations:index" and route.kwargs.get("module") in MODULES:
        return path
    if route.view_name == "operations:detail" and route.kwargs.get("kind") in RECORDS:
        return path
    return ""


def destination_label(path):
    """A plain line for the sign-in page saying where a link will take the person, without naming any record (the page
    is public, so a forwarded link must not reveal a project, task or person)."""
    if not member_destination(path):
        return ""
    route = resolve(urlsplit(path).path)
    name, kwargs = route.view_name, route.kwargs
    if name in ("work-draft", "work-draft-preview", "feedback-reply") or (name == "operations:index" and kwargs.get("module") == "work") \
            or (name == "operations:detail" and kwargs.get("kind") == "task"):
        return "Sign in to carry on with your work. We'll take you straight back to it."
    if name in ("question", "question-review", "question-lead"):
        return "Sign in to answer a project question. It takes a few minutes."
    if name in ("open-projects", "project-page") or (name == "operations:detail" and kwargs.get("kind") == "project"):
        return "Sign in to see the project. We'll take you straight to it."
    if name.startswith("brainbreak:"):
        return "Sign in to play Brain Break. We'll take you straight to the puzzle."
    if name in ("community-feed", "community-post", "challenges", "challenge"):
        return "Sign in to see the conversation and reply."
    if (name == "operations:index" and kwargs.get("module") == "meetings") or (name == "operations:detail" and kwargs.get("kind") == "meeting"):
        return "Sign in to see the meeting and reply to the invitation."
    if name in ("operations:inbox", "operations:notice", "notice-open"):
        return "Sign in to see what's new for you."
    return "Sign in and we'll take you straight back to the page you opened."
