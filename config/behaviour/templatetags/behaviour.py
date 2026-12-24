"""Template helpers for Release 1: whether a switch is on, and the reply promise (shown only when it can be kept)."""
from django import template

from ..features import feature

register = template.Library()

PROMISE = "Someone usually replies within a day."


@register.simple_tag
def feature_on(key):
    return feature(key)


@register.simple_tag
def reply_promise():
    """The promise, or nothing. Management turns it on, and only when the next 14 days are covered by agreed responders."""
    if not feature("reply_promise"):
        return ""
    from config.engage.responders import promise_allowed
    return PROMISE if promise_allowed() else ""


@register.filter
def ratio(value):
    """{'n': 3, 'of': 12, 'pct': 25} as '3 of 12 (25%)'; no percentage for groups under five; '–' when nobody counts."""
    if not isinstance(value, dict) or "n" not in value:
        return "–" if value in (None, "") else value
    if not value.get("of"):
        return "None yet"
    text = f"{value['n']} of {value['of']}"
    return f"{text} ({value['pct']}%)" if value.get("pct") is not None else text


@register.filter
def get(mapping, key):
    return mapping.get(key) if isinstance(mapping, dict) else None


@register.filter
def page_name(key):
    from config.engage.views import page_names
    return page_names().get(key, key or "Unknown page")
