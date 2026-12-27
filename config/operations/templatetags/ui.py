"""Small helpers every page shares: icons, status colours and friendly dates."""
import re
from datetime import date, datetime

from django import forms, template
from django.templatetags.static import static
from django.utils import timezone
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def icon(name, label=""):
    """Draw one icon from the shared file. Pass a label only when no text sits beside it."""
    href = static("images/icons.svg")
    if label:
        return format_html('<svg class="icon" role="img" aria-label="{}"><use href="{}#{}"></use></svg>', label, href, name)
    return format_html('<svg class="icon" aria-hidden="true"><use href="{}#{}"></use></svg>', href, name)


# Checked in order, so "Assigned · Overdue" reads as overdue and "Not approved" never reads as approved.
# Words match from their start only: "absent" must not count as "sent", nor "inactive" as "active".
TONES = [(name, re.compile(rf"\b(?:{'|'.join(words)})")) for name, words in (
    ("bad", ("overdue", "declined", "rejected", "failed", "cancelled", "suspended", "revoked", "bounced", "complained",
             "needs attention", "escalated", "no longer")),
    ("warn", ("revision", "needs support", "required", "awaiting", "pending", "on hold", "due soon", "due today", "waitlisted",
              "follow-up", "expired", "queued", "clarification", "outstanding", "uncertain", "not sent", "absent")),
    ("calm", ("draft", "archived", "ended", "inactive", "closed", "not started", "withdrawn", "past", "optional", "not recorded")),
    ("good", ("approved", "complete", "active", "accepted", "onboarded", "published", "delivered", "resolved", "on track",
              "enrolled", "verified", "present", "launched", "sent", "happening")),
    ("info", ("progress", "in progress", "submitted", "review", "under review", "assigned", "scheduled", "upcoming", "shortlisted",
              "invited", "open", "planned", "completing", "activation", "tentative")),
)]


@register.filter
def tone(status):
    """Pick the colour family for a status. The words themselves always stay visible."""
    text = str(status or "").lower()
    return next((name for name, pattern in TONES if pattern.search(text)), "calm")


def local(value):
    return timezone.localtime(value) if timezone.is_aware(value) else value


def clock(moment):
    """4 pm, or 4:30 pm."""
    return f"{moment.hour % 12 or 12}{f':{moment:%M}' if moment.minute else ''} {'am' if moment.hour < 12 else 'pm'}"


@register.filter
def when(value):
    """A date people read at a glance: Today, Tomorrow or Fri 18 Dec, with the time."""
    if not value:
        return ""
    moment = local(value)
    days = (moment.date() - timezone.localdate()).days
    day = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get(days)
    if day is None:
        day = f"{moment:%a} {moment.day} {moment:%b}" + (f" {moment.year}" if moment.year != timezone.localdate().year else "")
    return f"{day}, {clock(moment)}"


@register.filter
def said(value, verb):
    """A date in the middle of a sentence: Sent today, 4 pm, or Due Fri 18 Dec, 4 pm."""
    moment = when(value)
    if moment.startswith(("Today", "Tomorrow", "Yesterday")):
        moment = moment[0].lower() + moment[1:]
    return f"{verb} {moment}"


def span(starts, ends):
    """When something runs: Tomorrow, 4 pm to 6 pm."""
    if local(starts).date() == local(ends).date():
        return f"{when(starts)} to {clock(local(ends))}"
    return said(ends, f"{when(starts)} to")


@register.filter
def readable(value):
    """Any fact as people say it: dates in words, and a long email address free to break before the @."""
    if isinstance(value, datetime):
        return when(value)
    if isinstance(value, date):
        return f"{value.day} {value:%b %Y}"
    if isinstance(value, str) and value.count("@") == 1 and " " not in value:
        return format_html("{}<wbr>@{}", *value.split("@"))
    return value


def due(task):
    """A deadline in a sentence: Due tomorrow, 4 pm, or Was due Tue 15 Dec, 4 pm."""
    if not task.completed and not task.due:
        return "No deadline"
    return said(task.completed or task.due, "Finished" if task.completed else "Was due" if task.overdue else "Due")


# What a member sees in place of the labels written for staff.
MEMBER_WORDS = {"Awaiting member": "To do", "Awaiting management": "With the team", "Awaiting management verification": "With the team",
                "Awaiting assigned ambassador verification": "With your ambassador"}


@register.filter
def plain(label):
    return MEMBER_WORDS.get(label, label)


@register.filter
def day_label(value):
    """The date on its own: Today, Tomorrow or Fri 18 Dec."""
    return when(value).rpartition(", ")[0] if value else ""


@register.filter
def percent_of(value, top):
    """Width of a bar, 0 to 100, for a value against the largest one."""
    try:
        return round(100 * float(value) / float(top)) if float(top) else 0
    except (TypeError, ValueError):
        return 0


@register.filter
def largest(pairs):
    """The biggest number in a list of (label, number) pairs."""
    return max((value for _, value in pairs), default=0)


@register.filter
def axis_top(value):
    """Round a chart's highest value up to a number that is easy to read: 4, 10, 20, 50, 100…"""
    scale = 1
    while True:
        for step in (4, 6, 8, 10, 20, 30, 40, 50, 60, 80):
            if value <= step * scale:
                return step * scale
        scale *= 10


@register.filter
def halve(value):
    return value // 2


@register.filter
def initials(name):
    """Zainab Bello becomes ZB, for the circle shown when someone has no photo."""
    return "".join(part[0].upper() for part in str(name or "").split()[:2])


@register.filter
def words(text):
    """Split a short fixed list written in a template."""
    return text.split()


@register.filter
def shape(field):
    """How a form field is laid out: check (one tick box), group (a set of choices), wide or half."""
    widget = field.field.widget
    if isinstance(widget, (forms.CheckboxSelectMultiple, forms.RadioSelect)):
        return "group"
    if isinstance(widget, forms.CheckboxInput):
        return "check"
    if isinstance(widget, (forms.Textarea, forms.FileInput, forms.SelectMultiple)):
        return "wide"
    return "wide" if field.name in WIDE_FIELDS and not isinstance(widget, forms.Select) else "half"


# One-line answers that still need the full width.
WIDE_FIELDS = {"title", "name", "subject", "link", "online_url", "external_url", "repository", "demo_url", "responsibility",
               "next_action", "evidence", "audience", "contact", "organisation"}
