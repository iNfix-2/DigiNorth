"""The background part of Behavioural intelligence, run from the existing engagement job (engage.jobs.tick).

- Daily report: after 7 am Lagos time, for the day before. Weekly report: on Mondays, for the week before.
- Operational alerts: a notice under the bell for management, at most one per problem per day. Their keys start with
  "behaviour:", so they never become alert emails (engage.alerts only emails keys starting "community:comment:" or
  "engage:").
- Reply-queue notices to responders, only when the reply_notify switch is on.
- Old events and reports are deleted after RETENTION_DAYS.

Nothing here writes to members or sends email. A failure is logged and the engagement job carries on.
"""
import logging
from datetime import datetime, time, timedelta

from django.utils import timezone

from .models import RETENTION_DAYS, Event, Report

log = logging.getLogger(__name__)
REPORT_HOUR = 7
FAILED_EMAILS = 5        # bounced or failed in 24 hours before it's an alert


def local_midnight(day):
    return timezone.make_aware(datetime.combine(day, time.min), timezone.get_current_timezone())


def managers():
    from config.accounts.models import Role, RoleAssignment, Scope
    return RoleAssignment.objects.filter(active=True, role=Role.MANAGEMENT, scope=Scope.ECOSYSTEM, identity__development_only=False,
                                         identity__user__is_active=True)


def operational_alerts(now):
    """Significant failures only: emails failing in numbers, and first posts nobody has answered for a day."""
    from config.engage.models import Email
    from config.engage.responders import queue
    alerts = []
    failed = Email.objects.filter(created__gte=now - timedelta(hours=24), status__in=(Email.Status.BOUNCED, Email.Status.FAILED)).count()
    if failed >= FAILED_EMAILS:
        alerts.append({"key": f"emails:{timezone.localdate(now)}", "title": f"{failed} emails bounced or failed in 24 hours",
                       "detail": "Check the email log and the sending service before more go out.", "link": "/dashboard/behaviour/?tab=communication"})
    for item in queue(now):
        if item["first"] and item["state"] == "overdue":
            alerts.append({"key": f"first-post:{item['post'].pk}", "title": "A member's first post has waited a day for a reply",
                           "detail": item["excerpt"], "link": item["url"]})
    return alerts


def tell_managers(alerts):
    from config.engage.community import tell
    from .record import once
    told = 0
    for alert in alerts:
        if not once("ops_alert", None, "alert", None, key=f"ops_alert:{alert['key']}"[:120], detail=alert["title"]):
            continue
        for workspace in managers():
            tell(workspace, f"behaviour:{alert['key']}", alert["title"], alert["detail"], alert["link"])
        told += 1
    return told


def write_report(kind, starts, ends, now, alerts):
    from .measures import summary
    if Report.objects.filter(kind=kind, starts=starts).exists():
        return None
    data = summary(starts, ends, now)
    row, made = Report.objects.get_or_create(kind=kind, starts=starts, defaults={"ends": ends, "data": data,
                                             "alerts": [{"title": a["title"], "detail": a["detail"]} for a in alerts]})
    return row if made else None


def run(now=None, write=print):
    now = now or timezone.now()
    local = timezone.localtime(now)
    alerts = []
    try:
        alerts = operational_alerts(now)
        told = tell_managers(alerts)
        if told:
            write(f"Behaviour alerts for management: {told}")
    except Exception:  # noqa: BLE001 - never stop the engagement job
        log.exception("Behaviour alerts failed")
    try:
        from config.engage.responders import notify
        sent = notify(now)
        if sent:
            write(f"Reply-queue notices: {sent}")
    except Exception:  # noqa: BLE001
        log.exception("Reply-queue notices failed")
    try:
        from config.engage.answers import run as follow_up
        sent = follow_up(now)
        if sent:
            write(f"Request follow-ups: {sent}")
    except Exception:  # noqa: BLE001
        log.exception("Request follow-ups failed")
    if local.hour >= REPORT_HOUR:
        today = local.date()
        try:
            if write_report(Report.Kind.DAILY, local_midnight(today - timedelta(days=1)), local_midnight(today), now, alerts):
                write("Behaviour: daily report written")
            if today.weekday() == 0 and write_report(Report.Kind.WEEKLY, local_midnight(today - timedelta(days=7)), local_midnight(today), now, alerts):
                write("Behaviour: weekly report written")
        except Exception:  # noqa: BLE001
            log.exception("Behaviour report failed")
    try:
        cutoff = now - timedelta(days=RETENTION_DAYS)
        Event.objects.filter(at__lt=cutoff).delete()
        Report.objects.filter(created__lt=cutoff).delete()
    except Exception:  # noqa: BLE001
        log.exception("Behaviour clean-up failed")
