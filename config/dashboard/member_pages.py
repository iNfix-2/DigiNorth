"""Member pages in the approved member design that sit on the shared module URLs (/work/, /meetings/, /programs/).

Each view reads the same records as the shared page and renders the member template. Management, ambassadors and the
other roles keep the shared pages. Nothing here writes."""
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from config.engage.drafts import WRITABLE, first_unfinished, form_for, light_week1, one_name, progress, steps_of
from config.engage.models import Answer, Draft
from config.operations import models as m

from .member_home import draft_url, due_label, progress_card, week_label, work_name

WEEK1_SUMMARY = ("Choose a community problem and explain who it affects. Add what you can offer, ask for feedback and decide "
                 "what you’ll try next.")
# The lighter Week 1 (switch week1_light) asks for less, so the card says so.
WEEK1_LIGHT_SUMMARY = "Three short parts: a problem you’ve noticed, what you bring, and one next step."


def week1_why(task, started):
    """Why start Week 1 now, for a member who hasn't: it was given weeks before the programme begins, and 'Week 1'
    alone read as 'not yet'. Empty once they've started or for other work."""
    if started or form_for(task) != "week1" or task.status not in WRITABLE or task.status == m.Task.Status.REVISION:
        return ""
    cohort = task.cohort if task.cohort_id else None
    programme = cohort.version.program.name if cohort else ""
    starts = cohort.starts if cohort and cohort.starts > timezone.localdate() else None
    head = (f"The first-week task for {programme}" if programme else "Your first task")
    if starts:
        head += f", planned to start on {starts:%a} {starts.day} {starts:%b}"
    return head + ". You can start now: one sentence about a problem you’ve noticed is enough for part 1."

CLOSED = (m.Task.Status.CANCELLED, m.Task.Status.ARCHIVED, m.Task.Status.DRAFT)


def first_text(*texts):
    for text in texts:
        line = next((part.strip() for part in (text or "").splitlines() if part.strip()), "")
        if line:
            return line if len(line) <= 220 else line[:219].rstrip() + "…"
    return ""


def work_card(task, workspace):
    draft = Draft.objects.filter(task=task, author=workspace).first()
    done, total = progress(draft) if draft else (0, 3 if form_for(task) == "week1" else 1)
    started = bool(draft and any(str(value).strip() for value in (draft.data or {}).values() if not isinstance(value, bool)))
    preview = reverse("work-draft-preview", args=[task.pk])
    if task.report:
        tag, tone, action, url = "To do", "gray", "Open", draft_url(task)
    elif task.status == m.Task.Status.REVISION:
        from config.engage.drafts import kind_review
        tag, tone, action, url = (("One change to make", "gold", "Make the change", draft_url(task) + "?step=0#feedback") if kind_review()
                                  else ("Changes requested", "gold", "Make the changes", draft_url(task) + "?step=0#feedback"))
    elif task.status in WRITABLE and done == total and started:
        tag, tone, action, url = "Ready to submit", "good", "Review my work", preview
    elif task.status in WRITABLE:
        step = first_unfinished(draft) if draft else 0
        tag, tone = ("Draft", "gold") if started else ("Not started", "gray")
        action = "Continue my draft" if started else "Start part 1" if form_for(task) == "week1" else "Start my draft"
        url = draft_url(task) + f"?step={step}"
    elif task.status == m.Task.Status.REVIEW:
        tag, tone, action, url = "Under review", "", "See my submission", preview
    elif task.status == m.Task.Status.SUBMITTED:
        tag, tone, action, url = "Submitted", "", "See my submission", preview
    else:
        tag, tone, action, url = "Approved", "good", "See my submission", preview
    # The Week 1 tasks' own description still lists the longer form's parts (feedback received, a question for the group),
    # so with the lighter form on the card says what's really asked. The task record is unchanged.
    light = form_for(task) == "week1" and light_week1()
    summary = WEEK1_LIGHT_SUMMARY if light else first_text(task.description, task.instructions) or (
        WEEK1_SUMMARY if form_for(task) == "week1" else "")
    # Switch week1_names: the card counts parts written and names the next one, as the writing page's tabs do (no bar).
    parts = ""
    if form_for(task) == "week1" and one_name():
        parts = f"{done} of {total} part{'s' if total != 1 else ''} written"
        if draft and task.status in WRITABLE and done < total:
            parts += f" · Next: {steps_of(draft)[first_unfinished(draft)]['name']}"
    return {"task": task, "name": work_name(task), "week": week_label(task), "tag": tag, "tone": tone, "action": action, "url": url,
            "summary": summary, "why": week1_why(task, started), "parts": parts,
            "percent": 100 * done // total if total else 0, "due": due_label(task.due) if task.due else "",
            "instructions": bool((task.instructions or task.description).strip())}


def work(request, context):
    workspace = context["workspace"]
    tasks = list(m.Task.objects.filter(assignee=workspace, demo=workspace.identity.development_only).exclude(status__in=CLOSED)
                 .select_related("cohort__version__program", "reviewer__identity__user").order_by("due", "pk"))
    current = [work_card(task, workspace) for task in tasks if task.status != m.Task.Status.APPROVED]
    finished = [work_card(task, workspace) for task in tasks if task.status == m.Task.Status.APPROVED]
    lead = (current or finished or [None])[0]
    if lead and lead["task"].cohort_id:
        intro = " · ".join(part for part in (lead["task"].cohort.title, lead["week"]) if part)
    else:
        intro = "Your tasks, what is due and the work you have handed in."
    answered = Answer.objects.filter(member=workspace).count()
    from config.operations.screens import nothing_yet
    empty_text, empty_link, empty_why = nothing_yet(workspace, "task")
    return render(request, "member/pages/work.html", {
        **context, "heading": "My work", "active_nav": "Work", "intro": intro, "current": current, "finished": finished,
        "work": progress_card(workspace), "answered": answered,
        "empty": {"text": empty_text, "why": empty_why, "label": empty_link[0] if empty_link else "", "url": empty_link[1] if empty_link else ""},
    })


PAGES = {"work": work}


# ---- Meetings ----------------------------------------------------------------------------------------------------------

NOT_LOADED = object()


def meeting_view(workspace, meeting, reply=NOT_LOADED, full=True):
    """One meeting as the member design shows it: the day in words, the time in WAT, the place and the member's reply.

    A list passes each reply in (one query for all of them) and full=False, as only the open meeting shows its decisions
    and follow-up tasks."""
    import uuid
    from zoneinfo import ZoneInfo

    from config.operations import policies as p
    try:
        zone = ZoneInfo(meeting.timezone_name or "Africa/Lagos")
    except Exception:
        zone = ZoneInfo("Africa/Lagos")
    start, end = meeting.starts.astimezone(zone), meeting.ends.astimezone(zone)
    same_half = (start.hour < 12) == (end.hour < 12) and start.date() == end.date()
    begin = f"{start.hour % 12 or 12}:{start:%M}" + ("" if same_half else f" {'am' if start.hour < 12 else 'pm'}")
    finish = f"{end.hour % 12 or 12}:{end:%M} {'am' if end.hour < 12 else 'pm'}"
    if reply is NOT_LOADED:
        reply = m.Registration.objects.filter(meeting=meeting, participant=workspace).select_related("attendance").first()
    answered = bool(reply and reply.response != m.Registration.Response.PENDING)
    place = meeting.location.strip()
    if meeting.format == m.Meeting.Format.VIRTUAL:
        where = "Online. The link is shared before the meeting." if not meeting.online_url else "Online"
    elif meeting.format == m.Meeting.Format.HYBRID:
        where = (place + ". " if place else "") + ("The online link will be available before the meeting." if not meeting.online_url else "You can also join online.")
    else:
        where = place
    return {"meeting": meeting, "day": f"{start:%A}, {start.day} {start:%B %Y}", "time": f"{begin} – {finish}",
            "short": f"{start:%a}, {begin} – {finish} {start.tzname()}", "month": f"{start:%b}".upper(), "date": f"{start:%d}",
            "format": meeting.get_format_display(), "where": where,
            "place": " · ".join(part for part in (place, "Hybrid" if meeting.format == m.Meeting.Format.HYBRID else "") if part) or "Online",
            "reply": reply, "answered": answered, "going": bool(reply and reply.response == m.Registration.Response.ACCEPTED),
            "response": {"accepted": "You’re going", "tentative": "Maybe", "declined": "Not going"}.get(reply.response, "") if answered else "", "token": uuid.uuid4(),
            "past": meeting.ends < timezone.now(),
            "choices": [(value, {"accepted": "I'm going", "tentative": "Maybe", "declined": "Unable to attend"}[value])
                        for value in ("accepted", "tentative", "declined")],
            "can_manage": p.can_coordinate(workspace, meeting), "cancelled": meeting.cancelled,
            "decisions": list(meeting.decisions.filter(published=True).order_by("created")) if full else [],
            "tasks": list(p.records(workspace, "task").filter(meeting=meeting).order_by("due", "pk")) if full else [],
            "attended": {True: "You were marked present", False: "You were marked absent"}.get(
                getattr(getattr(reply, "attendance", None), "present", None), "") if reply else ""}


def meetings(request, context, meeting=None):
    from config.operations import policies as p
    workspace = context["workspace"]
    rows = p.records(workspace, "meeting").filter(cancelled=False)
    upcoming = list(rows.filter(ends__gte=timezone.now()).order_by("starts")[:6])
    focus = meeting or (upcoming[0] if upcoming else None)
    others = [row for row in upcoming if not focus or row.pk != focus.pk][:4]
    replies = {reply.meeting_id: reply for reply in m.Registration.objects.filter(meeting__in=others, participant=workspace)
               .select_related("attendance")}
    past = list(rows.filter(ends__lt=timezone.now()).order_by("-starts")[:5])
    return render(request, "member/pages/meetings.html", {
        **context, "heading": "Meetings", "active_nav": "Meetings", "intro": "All times in West Africa Time.",
        "focus": meeting_view(workspace, focus) if focus else None,
        "others": [meeting_view(workspace, row, replies.get(row.pk), full=False) for row in others],
        "past": past,
    })


# ---- Programs ----------------------------------------------------------------------------------------------------------

def programs(request, context):
    from config.engage.drafts import progress as draft_progress
    from .member_home import coming_up
    workspace = context["workspace"]
    enrolled = []
    for row in (m.Enrollment.objects.filter(member__identity=workspace.identity, cohort__demo=workspace.identity.development_only)
                .select_related("cohort__version__program", "track").order_by("-created")):
        cohort = row.cohort
        items = []
        for task in m.Task.objects.filter(assignee=workspace, cohort=cohort).exclude(status__in=CLOSED).order_by("due", "pk"):
            card = work_card(task, workspace)
            items.append({"icon": "square-pen", "title": " · ".join(part for part in (card["week"], card["name"]) if part),
                          "note": card["tag"], "url": card["url"]})
        for meeting in coming_up(workspace, limit=2):
            items.append({"icon": "calendar-days", "title": meeting["meeting"].title, "note": meeting["response"] or "Awaiting your reply",
                          "url": meeting["url"]})
        phases = list(m.Phase.objects.filter(version=cohort.version).order_by("position"))
        started = set(row.phases.values_list("phase_id", flat=True))
        for phase in phases:
            if phase.pk not in started:
                items.append({"icon": "clock-3", "title": phase.name, "note": "Not open yet", "url": ""})
        enrolled.append({"enrollment": row, "program": cohort.version.program.name, "cohort": cohort,
                         "dates": f"{cohort.starts.day} {cohort.starts:%b} – {cohort.ends.day} {cohort.ends:%b %Y}",
                         "done": bool(row.completed), "items": items[:6]})
    return render(request, "member/pages/programs.html", {
        **context, "heading": "My programs", "active_nav": "Programs", "intro": "", "enrolled": enrolled, "work": progress_card(workspace),
    })


PAGES = {"work": work, "meetings": meetings, "programs": programs}


# ---- Welcome: what to do first and interests (screen 08) ---------------------------------------------------------------

INTERESTS = ("Product design", "Software development", "Hardware", "Community research", "Writing")
GOALS = (("learn", "Learn a skill"), ("help", "Help a project"), ("idea", "Explore my idea"))


def welcome(request):
    """Ask what the member wants to do first and what they're interested in. The interests are saved on their profile (the
    same field Projects uses to recommend teams); the goal only decides where they go next, so nothing new is stored."""
    from django.contrib import messages
    from django.core.exceptions import PermissionDenied
    from django.shortcuts import redirect

    from config.accounts.member_links import member_destination
    from config.accounts.models import Role
    from config.people.models import Profile

    from .layout import workspace_context
    context = workspace_context(request)
    if context is None or context["workspace"].role != Role.MEMBER:
        raise PermissionDenied
    workspace = context["workspace"]
    profile, _ = Profile.objects.get_or_create(identity=workspace.identity)
    mine = [word.strip() for word in (profile.interests or "").replace(";", ",").split(",") if word.strip()]
    if request.method == "POST":
        chosen = [name for name in INTERESTS if name in request.POST.getlist("interest")]
        if request.POST.get("op") != "skip":
            others = [word for word in mine if word.lower() not in {name.lower() for name in INTERESTS}]
            profile.interests = ", ".join(chosen + others)[:300]
            profile.save(update_fields=["interests", "updated"])
            messages.success(request, "Saved. We'll use your interests to suggest projects and people.")
        goal = request.POST.get("goal", "")
        target = member_destination(request.POST.get("next", ""))
        if not target:
            target = {"learn": reverse("operations:index", args=["work"]), "help": reverse("open-projects") + "?tab=for-you",
                      "idea": reverse("operations:index", args=["innovation"])}.get(goal, reverse("dashboard"))
        return redirect(target)
    known = {word.lower() for word in mine}
    first = request.user.first_name.strip()
    return render(request, "member/pages/welcome.html", {
        **context, "heading": (f"Welcome, {first}!" if first else "Welcome!") if not mine else "Your interests", "active_nav": "Settings",
        "intro": "What would you like to do first?", "goals": GOALS,
        "interests": [(name, name.lower() in known) for name in INTERESTS],
        "next": member_destination(request.GET.get("next", "")),
    })


def member_workspace(request):
    from django.core.exceptions import PermissionDenied
    from config.accounts.models import Role
    from .layout import workspace_context
    context = workspace_context(request)
    if context is None or context["workspace"].role != Role.MEMBER:
        raise PermissionDenied
    return context["workspace"]


def hello_skip(request):
    """Easy start: Not now on the hello card. Remembered, so Home moves on to the next step."""
    from django.shortcuts import redirect
    from config.behaviour.record import once
    workspace = member_workspace(request)
    once("hello_skipped", workspace, key=f"hello_skip:{workspace.pk}")
    return redirect("dashboard")


SKILL_NONE, SKILL_NONE_SAVED = "Nothing yet, I'm here to learn", "Eager to learn"


def answer_about(workspace, key, skip, picked):
    """Save one About you answer on the member's profile, or remember that they skipped it. Shared by the website and
    the phone app. Returns None when done, or the message to show when nothing could be saved."""
    from config.behaviour.record import once
    from config.people.models import Profile
    from .member_home import about_questions, words_of
    row = {item["key"]: item for item in about_questions()}.get(key or "")
    if row is None:
        return "That question isn't asked any more."
    if skip:
        once("about_skipped", workspace, key=f"about_skip:{workspace.pk}:{row['key']}", detail=row["key"])
        return None
    picked = set(picked)
    chosen = [option for option in row["options"] if option in picked]
    if not chosen:
        return "Tap an answer first, or press Skip."
    if not row["many"]:
        chosen = chosen[:1]
    if row["key"] == "skills":
        chosen = [option for option in chosen if option != SKILL_NONE] or [SKILL_NONE_SAVED]
    profile, _ = Profile.objects.get_or_create(identity=workspace.identity)
    if row["key"] == "interests":
        listed = {option.lower() for option in row["options"]}
        chosen += [word for word in words_of(profile.interests) if word.lower() not in listed]
    top = Profile._meta.get_field(row["field"]).max_length
    setattr(profile, row["field"], ", ".join(chosen)[:top])
    profile.save(update_fields=[row["field"], "updated"])
    once("about_answered", workspace, key=f"about_answer:{workspace.pk}:{row['key']}", detail=row["key"])
    return None


def about_you(request):
    """Easy start: save one About you answer on the member's profile, or remember that they skipped it."""
    from django.contrib import messages
    from django.shortcuts import redirect
    from .member_home import about_questions
    workspace = member_workspace(request)
    if request.POST.get("key", "") not in {item["key"] for item in about_questions()}:
        return redirect("dashboard")
    skip = request.POST.get("op") == "skip"
    problem = answer_about(workspace, request.POST.get("key", ""), skip, request.POST.getlist("choice"))
    if problem:
        messages.error(request, problem)
    elif not skip:
        messages.success(request, "Saved. Thank you.")
    return redirect("dashboard")
