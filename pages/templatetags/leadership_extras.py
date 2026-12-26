from django import template
from django.templatetags.static import static

from pages.models import LeadershipMember


register = template.Library()

COVENANT_NAME = "covenant iregbeyen"
ABRAHAM_NAME = "abraham salifu"
COVENANT_SUPPLIED_PORTRAIT = "images/leadership/covenant-iregbeyen-user.svg"


def _normalise_name(leader):
    return (getattr(leader, "full_name", "") or "").strip().casefold()


def _stored_portrait_url(leader):
    if not leader:
        return ""

    portrait = getattr(leader, "portrait", None)
    if portrait:
        try:
            return portrait.url
        except (ValueError, AttributeError):
            pass

    static_path = (getattr(leader, "portrait_static_path", "") or "").strip()
    if static_path:
        return static(static_path)

    return ""


def _covenant_record():
    return LeadershipMember.objects.filter(
        full_name__iexact="Covenant Iregbeyen",
        is_published=True,
        is_archived=False,
    ).first()


@register.simple_tag
def leadership_portrait_url(leader):
    """Return the art-directed portrait URL for a public leadership card.

    Covenant uses the supplied approved portrait. Abraham intentionally uses
    Covenant's previously stored portrait, per the approved editorial mapping.
    Everyone else continues to use the live database/static source of truth.
    """
    name = _normalise_name(leader)

    if name == COVENANT_NAME:
        return static(COVENANT_SUPPLIED_PORTRAIT)

    if name == ABRAHAM_NAME:
        covenant = _covenant_record()
        covenant_existing = _stored_portrait_url(covenant)
        if covenant_existing:
            return covenant_existing

    return _stored_portrait_url(leader)


@register.simple_tag
def leadership_portrait_focal(leader):
    name = _normalise_name(leader)

    if name == COVENANT_NAME:
        return "center 32%"

    if name == ABRAHAM_NAME:
        covenant = _covenant_record()
        if covenant:
            return (covenant.portrait_focal_position or "center center").strip()

    return (getattr(leader, "portrait_focal_position", "") or "center center").strip()
