"""Which page someone is on, the trail back to Home, and the explanation for it."""
import re

from django.urls import reverse
from django.utils.html import format_html, format_html_join

from config.operations.templatetags.ui import icon

from .models import PageGuide, Term

MAIL_PAGES = {"mail-crm": "audience", "mail-crm-history": "contact", "campaign-detail": "mail-campaign",
              "campaign-workshop": "mail-campaign", "saved-audience": "saved-audience", "portal-queue": "applications",
              "portal-detail": "application", "registration-activity": "application", "guide-manage": "guidance"}


def page_key(request, context):
    """A short name for the page, such as work, record-task or mail-campaigns. Guidance is filed under it."""
    match = getattr(request, "resolver_match", None)
    if not match:
        return ""
    name, kwargs = match.url_name or "", match.kwargs
    if match.view_name == "dashboard":
        return "home"
    if match.view_name == "workspace-mail":
        tool = request.GET.get("tool", "")
        return f"mail-{tool}" if tool in ("contacts", "calendar", "folders", "rules") else "mail"
    if match.view_name == "campaigns":
        return "mail-growth" if request.GET.get("growth") else "mail-campaigns"
    if match.view_name in MAIL_PAGES:
        return MAIL_PAGES[match.view_name]
    if match.namespace == "operations":
        if name == "index":
            return kwargs.get("module", "")
        if name == "detail":
            return f"record-{kwargs.get('kind', '')}"
        if name == "action":
            return f"form-{kwargs.get('kind', '')}"
        if name == "inbox":
            return "notifications"
        if name in ("account", "notification-preferences"):
            return "account"
        return name
    if match.namespace == "people":
        return "people" if name == "index" else f"people-{name}"
    if match.namespace == "invitations":
        return "invitations"
    return name.replace("_", "-")


def find_guide(key, role):
    """The explanation for this page and role, falling back to the one for everyone."""
    if not key:
        return None
    rows = {row.role: row for row in PageGuide.objects.filter(key=key, role__in=[role, ""])}
    return rows.get(role) or rows.get("")


TERM = re.compile(r"\[\[([a-z0-9-]+)(?:\|([^\]]{1,60}))?\]\]")


def with_terms(text, terms=None):
    """Plain text in which [[cohort]] or [[cohort|cohorts]] becomes the word with an ⓘ that explains it."""
    terms = terms if terms is not None else all_terms()
    parts, last = [], 0
    for found in TERM.finditer(text):
        parts.append(format_html("{}", text[last:found.start()]))
        term = terms.get(found.group(1))
        word = found.group(2) or (term.name.lower() if term else found.group(1).replace("-", " "))
        parts.append(explain(word, term) if term else format_html("{}", word))
        last = found.end()
    parts.append(format_html("{}", text[last:]))
    return format_html_join("", "{}", ((part,) for part in parts))


def all_terms():
    return {term.key: term for term in Term.objects.all()}


def explain(word, term):
    """A word with a small button beside it that shows what it means, without leaving the page."""
    return format_html(
        '<span class="term">{}<button type="button" class="term-tip" aria-expanded="false" aria-label="What does {} mean?">{}</button>'
        '<span class="term-text" role="note" hidden><b>{}</b> {}</span></span>',
        word, term.name.lower(), icon("info"), term.name, term.meaning)


def crumbs(context, key):
    """The trail from Home to this page: Home, then the section, then the page itself when it is deeper."""
    if key == "home":
        return []
    trail = [("Home", reverse("dashboard"))]
    nav = context.get("active_nav") or ""
    heading = str(context.get("heading") or "")
    if nav and nav != "Home":
        url = {"Mail": reverse("workspace-mail"), "People": reverse("people:index")}.get(nav)
        if url is None:
            url = reverse("operations:index", args=[nav.lower()]) if nav.lower() in ("work", "meetings", "programs", "innovation", "community", "insights") else ""
        trail.append(("My profile" if nav == "People" and context.get("workspace") and context["workspace"].role == "member" else nav, url))
    if key in ("contact",):
        trail.append(("Audience", reverse("mail-crm")))
    if key in ("mail-campaign", "saved-audience", "mail-growth"):
        trail.append(("Campaigns", reverse("campaigns")))
    if key.startswith("record-") or key.startswith("form-"):
        module = context.get("module")
        if module and nav.lower() != module:
            trail.append((module.capitalize(), reverse("operations:index", args=[module])))
    if heading and heading != trail[-1][0]:
        trail.append((heading, ""))
    return trail
