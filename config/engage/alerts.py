"""Personal alerts: an email when something happened for this person (a reply, a team used their idea, someone asked
for their feedback) and they haven't seen it in DigiNorth yet.

Rules (from the member-return brief):
- only real personal events, never general news;
- wait a little (ALERT_DELAY) so a quick reply, or reading it in DigiNorth, cancels the email;
- several events become one email, and one event is never emailed twice;
- nothing between 9 pm and 7 am Lagos time;
- notices that already have their own email (task feedback, meeting invitations) are left to that email;
- the member can stop them with one click.
"""
from datetime import timedelta

from django.db.models import Max, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from config.operations import models as m

from . import delivery
from .emails import first_name, frame, go_link, member_footer, member_footer_text, plain_text, section, snippet
from .models import Email

ALERT_DELAY = timedelta(minutes=15)
OLDEST = timedelta(days=2)
GAP = timedelta(minutes=30)          # at most one alert per person in this time
QUIET_FROM, QUIET_UNTIL = 21, 7      # Lagos hours
ALERTED = ("community:comment:", "engage:")


def quiet(now):
    hour = timezone.localtime(now).hour
    return hour >= QUIET_FROM or hour < QUIET_UNTIL


def waiting(workspace, now):
    """Unread personal notices old enough to alert about and newer than this person's last alert."""
    query = Q()
    for prefix in ALERTED:
        query |= Q(event_key__startswith=prefix)
    last = Email.objects.filter(workspace=workspace, kind=Email.Kind.ALERT).aggregate(last=Max("created"))["last"]
    # A daily replies email (the older way) already covered what came before it: never email an event twice.
    replied = Email.objects.filter(workspace__identity=workspace.identity, kind=Email.Kind.REPLIES).aggregate(last=Max("created"))["last"]
    last = max([moment for moment in (last, replied) if moment], default=None)
    rows = (workspace.operations_notices.filter(query, read__isnull=True, created__lte=now - ALERT_DELAY, created__gte=now - OLDEST)
            .filter(email_deliveries__isnull=True).exclude(mobile_deliveries__sent__isnull=False)
            .exclude(event_key__startswith="engage:brainbreak:")  # a Brain Break reminder is its own one-a-day message
            .order_by("-created", "-pk"))
    if last:
        rows = rows.filter(created__gt=last)
    return list(rows[:6]), last


def alert_email(workspace, email_id, notices):
    """(subject, html, text) for one person's waiting notices, or None if they've all been read meanwhile."""
    fresh = [row for row in m.Notice.objects.filter(pk__in=[n.pk for n in notices], read__isnull=True).order_by("-created")]
    if not fresh:
        return None
    rows = [(row.title, f"“{snippet(row.body, 140)}”" if row.body else "", go_link(email_id, reverse("notice-open", args=[row.pk])))
            for row in fresh[:5]]
    name = first_name(workspace)
    hello = f"Hello {name}," if name else "Hello,"
    first = fresh[0]
    title = first.title if len(fresh) == 1 else f"{first.title}, and {len(fresh) - 1} more"
    intro = f"{hello} this happened on DigiNorth while you were away. It only takes a minute to see it."
    button = ("See it on DigiNorth", go_link(email_id, reverse("notice-open", args=[first.pk]) if len(fresh) == 1 else reverse("operations:inbox")))
    sections = [("For you", rows)]
    html = frame(title, escape(intro), "".join(section(h, r) for h, r in sections), button, member_footer(workspace, "alert"),
                 preheader=rows[0][1][:120] or title)
    return title[:200], html, plain_text(title, intro, sections, button, member_footer_text(workspace, "alert"))


def alerts(now=None, force=False):
    """Write one alert per person with something personal waiting. Returns how many were written."""
    from .jobs import everyone
    now = now or timezone.now()
    if quiet(now) and not force:
        return 0
    written = 0
    recent = m.Notice.objects.filter(read__isnull=True, created__lte=now - ALERT_DELAY, created__gte=now - OLDEST,
                                     email_deliveries__isnull=True).filter(
        Q(event_key__startswith=ALERTED[0]) | Q(event_key__startswith=ALERTED[1])).values_list("workspace_id", flat=True)
    for workspace in everyone().filter(pk__in=set(recent)):
        if delivery.unsubscribed(workspace, Email.Kind.ALERT):
            continue
        notices, last = waiting(workspace, now)
        if not notices or (last and last > now - GAP):
            continue
        key = f"alert:{workspace.pk}:{notices[0].pk}"
        row = delivery.queue(Email.Kind.ALERT, key, workspace.identity.email,
                             lambda pk, w=workspace, found=notices: alert_email(w, pk, found), workspace=workspace)
        written += bool(row)
    return written
