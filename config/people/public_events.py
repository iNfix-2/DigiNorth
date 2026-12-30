"""The meetings the public homepage shows: only those a manager ticked "Show on the DigiNorth homepage" for."""
from zoneinfo import ZoneInfo

from django.utils import timezone

from config.operations.models import Meeting

UPCOMING, TOTAL = 6, 4
FIRST_MEETUP = "Emerging Technology meetup"


def clock(moment):
    return f"{moment.hour % 12 or 12}" + (f":{moment:%M}" if moment.minute else "")


def half(moment):
    return "am" if moment.hour < 12 else "pm"


def card(meeting, now):
    try:
        zone = ZoneInfo(meeting.timezone_name or "Africa/Lagos")
    except Exception:  # noqa: BLE001 - an unknown zone name falls back to DigiNorth's own
        zone = ZoneInfo("Africa/Lagos")
    start, end, today = meeting.starts.astimezone(zone), meeting.ends.astimezone(zone), now.astimezone(zone).date()
    begin = clock(start) + ("" if half(start) == half(end) else f" {half(start)}")
    kind = "event" if meeting.meeting_type == "general" else meeting.meeting_type.replace("_", " ").lower()
    upcoming, days = meeting.ends >= now, (start.date() - today).days
    online = meeting.format != Meeting.Format.PHYSICAL
    # Someone may have put the joining link in the place box. The public never gets that.
    place = "" if "://" in meeting.location or meeting.format == Meeting.Format.VIRTUAL else meeting.location.strip()
    return {
        "id": meeting.pk, "title": meeting.title, "about": meeting.description or meeting.purpose, "upcoming": upcoming,
        "kind": f"Upcoming {kind}" if upcoming else kind.capitalize(),
        "badge": "Today" if days <= 0 else "Tomorrow" if days == 1 else f"Next {kind}",
        "date": f"{start:%Y-%m-%d}", "day": f"{start:%A} {start.day} {start:%B %Y}", "short": f"{start.day} {start:%B}",
        "time": f"{begin}–{clock(end)}\u00a0{half(end)}",
        "place": f"{place}, and online" if place and online else place or ("Online" if online else ""),
        "flyer": meeting.flyer_url, "small": meeting.flyer_small_url,
    }


def homepage_events(now=None):
    """What is coming up, soonest first, then the latest past events until there are four."""
    now = now or timezone.now()
    from .event_pages import address
    shown = Meeting.objects.filter(homepage=True, demo=False, cancelled=False,
                                   status__in=(Meeting.Status.SCHEDULED, Meeting.Status.COMPLETED)).prefetch_related("event_pages")
    coming = list(shown.filter(ends__gte=now, status=Meeting.Status.SCHEDULED).order_by("starts")[:UPCOMING])
    past = list(shown.filter(ends__lt=now).order_by("-starts")[:max(0, TOTAL - len(coming))])
    cards = []
    for meeting in coming + past:
        row = card(meeting, now)
        # A meeting on an open event page links to it, so people can register there.
        page = next((page for page in meeting.event_pages.all() if page.open), None) if meeting.starts > now else None
        row["register"] = address(page) if page else ""
        cards.append(row)
    return cards


def first_meetup_missing():
    """The first meetup keeps its fixed card until load_event_flyers has added it as a meeting."""
    return not Meeting.objects.filter(title__iexact=FIRST_MEETUP, demo=False).exists()
