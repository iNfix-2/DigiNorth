"""Learn (members) and Learning (staff). Pages render from learning.services; nothing here sends email."""
from datetime import datetime
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from config.accounts.models import Role, RoleAssignment
from config.dashboard.layout import workspace_context
from config.operations.models import Track

from . import services as s
from .models import (HelpQuestion, LearningStep, Level, Mentorship, MentorshipEntry, MentorProfile, MentorshipRequest,
                     StepProgress)

LAGOS = ZoneInfo("Africa/Lagos")


def context_for(request, nav="Learn"):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    return {**context, "active_nav": nav, "operations_page": True}


def member_context(request):
    context = context_for(request)
    if context["workspace"].role != Role.MEMBER:
        raise PermissionDenied
    return context


def staff_context(request):
    context = context_for(request, "Learning")
    if not s.is_staff(context["workspace"]):
        raise PermissionDenied
    return context


def back(request, fallback):
    target = request.POST.get("next") or ""
    if target.startswith("/") and not target.startswith("//"):
        return redirect(target)
    return redirect(fallback)


def refused(request, error, fallback):
    messages.error(request, str(error))
    return back(request, fallback)


def track_from(value):
    try:
        return s.tracks().get(pk=int(value))
    except (TypeError, ValueError, Track.DoesNotExist):
        return None


# ---- Members -----------------------------------------------------------------------------------------------------------

@login_required
@never_cache
def learn(request):
    context = context_for(request)
    workspace = context["workspace"]
    if s.is_staff(workspace):
        return redirect("learning-staff")
    if workspace.role != Role.MEMBER:
        raise PermissionDenied
    found = s.state(workspace)
    return render(request, "member/pages/learn.html", {
        **context, **found, "heading": "Learn",
        "intro": "Your learning path, your mentor, and help when you're stuck.",
    })


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def plan(request):
    context = member_context(request)
    workspace = context["workspace"]
    current = s.state(workspace)["plan"]
    if request.method == "POST":
        track = track_from(request.POST.get("track"))
        level = request.POST.get("level")
        if track is None or level not in Level.values:
            messages.error(request, "Choose a track and where you're starting from.")
            return redirect("learn-plan")
        hours = request.POST.get("hours") or ""
        s.save_plan(workspace, track, level, request.POST.get("goal", ""), int(hours) if hours.isdigit() and 0 < int(hours) <= 60 else None)
        messages.success(request, f"Your plan is saved. Your path is {track.name}.")
        return redirect("learn")
    suggested = s.suggestion(workspace)
    counts = dict(LearningStep.objects.filter(status=LearningStep.Status.APPROVED).values_list("track").annotate(n=Count("pk")))
    options = list(s.tracks())
    for track in options:
        track.ready = counts.get(track.pk, 0)
    return render(request, "member/pages/learn_plan.html", {
        **context, "heading": "Your learning plan", "tracks": options, "levels": Level.choices,
        "chosen": {"track": current.track_id if current else (suggested["track"].pk if suggested["track"] else None),
                   "level": current.level if current else suggested["level"],
                   "goal": current.goal if current else suggested["goal"],
                   "hours": current.hours if current else suggested["hours"]},
        "from_application": current is None and bool(suggested["track"] or suggested["goal"]),
    })


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def step(request, pk):
    context = member_context(request)
    workspace = context["workspace"]
    item = get_object_or_404(LearningStep.objects.select_related("track"), pk=pk, status=LearningStep.Status.APPROVED)
    if request.method == "POST":
        op = request.POST.get("op")
        try:
            if op == "done" or op == "knew":
                s.finish_step(workspace, item, request.POST.get("note", ""), request.POST.get("link", ""), knew=op == "knew",
                              share=request.POST.get("share") == "1")
                messages.success(request, "Step finished. Well done." if op == "done" else "Marked as already known.")
                return redirect("learn")
            if op == "undo":
                s.undo_step(workspace, item)
                messages.success(request, "Marked as not done.")
                return redirect("learn-step", pk=item.pk)
            if op == "help":
                post = s.ask_help(workspace, request.POST.get("question", ""), step=item)
                messages.success(request, "Your question is in Community. You'll hear under the bell when someone replies.")
                return redirect(reverse("community-feed") + f"#post-{post.pk}")
        except s.Refused as error:
            return refused(request, error, reverse("learn-step", args=[item.pk]))
        raise Http404
    found = s.state(workspace)
    steps = s.path(item.track)
    position = next((index for index, row in enumerate(steps, 1) if row.pk == item.pk), None)
    return render(request, "member/pages/learn_step.html", {
        **context, "heading": item.title, "item": item, "progress": found["done"].get(item.pk) or
        StepProgress.objects.filter(member=workspace, step=item).first(),
        "position": position, "total": len(steps), "mentorship": found["mentorship"],
        "on_path": bool(found["plan"] and found["plan"].track_id == item.track_id),
    })


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def ask_mentor(request):
    context = member_context(request)
    workspace = context["workspace"]
    found = s.state(workspace)
    if request.method == "POST":
        if request.POST.get("op") == "withdraw":
            try:
                s.withdraw(workspace, get_object_or_404(MentorshipRequest, pk=request.POST.get("request"), learner=workspace))
            except s.Refused as error:
                return refused(request, error, reverse("learn"))
            messages.success(request, "Your request is withdrawn. You can ask again any time.")
            return redirect("learn")
        try:
            s.ask_for_mentor(workspace, goal=request.POST.get("goal", ""), track=track_from(request.POST.get("track")),
                             topic=request.POST.get("topic", ""), help=request.POST.getlist("help"),
                             when=request.POST.get("when", ""), mode=request.POST.get("mode") if request.POST.get("mode") in MentorshipRequest.Mode.values else MentorshipRequest.Mode.ONLINE)
        except s.Refused as error:
            return refused(request, error, reverse("learn-ask"))
        messages.success(request, "Your request is with the DigiNorth team. You'll see here, and under the bell, when a mentor is found.")
        return redirect("learn")
    if found["mentorship"] or found["pending"] or found["waiting"]:
        return redirect("learn")
    suggested = s.suggestion(workspace)
    plan_row = found["plan"]
    return render(request, "member/pages/learn_ask.html", {
        **context, "heading": "Ask for a mentor", "tracks": s.tracks(), "help_choices": s.HELP_CHOICES,
        "modes": MentorshipRequest.Mode.choices,
        "chosen_track": plan_row.track_id if plan_row else (suggested["track"].pk if suggested["track"] else None),
        "goal": plan_row.goal if plan_row and plan_row.goal else suggested["goal"],
        "mentors": MentorProfile.objects.filter(status=MentorProfile.Status.ACTIVE).count(),
    })


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def mentor(request):
    """A member's answer to an invitation to mentor, and later their mentor settings."""
    context = member_context(request)
    workspace = context["workspace"]
    profile = MentorProfile.objects.filter(member=workspace).prefetch_related("tracks").first()
    if request.method == "POST":
        op = request.POST.get("op")
        try:
            if op == "no":
                s.answer_invite(workspace, False)
                messages.success(request, "Thanks for letting us know. If that changes, tell the DigiNorth team.")
                return redirect("learn")
            if op in ("pause", "resume"):
                s.pause(workspace, op == "pause")
                messages.success(request, "You're paused: nobody new will be suggested to you." if op == "pause" else "Welcome back. You can be suggested again.")
                return redirect("learn-mentor")
            chosen = list(s.tracks().filter(pk__in=[value for value in request.POST.getlist("tracks") if value.isdigit()]))
            capacity = request.POST.get("capacity", "2")
            s.answer_invite(workspace, True, tracks=chosen, other_topics=request.POST.get("other_topics", ""),
                            about=request.POST.get("about", ""), capacity=int(capacity) if capacity.isdigit() else 2,
                            availability=request.POST.get("availability", ""))
        except s.Refused as error:
            return refused(request, error, reverse("learn-mentor"))
        messages.success(request, "Thank you. You're listed as a mentor. The DigiNorth team will ask you before matching anyone with you.")
        return redirect("learn")
    if profile is None:
        raise Http404
    return render(request, "member/pages/learn_mentor.html", {
        **context, "heading": "Mentoring on DigiNorth", "profile": profile, "tracks": s.tracks(),
        "chosen": {track.pk for track in profile.tracks.all()}, "open": s.load(workspace),
        "mentoring": s.open_mentorship(workspace, as_learner=False),
    })


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def help(request):
    context = member_context(request)
    workspace = context["workspace"]
    if request.method == "POST":
        try:
            post = s.ask_help(workspace, request.POST.get("question", ""))
        except s.Refused as error:
            return refused(request, error, reverse("learn-help"))
        messages.success(request, "Your question is in Community. You'll hear under the bell when someone replies.")
        return redirect(reverse("community-feed") + f"#post-{post.pk}")
    found = s.state(workspace)
    asked = (HelpQuestion.objects.filter(asked_by=workspace).select_related("post").annotate(
        replies=Count("post__comments", filter=Q(post__comments__hidden=None))).order_by("-created")[:5])
    return render(request, "member/pages/learn_help.html", {
        **context, "heading": "Ask for help", "plan": found["plan"], "mentorship": found["mentorship"], "asked": asked,
        "mentors": MentorProfile.objects.filter(status=MentorProfile.Status.ACTIVE, tracks=found["plan"].track).count() if found["plan"] else 0,
    })


# ---- The shared space (mentor, learner, and staff) ---------------------------------------------------------------------

def parse_moment(day, hour):
    try:
        moment = datetime.strptime(f"{day} {hour or '17:00'}", "%Y-%m-%d %H:%M").replace(tzinfo=LAGOS)
    except ValueError:
        return None
    return moment


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def mentorship(request, pk):
    context = context_for(request)
    workspace = context["workspace"]
    match = get_object_or_404(Mentorship.objects.select_related("mentor__identity__user", "learner__identity__user", "request__track"), pk=pk)
    if not s.can_see(workspace, match):
        raise Http404
    here = reverse("learn-mentorship", args=[match.pk])
    if request.method == "POST":
        op = request.POST.get("op")
        try:
            if op == "accept":
                s.answer_match(workspace, match, True)
                messages.success(request, f"Thank you. You're now {s.first_name(match.learner)}'s mentor.")
            elif op == "decline":
                s.answer_match(workspace, match, False, request.POST.get("reason", ""))
                messages.success(request, "Thanks for letting us know. The DigiNorth team will find someone else.")
                return redirect("learn")
            elif op == "write":
                kind = request.POST.get("kind")
                kind = kind if kind in (MentorshipEntry.Kind.NOTE, MentorshipEntry.Kind.QUESTION, MentorshipEntry.Kind.PLAN) else MentorshipEntry.Kind.NOTE
                entry = s.add_entry(workspace, match, kind, request.POST.get("body", ""))
                return redirect(here + f"#entry-{entry.pk}")
            elif op == "meeting":
                moment = parse_moment(request.POST.get("day", ""), request.POST.get("hour", ""))
                if moment is None:
                    raise s.Refused("Choose a day and time.")
                if moment < timezone.now():
                    raise s.Refused("Choose a time that hasn't passed.")
                s.set_meeting(workspace, match, moment, request.POST.get("where", ""))
                messages.success(request, "Saved. You'll both see it here.")
            elif op == "end":
                s.end(workspace, match, request.POST.get("reason", ""))
                messages.success(request, "The mentorship has ended. Thank you both.")
                return redirect("learn-mentorship", pk=match.pk)
            else:
                raise Http404
        except s.Refused as error:
            return refused(request, error, here)
        return redirect(here)
    is_member = workspace.role == Role.MEMBER
    role = "mentor" if workspace.pk == match.mentor_id else "learner" if workspace.pk == match.learner_id else "staff"
    if role == "learner" and match.status in (Mentorship.Status.PROPOSED, Mentorship.Status.DECLINED):
        return redirect("learn")          # learners never see who was asked, or who said no
    if role == "mentor" and match.status == Mentorship.Status.DECLINED:
        return redirect("learn")
    partner = s.other(match, workspace) if role != "staff" else None
    learner_state = s.state(match.learner) if role in ("mentor", "staff") else None
    found = {**context, "heading": "Mentorship", "match": match, "role": role, "partner": partner,
             "partner_name": s.name_of(partner) if partner else "", "mentor_name": s.name_of(match.mentor),
             "learner_name": s.name_of(match.learner), "entries": match.entries.select_related("author__identity__user", "step"),
             "can_write": s.can_write(workspace, match), "learner_state": learner_state,
             "kinds": [(MentorshipEntry.Kind.NOTE, "Note"), (MentorshipEntry.Kind.QUESTION, "Question"), (MentorshipEntry.Kind.PLAN, "Plan or goal")],
             "today": timezone.localdate(), "profile": MentorProfile.objects.filter(member=match.mentor).prefetch_related("tracks").first()}
    if not is_member:
        found["active_nav"] = "Learning"
        return render(request, "learning/mentorship.html", found)
    return render(request, "member/pages/learn_mentorship.html", found)


# ---- Staff -------------------------------------------------------------------------------------------------------------

TABS = (("requests", "Requests"), ("mentorships", "Mentorships"), ("mentors", "Mentors"), ("paths", "Learning paths"),
        ("questions", "Help questions"))


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def staff(request):
    context = staff_context(request)
    workspace = context["workspace"]
    show = request.GET.get("show") or request.POST.get("show") or "requests"
    if show not in dict(TABS):
        show = "requests"
    here = reverse("learning-staff") + f"?show={show}"
    if request.method == "POST":
        op = request.POST.get("op")
        try:
            if op == "propose":
                item = get_object_or_404(MentorshipRequest, pk=request.POST.get("request"))
                person = get_object_or_404(RoleAssignment, pk=request.POST.get("mentor"))
                match = s.propose(workspace, item, person, request.POST.get("note", ""))
                messages.success(request, f"{s.name_of(person)} is now mentoring {s.name_of(item.learner)}." if match.status == Mentorship.Status.ACTIVE
                                 else f"{s.name_of(person)} has been asked. You'll see their answer here.")
            elif op == "close":
                item = get_object_or_404(MentorshipRequest, pk=request.POST.get("request"), status=MentorshipRequest.Status.WAITING)
                s.close_request(workspace, item, request.POST.get("note", ""))
                messages.success(request, "Request closed. Nothing was sent to the member; tell them why yourself.")
            elif op == "note":
                item = get_object_or_404(MentorshipRequest, pk=request.POST.get("request"))
                item.staff_note = request.POST.get("note", "").strip()[:1000]
                item.save(update_fields=["staff_note", "updated"])
                messages.success(request, "Note saved. Only staff see it.")
            elif op == "invite":
                person = get_object_or_404(RoleAssignment, pk=request.POST.get("member"), role=Role.MEMBER, active=True)
                offer = next((row["offer"] for row in s.candidates() if row["workspace"].pk == person.pk), "")
                s.invite(workspace, person, offer)
                messages.success(request, f"{s.name_of(person)} has been asked under their bell. They're not a mentor until they say yes.")
            elif op in ("approve", "retire", "draft"):
                item = get_object_or_404(LearningStep, pk=request.POST.get("step"))
                item.status = {"approve": LearningStep.Status.APPROVED, "retire": LearningStep.Status.RETIRED, "draft": LearningStep.Status.DRAFT}[op]
                if op == "approve":
                    item.approved_by, item.approved = workspace, timezone.now()
                item.save()
                messages.success(request, {"approve": "Approved. Members on this track can see it now.",
                                           "retire": "Retired. Members no longer see it; anyone who finished it keeps that.",
                                           "draft": "Moved back to draft. Members no longer see it."}[op])
            elif op == "approve-track":
                track = track_from(request.POST.get("track"))
                rows = LearningStep.objects.filter(track=track, status=LearningStep.Status.DRAFT)
                count = rows.update(status=LearningStep.Status.APPROVED, approved_by=workspace, approved=timezone.now())
                messages.success(request, f"{count} step{'s' if count != 1 else ''} approved for {track.name if track else 'that track'}.")
            else:
                raise Http404
        except s.Refused as error:
            return refused(request, error, here)
        return back(request, here)
    found = {"figures": s.figures(), "tabs": [(key, label) for key, label in TABS], "show": show}
    if show == "requests":
        rows = list(MentorshipRequest.objects.filter(status=MentorshipRequest.Status.WAITING)
                    .select_related("learner__identity__user", "track", "handled_by__identity__user"))
        for row in rows:
            row.learner_name = s.name_of(row.learner)
            row.options = s.suggestions(row)
            row.asked = Mentorship.objects.filter(request=row, status=Mentorship.Status.PROPOSED).select_related("mentor__identity__user").first()
            row.declined = list(Mentorship.objects.filter(request=row, status=Mentorship.Status.DECLINED).select_related("mentor__identity__user"))
            for match in [row.asked, *row.declined]:
                if match:
                    match.mentor_name = s.name_of(match.mentor)
        found["rows"] = rows
    elif show == "mentorships":
        rows = list(Mentorship.objects.filter(status__in=(Mentorship.Status.ACTIVE, Mentorship.Status.ENDED))
                    .select_related("mentor__identity__user", "learner__identity__user", "request__track")
                    .annotate(talk=Count("entries", filter=~Q(entries__kind="system"))).order_by("status", "-started")[:100])
        from django.db.models import Max
        last = dict(MentorshipEntry.objects.filter(mentorship__in=rows).exclude(kind="system").values("mentorship")
                    .annotate(at=Max("created")).values_list("mentorship", "at"))
        for row in rows:
            row.mentor_name, row.learner_name, row.last = s.name_of(row.mentor), s.name_of(row.learner), last.get(row.pk)
        found["rows"] = rows
    elif show == "mentors":
        profiles = list(MentorProfile.objects.exclude(status=MentorProfile.Status.INVITED).select_related("member__identity__user")
                        .prefetch_related("tracks").order_by("status", "pk"))
        for row in profiles:
            row.name, row.open = s.name_of(row.member), s.load(row.member)
        found["profiles"] = profiles
        found["candidates"] = s.candidates()
    elif show == "paths":
        found["paths"] = [{"track": track, "steps": list(LearningStep.objects.filter(track=track).exclude(status=LearningStep.Status.RETIRED)
                                                         .order_by("position", "pk")),
                           "retired": LearningStep.objects.filter(track=track, status=LearningStep.Status.RETIRED).count()}
                          for track in s.tracks()]
    else:
        rows = list(HelpQuestion.objects.select_related("post", "asked_by__identity__user", "track")
                    .annotate(replies=Count("post__comments", filter=Q(post__comments__hidden=None))).order_by("-created")[:60])
        for row in rows:
            row.name = s.name_of(row.asked_by)
        found["rows"] = rows
    return render(request, "learning/staff.html", {
        **context, **found, "heading": "Learning and mentoring",
        "intro": "Members asking for mentors, who is mentoring whom, and the learning paths members follow.",
    })


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def step_edit(request, pk=None):
    context = staff_context(request)
    workspace = context["workspace"]
    item = get_object_or_404(LearningStep, pk=pk) if pk else None
    if request.method == "POST":
        track = track_from(request.POST.get("track"))
        title, url = request.POST.get("title", "").strip(), request.POST.get("url", "").strip()
        if not (track and title and url.startswith("https://")):
            messages.error(request, "A step needs a track, a title and a link that starts with https://.")
            return redirect(request.path)
        minutes = request.POST.get("minutes", "30")
        fields = {"track": track, "title": title[:160], "why": request.POST.get("why", "").strip()[:600],
                  "resource": request.POST.get("resource", "").strip()[:160] or title[:160], "url": url[:500],
                  "minutes": int(minutes) if minutes.isdigit() and 0 < int(minutes) <= 600 else 30,
                  "practice": request.POST.get("practice", "").strip()[:600]}
        position = request.POST.get("position", "")
        if item is None:
            last = LearningStep.objects.filter(track=track).order_by("-position").values_list("position", flat=True).first() or 0
            item = LearningStep(created_by=workspace, source="staff", position=int(position) if position.isdigit() else last + 1)
        elif position.isdigit():
            item.position = int(position)
        for key, value in fields.items():
            setattr(item, key, value)
        item.save()
        messages.success(request, "Step saved." + (" It's a draft: approve it on Learning paths when it's ready." if item.status == LearningStep.Status.DRAFT else ""))
        return redirect(reverse("learning-staff") + "?show=paths")
    return render(request, "learning/step_edit.html", {
        **context, "heading": "Edit step" if item else "New learning step", "item": item, "tracks": s.tracks(),
        "chosen": item.track_id if item else (int(request.GET["track"]) if request.GET.get("track", "").isdigit() else None),
    })
