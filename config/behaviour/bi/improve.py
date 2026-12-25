"""Improve: friction points, the research register, experiments and release impact.

Friction points are computed from current records each time (four detectors with stated thresholds). A detector with
nothing to report shows as Done and leaves the attention counts; its history stays in the register (Finding.issue).
The register and experiments are behaviour.Finding rows: kind=discovery for observations, hypotheses and results,
kind=experiment for experiments, kind=release for releases. Recording an outcome creates one linked Result, even on retry.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from ..models import Finding
from .constants import RELEASE1_LIVE
from .followups import Problem, done, record
from .period import local

ISSUE_KEYS = ("week1", "first_reply", "guides", "idea_step")
PRIORITY_COLOR = {"High": "red", "Medium": "orange", "Done": "teal"}


def _fmt_day(moment):
    return f"{local(moment).day} {local(moment):%B %Y}"


def friction(snap, observed, queue, work, apps):
    """The four investigations, each with its evidence, explanation, proposed change, measure, rule and people."""
    out = []
    # 1. Week 1 not started
    a, n = work["assigned"], work["not_started"]
    share = n / a if a else 0
    level = "Done" if not a or n == 0 else "High" if share >= .5 else "Medium" if share >= .2 else "Done"
    out.append({
        "key": "week1", "icon": "ClipboardList", "color": "orange", "label": "Week 1 tasks not started" if n else "Week 1 tasks started",
        "detail": f"{n} of {a} assigned tasks are untouched" if a else "No Week 1 tasks are assigned",
        "level": level, "n": n, "base": f"{n} of {a} tasks" if a else "No assignments",
        "fact": (f"{work['drafts_saved']} member{'s' if work['drafts_saved'] != 1 else ''} saved a first draft since tracking began. "
                 + (f"The deadline is {work['due']}, so an unstarted task is not late yet." if work["due"] else "No deadline is set.")),
        "why": "Three sections may feel too demanding on a phone. The deadline may also be too far away to prompt a start.",
        "fix": "Try a two-minute prompt on Home. Save it as part one of the existing task and make cohort sharing optional.",
        "metric": "Members starting Week 1 within 48 hours", "route": "work", "target": "Review Week 1",
        "rule": "High when half or more of the assigned tasks have no saved draft; Medium from a fifth; Done when none are waiting.",
        "people": next((s["members"] for s in work["states"] if s["key"] == "not_started"), []),
    })
    # 2. First posts awaiting replies
    waiting = [i for i in queue if i["kind"] == "first_reply" and not i["done"]]
    old = [i for i in waiting if i["hours"] >= 24]
    out.append({
        "key": "first_reply", "icon": "MessageCircle", "color": "red", "label": "Posts awaiting a first reply" if waiting else "First replies completed",
        "detail": (f"{len(waiting)} post{'s' if len(waiting) != 1 else ''} still need{'s' if len(waiting) == 1 else ''} a human response" if waiting
                   else "No member post is waiting for a reply"),
        "level": "High" if old else "Medium" if waiting else "Done", "n": len(waiting),
        "base": f"{len(old)} waiting 24 hours or more" if waiting else "Nothing waiting",
        "fact": (f"{len(waiting)} member posts from the last 14 days have no reply from anyone other than their author. "
                 f"{sum(i['first'] for i in waiting)} of them are the member's first post."),
        "why": "A specific reply from another person may encourage members to come back and continue their work.",
        "fix": "Assign a responder and a backup. Provide a useful next step, and check whether the author makes another contribution.",
        "metric": "First posts answered within 24 hours", "route": "follow", "target": "Open reply queue",
        "rule": "High when a post has waited 24 hours or more; Medium while any post waits; Done when every post has a reply.",
        "people": sorted({i["member"] for i in waiting}),
    })
    # 3. Automatic page guides, since Release 1 changed them (or the whole observed window before that)
    start = max(RELEASE1_LIVE, observed.period.start) if observed.period.end > RELEASE1_LIVE else observed.period.start
    g = observed.guides(start, observed.period.end)
    rate = g["per_session"]
    level = "Done" if rate is None or rate < .5 else "High" if rate >= 2 else "Medium" if rate >= 1 else "Done"
    out.append({
        "key": "guides", "icon": "Windows", "color": "purple", "label": "Repeated page pop-ups" if level != "Done" else "Page pop-ups under control",
        "detail": f"{g['automatic']} automatic openings across {g['sessions']} sessions", "level": level, "n": len(g["members"]),
        "base": f"{rate:g} openings per session" if rate is not None else "No sessions yet",
        "fact": (f"Since {local(start).day} {local(start):%b %H:%M} WAT. One member saw {g['max_member']} automatic openings. "
                 f"{g['never_again']} chose “Don’t show again”; {g['manual']} opened help themselves."),
        "why": "Repeated interruptions could make it harder for visitors to reach the first task.",
        "fix": "Remember the first dismissal per page and account across devices. Keep Help available on demand.",
        "metric": "Automatic guide openings per session", "route": "release", "target": "Compare releases",
        "rule": "High at two or more automatic openings per session; Medium from one; Done below one in two sessions.",
        "people": g["members"], "since": start.isoformat(), "automatic": g["automatic"], "sessions": g["sessions"],
        "sinceLabel": f"{local(start).day} {local(start):%b %H:%M}",
    })
    # 4. Idea step
    stages = apps["stages"]
    idea_n = stages[1]["n"]
    needs = [r for r in apps["rows"] if r["stage"] in ("questions", "no_pdf") and r["review"] == "review"]
    out.append({
        "key": "idea_step", "icon": "Funnel", "color": "blue", "label": "Idea step left unfinished" if idea_n else "No one stuck at the idea step",
        "detail": f"{idea_n} of {stages[0]['n']} unfinished applications reached this step",
        "level": "Medium" if needs else "Done", "n": idea_n,
        "base": f"{len(apps['questions'])} at questions · {stages[2]['n']} without a PDF",
        "fact": (f"{len(needs)} of them are not yet approved, so the form is how they are reviewed. The others are approved or members "
                 "and should not get a reminder. The PDF became optional and the step skippable on 24 Dec 2026."),
        "why": "Some applicants may need more time or a way to join before they have a proposal.",
        "fix": "Check approval and enrolment status first. Review the people who still need this form individually. Do not contact approved members.",
        "metric": "Applications sent after resuming", "route": "funnels/apply", "target": "Inspect applications",
        "rule": "Medium while someone who still needs the form is at the idea step; Done when nobody is.",
        "people": [], "applicants": [r["id"] for r in needs],
    })
    for item in out:
        item["history"] = list(Finding.objects.filter(issue=item["key"]).exclude(kind=Finding.Kind.EXPERIMENT).values_list("pk", flat=True))
    return out


# ---- Register and experiments --------------------------------------------------------------------------------------

def next_reference(prefix, width):
    rows = Finding.objects.filter(reference__startswith=prefix).values_list("reference", flat=True)
    numbers = [int(r[len(prefix):]) for r in rows if r[len(prefix):].isdigit()]
    return f"{prefix}{(max(numbers, default=0) + 1):0{width}d}"


def finding_json(f, people=None):
    return {"id": f.pk, "ref": f.reference, "kind": f.kind, "type": f.register_type().capitalize() if f.kind != Finding.Kind.RELEASE else "Release",
            "title": f.title, "body": f.observation, "evidence": f.evidence, "issue": f.issue, "status": f.status,
            "statusLabel": f.get_status_display(), "stage": f.stage(), "hypothesis": f.hypothesis, "change": f.intervention,
            "metric": f.success, "baseline": f.baseline, "population": f.population, "owner": f.owner_id, "results": f.results,
            "limitations": f.limitations, "scope": f.scope or {}, "author": f.created_by_id,
            "created": f.created.isoformat() if f.created else f.discovered.isoformat(),
            "createdLabel": f"{local(f.created).day} {local(f.created):%b %Y %H:%M}" if f.created else f"{f.discovered.day} {f.discovered:%b %Y}",
            "testStarts": f.test_starts.isoformat() if f.test_starts else None, "testEnds": f.test_ends.isoformat() if f.test_ends else None,
            "resultOf": f.result_of_id, "result": getattr(getattr(f, "result_entry", None), "pk", None) if f.kind == Finding.Kind.EXPERIMENT else None,
            "deployed": f.deployed.isoformat() if f.deployed else None, "release": f.release}


def register():
    rows = list(Finding.objects.select_related("result_of").order_by("pk"))
    return {"notes": [finding_json(f) for f in rows if f.kind == Finding.Kind.DISCOVERY],
            "tests": [finding_json(f) for f in rows if f.kind == Finding.Kind.EXPERIMENT],
            "releases": [finding_json(f) for f in rows if f.kind == Finding.Kind.RELEASE]}


def clean_issue(value):
    value = (value or "").strip()
    if value and value not in ISSUE_KEYS:
        raise Problem("Choose a friction point from the list, or none.", field="issue")
    return value


def owner_for(value):
    from .followups import allowed_people, person_for
    return person_for(value, allowed_people())


def save_note(scope, data, token, pk=None):
    actor = scope.workspace
    title = (data.get("title") or "").strip()[:160]
    body = (data.get("body") or "").strip()[:3000]
    if not title or not body:
        raise Problem("Give the finding a title and its evidence or next step.", field="title" if not title else "body")
    entry = data.get("type") if data.get("type") in Finding.Entry.values else Finding.Entry.OBSERVATION
    issue = clean_issue(data.get("issue"))
    if done(actor, token):
        return {"ok": True, "repeat": True}
    source = data.get("scope") if isinstance(data.get("scope"), dict) else {}
    source = {k: str(v)[:300] for k, v in source.items() if k in ("from", "page", "window", "asOf", "question", "selection", "member")}
    with transaction.atomic():
        if pk:
            f = Finding.objects.select_for_update().filter(pk=pk, kind=Finding.Kind.DISCOVERY).first()
            if f is None:
                raise Problem("This finding no longer exists.", 404)
            before = {"title": f.title, "entry": f.entry, "issue": f.issue}
            f.title, f.observation, f.entry, f.issue = title, body, entry, issue
            f.save()
            record(actor, "finding_edit", f.pk, before, {"title": title, "entry": entry, "issue": issue}, token=token)
        else:
            for _ in range(3):
                try:
                    with transaction.atomic():
                        f = Finding.objects.create(reference=next_reference("RR-", 3), kind=Finding.Kind.DISCOVERY, title=title, observation=body,
                                                   entry=entry, issue=issue, created_by=actor, created=timezone.now(),
                                                   scope=source | {"author": actor.pk})
                    break
                except IntegrityError:
                    continue
            record(actor, "finding_add", f.pk, None, {"ref": f.reference, "entry": entry, "issue": issue}, token=token)
    return {"ok": True, "id": f.pk, "ref": f.reference}


def save_test(scope, data, token, pk=None):
    actor = scope.workspace
    title = (data.get("name") or "").strip()[:160]
    if not title:
        raise Problem("Give the experiment a short name.", field="name")
    issue = clean_issue(data.get("issue"))
    hypothesis = (data.get("hyp") or "").strip()[:2000]
    change = (data.get("change") or "").strip()[:2000]
    metric = (data.get("metric") or "").strip()[:2000]
    if not hypothesis or not change or not metric:
        raise Problem("Fill in the hypothesis, the proposed change and the success measure.", field="hyp")
    owner = owner_for(data.get("owner"))
    population = (data.get("population") or "").strip()[:300]
    limitations = (data.get("limitations") or "").strip()[:2000]
    source_finding = data.get("finding")
    if done(actor, token):
        return {"ok": True, "repeat": True}
    with transaction.atomic():
        if pk:
            f = Finding.objects.select_for_update().filter(pk=pk, kind=Finding.Kind.EXPERIMENT).first()
            if f is None:
                raise Problem("This experiment no longer exists.", 404)
            before = {"title": f.title, "issue": f.issue, "owner": f.owner_id}
            f.title, f.issue, f.hypothesis, f.intervention, f.success, f.owner = title, issue, hypothesis, change, metric, owner
            f.population, f.limitations = population or f.population, limitations or f.limitations
            f.save()
            record(actor, "experiment_edit", f.pk, before, {"title": title, "issue": issue, "owner": owner.pk if owner else None}, token=token)
        else:
            extra = {}
            if source_finding and str(source_finding).isdigit() and Finding.objects.filter(pk=int(source_finding), kind=Finding.Kind.DISCOVERY).exists():
                extra["finding"] = int(source_finding)
            for _ in range(3):
                try:
                    with transaction.atomic():
                        f = Finding.objects.create(reference=next_reference("EXP-", 2), kind=Finding.Kind.EXPERIMENT, title=title, issue=issue,
                                                   observation=hypothesis, hypothesis=hypothesis, intervention=change, success=metric, owner=owner,
                                                   population=population, limitations=limitations, baseline=(data.get("baseline") or "")[:2000],
                                                   status=Finding.Status.PLANNED, created_by=actor, created=timezone.now(), scope=extra)
                    break
                except IntegrityError:
                    continue
            record(actor, "experiment_add", f.pk, None, {"ref": f.reference, "issue": issue}, token=token)
    return {"ok": True, "id": f.pk, "ref": f.reference}


def start_test(scope, pk, token):
    actor = scope.workspace
    if done(actor, token):
        return {"ok": True, "repeat": True}
    with transaction.atomic():
        f = Finding.objects.select_for_update().filter(pk=pk, kind=Finding.Kind.EXPERIMENT).first()
        if f is None:
            raise Problem("This experiment no longer exists.", 404)
        if f.stage() != "planned":
            return {"ok": True, "repeat": True}
        f.status, f.test_starts = Finding.Status.LIVE, timezone.now()
        f.save()
        record(actor, "experiment_start", f.pk, {"status": "planned"}, {"status": "live"}, token=token)
    return {"ok": True}


def record_outcome(scope, pk, data, token):
    actor = scope.workspace
    result = (data.get("result") or "").strip()[:3000]
    if not result:
        raise Problem("Say what happened and what remains uncertain.", field="result")
    limitations = (data.get("limitations") or "").strip()[:2000]
    with transaction.atomic():
        f = Finding.objects.select_for_update().filter(pk=pk, kind=Finding.Kind.EXPERIMENT).first()
        if f is None:
            raise Problem("This experiment no longer exists.", 404)
        existing = Finding.objects.filter(result_of=f).first()
        if existing:
            return {"ok": True, "repeat": True, "id": existing.pk, "ref": existing.reference}
        if done(actor, token):
            return {"ok": True, "repeat": True}
        f.status, f.results, f.test_ends = Finding.Status.DONE, result, timezone.now()
        f.limitations = limitations or f.limitations
        f.test_starts = f.test_starts or f.test_ends
        f.save()
        for _ in range(3):
            try:
                with transaction.atomic():
                    note = Finding.objects.create(reference=next_reference("RR-", 3), kind=Finding.Kind.DISCOVERY, entry=Finding.Entry.RESULT,
                                                  title=f.title, observation=result, limitations=limitations, issue=f.issue, result_of=f,
                                                  created_by=actor, created=timezone.now(),
                                                  scope={"from": f.reference, "window": f"{f.test_starts.isoformat()} – {f.test_ends.isoformat()}"})
                break
            except IntegrityError:
                existing = Finding.objects.filter(result_of=f).first()
                if existing:
                    return {"ok": True, "repeat": True, "id": existing.pk, "ref": existing.reference}
        record(actor, "experiment_result", f.pk, {"status": "live"}, {"status": "done", "result": note.pk}, token=token)
    return {"ok": True, "id": note.pk, "ref": note.reference}


# ---- Release impact ---------------------------------------------------------------------------------------------------

def release(scope_snapshot, observed, now):
    """Release 1: an equally long window before and after it went live. Measures show Pending until the after window has
    fully passed. Nothing is invented: a value is computed from records or it is shown as pending or not measured."""
    from config.engage.models import Contribution
    from config.operations.models import Task
    from . import followups as F
    tracked = observed.period.tracked_from
    live = RELEASE1_LIVE
    rel = Finding.objects.filter(kind=Finding.Kind.RELEASE).order_by("pk").first()
    if not tracked or now < live:
        return {"state": "unreleased", "record": finding_json(rel) if rel else None, "measures": [], "schedule": []}
    before = (tracked, live)
    length = live - tracked
    after = (live, live + length)
    mature = now >= after[1]
    ids = observed.ids

    def guides(a, b):
        g = observed.guides(a, b)
        return g["per_session"], g

    gb, gbd = guides(*before)
    ga, gad = guides(after[0], min(after[1], now))
    rb = F.coverage_report(ids, before[0], before[1], now)
    ra = F.coverage_report(ids, after[0], min(after[1], now), now)
    tasks = list(Task.objects.filter(assignee_id__in=ids, demo=False, title__istartswith="week 1").values_list("pk", "assignee_id", "assigned"))
    firsts = dict(Contribution.objects.filter(kind="draft", workspace_id__in=ids).order_by("at").values_list("workspace_id", "at"))
    started_before = sum(1 for _pk, a, _at in tasks if a in firsts and firsts[a] < live)
    started_after = sum(1 for _pk, a, _at in tasks if a in firsts and live <= firsts[a] < after[1])

    def fmt_rate(n, d):
        return f"{n} of {d}" if d else "Not measured"

    measures = [
        {"key": "guides", "label": "Automatic guides per session", "detail": "Fewer interruptions", "link": "issue:guides",
         "before": f"{gb:g}" if gb is not None else "Not measured", "after": (f"{ga:g}" if ga is not None else "Not measured") if mature else "Pending",
         "beforeDetail": f"{gbd['automatic']} openings · {gbd['sessions']} sessions"},
        {"key": "replies", "label": "First replies within 24 hours", "detail": "First posts with a full 24-hour window", "link": "issue:first_reply",
         "before": fmt_rate(rb["within"], rb["mature"]), "after": fmt_rate(ra["within"], ra["mature"]) if mature else "Pending"},
        {"key": "week1", "label": "Week 1 tasks started", "detail": "First draft saved in the window", "link": "issue:week1",
         "before": f"{started_before} of {len(tasks)}", "after": f"{started_after} of {len(tasks) - started_before}" if mature else "Pending"},
        {"key": "retention", "label": "7-day retention", "detail": "Day-seven return, complete weeks only", "link": "go:retention",
         "before": "Too early", "after": "Pending"},
    ]
    schedule = []
    for label, delta, text in (("24 hours", timedelta(hours=24), "Check errors and duplicate submissions"),
                               ("72 hours", timedelta(hours=72), "Review replies and first contributions"),
                               ("7 days", timedelta(days=7), "Check return visits for eligible members"),
                               ("14 days", timedelta(days=14), "Compare matching observation windows")):
        due = live + delta
        schedule.append({"label": label, "text": text, "due": f"{local(due).day} {local(due):%b %H:%M}", "ready": now >= due})
    return {"state": "measured" if mature else "immature", "record": finding_json(rel) if rel else None,
            "live": local(live).isoformat(), "liveLabel": f"{local(live).day} {local(live):%b %Y %H:%M} WAT",
            "before": {"from": f"{local(before[0]).day} {local(before[0]):%b %H:%M}", "to": f"{local(before[1]).day} {local(before[1]):%b %H:%M}"},
            "after": {"from": f"{local(after[0]).day} {local(after[0]):%b %H:%M}", "to": f"{local(after[1]).day} {local(after[1]):%b %H:%M}"},
            "readyLabel": f"{local(after[1]).day} {local(after[1]):%b %H:%M} WAT", "hours": round(length.total_seconds() / 3600, 1),
            "measures": measures, "schedule": schedule, "version": "BI-1",
            "recordStale": bool(rel and rel.status == Finding.Status.READY)}
