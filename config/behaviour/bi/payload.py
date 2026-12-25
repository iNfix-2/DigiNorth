"""Everything one dashboard view needs, in one JSON document, from one Snapshot. The browser draws; Django counts."""
import csv
import io

from django.utils import timezone

from .. import populations as pop
from ..models import AlertRead
from . import events as E
from . import followups as F
from . import improve as I
from . import report as R
from .constants import TRACKING_GAPS
from .period import local

PAGES = ("home", "activity", "members", "funnels", "retention", "community", "work", "mail", "friction", "follow", "experiments",
         "research", "release")


def gaps(period):
    found = []
    for start, end, reason in TRACKING_GAPS:
        if start < period.end and end > period.start:
            found.append({"from": f"{local(start).day} {local(start):%b %H:%M}", "to": f"{local(end).day} {local(end):%b %H:%M}", "reason": reason})
    return found


def build(scope, params, now=None):
    now = now or timezone.now()
    snap = R.build(scope, params, now)
    obs = R.observed(scope, now, snap.period.tracked_from) if snap.period.key != "observed" else snap
    queue = F.items(scope, now, snap.staff)
    rota = F.rota(now)
    work = snap.work(obs)
    apps = snap.applications()
    issues = I.friction(snap, obs, queue, work, apps)
    reg = I.register()
    owners = {i["owner"] for i in queue if i["owner"]} | {b for i in queue for b in i["backup"]}
    owners |= {d["primary"] for d in rota["days"] if d["primary"]} | {d["backup"] for d in rota["days"] if d["backup"]}
    owners |= {t["owner"] for t in reg["tests"] if t["owner"]}
    owners |= {h["by"] for i in queue for h in i["history"] if h.get("by")}
    replies = {i["reply"]["by"] for i in queue if i.get("reply")}
    staff, peers = F.staff_choices()
    choices = [p.pk for p in staff] + [p.pk for p in peers]
    people = snap.people(extra=owners | replies | set(choices) | {scope.workspace.pk})
    stats = snap.member_stats()
    from config.mobile.models import Action
    from django.db.models import Count
    channels=list(Action.objects.filter(workspace_id__in=snap.ids,created__gte=snap.period.start,
                         created__lt=snap.period.end).values("platform").annotate(
                         people=Count("workspace",distinct=True),actions=Count("id")).order_by("platform"))
    data = {
        "asOf": now.isoformat(), "asOfLabel": f"{local(now).day} {local(now):%b %Y · %H:%M} WAT", "version": E.METRIC_VERSION,
        "period": snap.period.as_json(), "observed": obs.period.as_json(), "gaps": gaps(snap.period),
        "holiday": any(pop.day_in_holiday(d) for d in snap.period.days),
        "me": {"id": scope.workspace.pk, "name": scope.name, "initials": people.get(scope.workspace.pk, {}).get("initials", "")},
        "people": people, "eligible": sorted(snap.ids),
        "owners": {"staff": [p.pk for p in staff], "peers": [p.pk for p in peers]},
        "segs": {k: sorted(v) for k, v in snap.segs.items()},
        "singleDay": snap.single_day,
        "kpis": snap.kpis(),
        "buckets": {"six": snap.buckets(6), "daily": snap.buckets(24)},
        "platformActivity": channels, "feed": snap.feed(), "stats": stats,
        "retention": snap.retention(),
        "activation": snap.activation(obs), "applications": apps,
        "community": snap.community(obs), "work": work, "mail": snap.mail(obs),
        "issues": issues, "queue": queue, "queueSummary": F.summary(queue), "rota": rota,
        "register": reg, "release": I.release(snap, obs, now),
        "replyCoverage": F.coverage_report(snap.ids, obs.period.start, obs.period.end, now),
    }
    data["alerts"] = alerts(scope, data)
    return data, snap, obs


def alerts(scope, data):
    s, rota = data["queueSummary"], data["rota"]
    day = data["asOf"][:10]
    found = []
    if s["first_open"]:
        found.append({"key": f"queue:{day}:{s['first_open']}:{s['over24']}", "title": "First reply queue",
                      "text": f"{s['first_open']} post{'s' if s['first_open'] != 1 else ''} waiting · {s['over24']} over 24 hours", "a": "go:follow",
                      "icon": "Inbox", "color": "blue"})
    if rota["covered"] < rota["total"]:
        found.append({"key": f"rota:{day}:{rota['covered']}", "title": "Responder rota",
                      "text": f"{rota['total'] - rota['covered']} of the next {rota['total']} days need a primary and a different backup",
                      "a": "go:follow/rota", "icon": "CalendarDays", "color": "orange"})
    elif rota["agreed"] < rota["total"]:
        found.append({"key": f"rota-agreed:{day}:{rota['agreed']}", "title": "Responder rota",
                      "text": f"Planned for all {rota['total']} days; {rota['agreed']} agreed by both responders", "a": "go:follow/rota",
                      "icon": "CalendarDays", "color": "orange"})
    for issue in data["issues"]:
        if issue["level"] == "High":
            found.append({"key": f"issue:{issue['key']}:{day}:{issue['n']}", "title": issue["label"], "text": issue["detail"],
                          "a": f"issue:{issue['key']}", "icon": issue["icon"], "color": "purple" if issue["key"] == "guides" else "red"})
    read = set(AlertRead.objects.filter(workspace=scope.workspace, key__in=[a["key"] for a in found]).values_list("key", flat=True))
    for a in found:
        a["read"] = a["key"] in read
    return found


def mark_read(scope, keys):
    for key in keys[:20]:
        AlertRead.objects.get_or_create(workspace=scope.workspace, key=str(key)[:80])


# ---- CSV ------------------------------------------------------------------------------------------------------------

def cell(value):
    """Spreadsheet-safe: a value that a spreadsheet would read as a formula is prefixed with an apostrophe."""
    text = "" if value is None else str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        text = "'" + text
    return text


def csv_report(data):
    p, k = data["period"], {m["key"]: m for m in data["kpis"]}
    o = data["observed"]
    rows = [
        ["DigiNorth Behavioural Intelligence", "Overview", ""],
        ["Window (WAT)", f"{p['start_local']} – {p['end_local']}", "start inclusive, end exclusive"],
        ["Data as of", data["asOfLabel"], f"metric version {data['version']}"],
        ["Population", f"{len(data['eligible'])} eligible members", "active member workspace and membership; staff and test accounts excluded"],
        [],
        ["Measure", "Value", "Denominator"],
        ["Eligible members", len(data["eligible"]), ""],
        ["Active members", k["active"]["value"], f"{k['active']['den']} eligible"],
        ["Returning members", k["returning"]["value"] if k["returning"]["value"] is not None else "Needs another day", f"{k['returning']['den']} active"],
        ["Contributors", k["contributors"]["value"], f"{k['contributors']['den']} active"],
        ["Sessions", k["sessions"]["value"], f"{k['sessions']['den']} active"],
        ["Visible actions", sum(b["visible"] for b in data["buckets"]["daily"]), "posts, replies, cheers, meeting responses"],
        [],
        ["Friction points", f"current evidence since {o['start_local']} WAT", "priority"],
        *[[i["label"], i["detail"], i["level"]] for i in data["issues"]],
        [],
        ["Follow-ups", "current queue", ""],
        ["Open", data["queueSummary"]["open"], ""], ["Over 24 hours", data["queueSummary"]["over24"], ""],
        ["Unassigned", data["queueSummary"]["unassigned"], ""],
        ["Rota days covered", f"{data['rota']['covered']} / {data['rota']['total']}", f"{data['rota']['agreed']} agreed"],
        [],
        ["Experiments", "count", ""],
        *[[stage, sum(t["stage"] == key for t in data["register"]["tests"]), ""] for key, stage in (("planned", "Planned"), ("testing", "Testing"), ("reviewed", "Reviewed"))],
    ]
    out = io.StringIO()
    writer = csv.writer(out, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    for row in rows:
        writer.writerow([cell(v) for v in row])
    return "\ufeff" + out.getvalue()
