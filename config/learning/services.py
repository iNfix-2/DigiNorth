"""What learning and mentoring do: plans, steps, requests, matches and the shared space. Views call these; tests too.

Notices use keys that start with "engage:learn:", so they show under the bell and the personal alert emails pick
them up (engage.alerts): never between 21:00 and 07:00 Lagos time, at most one email per 30 minutes. Nothing here
sends an email by itself.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, Max, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import salted_hmac

from config.accounts.models import Role, RoleAssignment
from config.engage.community import POSTS_PER_HOUR, tell
from config.engage.participation import record
from config.operations.models import Track

from .models import (HelpQuestion, LearningPlan, LearningStep, Level, Mentorship, MentorshipEntry, MentorProfile,
                     MentorshipRequest, StepProgress)

HELP_CHOICES = ("Plan what to learn", "Explain things I'm stuck on", "Review my work", "Stay on track",
                "Career and study advice")

# Application topics → the track that covers them (by a word in the track's name).
TOPIC_TRACKS = {
    "Web development": "Software", "Software engineering": "Software", "Mobile development": "Software",
    "Cybersecurity": "Cybersecurity", "Robotics and embedded systems": "Robotics", "Electronics and hardware": "Robotics",
    "AI and machine learning": "Intelligence", "Data science and analytics": "Intelligence",
    "UI/UX design": "Design", "Graphic design": "Design", "Digital media": "Design", "Product management": "Design",
    "Cloud computing": "Cloud", "DevOps": "Cloud",
}
LEVELS = {"Complete beginner": Level.BEGINNER, "Beginner with exposure": Level.EXPOSURE, "Intermediate": Level.INTERMEDIATE,
          "Advanced": Level.INTERMEDIATE}
HELP_TO_TELL = 8            # mentors told about one Community question, at most
# Shared by all of one person's mentorships. High enough for a lively chat, low enough to stop a runaway client.
ENTRIES_PER_HOUR = 200
OPEN = (Mentorship.Status.PROPOSED, Mentorship.Status.ACTIVE)


class Refused(Exception):
    """An action that can't happen, with the reason to show the person."""


# ---- Who and what ------------------------------------------------------------------------------------------------------

def tracks():
    """The tracks of the programme now running. Falls back to every track if none is marked active."""
    rows = Track.objects.filter(version__active=True, version__demo=False).order_by("name")
    return rows if rows.exists() else Track.objects.order_by("name")


def name_of(workspace):
    if workspace is None:
        return "DigiNorth"
    user = workspace.identity.user
    full = user.get_full_name().strip()
    if workspace.role == Role.MANAGEMENT:
        return f"{full or 'DigiNorth team'} (DigiNorth team)" if full else "DigiNorth team"
    return full or "A member"


def first_name(workspace):
    return (workspace.identity.user.first_name or "").strip() or name_of(workspace).split(" ")[0]


def is_staff(workspace):
    from config.behaviour.bi.scope import can_use
    return can_use(workspace)


def staff():
    """Management workspaces for the whole ecosystem: who reads requests and can mentor."""
    rows = (RoleAssignment.objects.filter(active=True, role=Role.MANAGEMENT, scope="ecosystem", identity__development_only=False,
                                          identity__user__is_active=True).select_related("identity__user"))
    return list(rows)


def application_for(workspace):
    from config.people.models import PortalApplication
    return (PortalApplication.objects.filter(member__identity=workspace.identity).select_related("skills", "commitment")
            .order_by("-pk").first())


def _part(application, name):
    try:
        return getattr(application, name)
    except Exception:          # a missing one-to-one row
        return None


def suggestion(workspace):
    """A starting plan from the member's application, for them to confirm or change. Never saved by itself."""
    found = {"track": None, "level": Level.BEGINNER, "goal": "", "hours": None, "topics": []}
    application = application_for(workspace)
    if application is None:
        return found
    skills, commitment = _part(application, "skills"), _part(application, "commitment")
    if skills:
        found["topics"] = list(skills.topics or [])
        found["level"] = LEVELS.get(skills.level, Level.BEGINNER)
        found["goal"] = (skills.six_months or "").strip()[:300]
        options = list(tracks())
        for topic in found["topics"]:
            word = TOPIC_TRACKS.get(topic)
            match = next((track for track in options if word and word.lower() in track.name.lower()), None)
            if match:
                found["track"] = match
                break
    if commitment and commitment.hours:
        found["hours"] = commitment.hours
    return found


def mentor_offer(application):
    """What someone wrote when they ticked "Mentor others", or "" if they didn't."""
    commitment = _part(application, "commitment")
    if not commitment or not commitment.participation:
        return ""
    return str(commitment.participation.get("Mentor others") or "").strip()


def candidates():
    """Members whose application offered to mentor, with what they wrote and whether they've been asked yet."""
    from config.people.models import PortalApplication
    from config.behaviour.populations import members
    people = {workspace.identity_id: workspace for workspace in members()}
    found = []
    for application in (PortalApplication.objects.filter(member__identity_id__in=people.keys())
                        .select_related("commitment", "member").order_by("pk")):
        offer = mentor_offer(application)
        if not offer and "Mentor others" not in (application.interests or []):
            continue
        workspace = people[application.member.identity_id]
        profile = MentorProfile.objects.filter(member=workspace).first()
        found.append({"workspace": workspace, "name": name_of(workspace), "offer": offer, "profile": profile,
                      "field": application.field, "status": application.current_status})
    return found


# ---- The path ----------------------------------------------------------------------------------------------------------

def path(track):
    return list(LearningStep.objects.filter(track=track, status=LearningStep.Status.APPROVED).order_by("position", "pk"))


def open_mentorship(workspace, as_learner=True):
    rows = Mentorship.objects.filter(status__in=OPEN).select_related("mentor__identity__user", "learner__identity__user")
    rows = rows.filter(learner=workspace) if as_learner else rows.filter(mentor=workspace)
    return rows.order_by("-status", "-proposed").first() if as_learner else list(rows.order_by("-started", "-proposed"))


def state(workspace):
    """Everything Learn home and the Home card show for one member, in one place."""
    plan = LearningPlan.objects.filter(member=workspace).select_related("track").first()
    steps = path(plan.track) if plan else []
    done = {row.step_id: row for row in StepProgress.objects.filter(member=workspace, step__in=steps)}
    for step in steps:
        step.mine = done.get(step.pk)
    upcoming = [step for step in steps if step.pk not in done]
    finished = len(steps) - len(upcoming)
    mentorship = open_mentorship(workspace)
    waiting = MentorshipRequest.objects.filter(learner=workspace, status=MentorshipRequest.Status.WAITING).first()
    profile = MentorProfile.objects.filter(member=workspace).first()
    mentoring = open_mentorship(workspace, as_learner=False) if profile and profile.status == MentorProfile.Status.ACTIVE else []
    return {"plan": plan, "steps": steps, "done": done, "next": upcoming[0] if upcoming else None, "upcoming": upcoming,
            "finished": finished, "percent": round(100 * finished / len(steps)) if steps else 0,
            "mentorship": mentorship if mentorship and mentorship.status == Mentorship.Status.ACTIVE else None,
            "pending": mentorship if mentorship and mentorship.status == Mentorship.Status.PROPOSED else None,
            "waiting": waiting, "profile": profile, "mentoring": mentoring,
            "invites": [row for row in mentoring if row.status == Mentorship.Status.PROPOSED]}


def save_plan(workspace, track, level, goal="", hours=None):
    plan, _ = LearningPlan.objects.update_or_create(member=workspace, defaults={
        "track": track, "level": level, "goal": (goal or "").strip()[:300], "hours": hours})
    return plan


def finish_step(workspace, step, note="", link="", knew=False, share=True):
    """Mark a step done. With a mentor and share on, the note becomes a check-in in their shared space."""
    if step.status != LearningStep.Status.APPROVED:
        raise Refused("That step isn't on your path.")
    note = (note or "").strip()[:500]
    try:
        with transaction.atomic():
            row = StepProgress.objects.create(member=workspace, step=step, note=note, link=(link or "").strip()[:500], knew=knew)
    except IntegrityError:
        raise Refused("You've already finished that step.")
    if not knew:
        record(workspace, "learn", "learnstep", step.pk, at=row.done)
    mentorship = open_mentorship(workspace)
    if share and mentorship and mentorship.status == Mentorship.Status.ACTIVE:
        words = f"Finished “{step.title}”." if not knew else f"Skipped “{step.title}”: already knew it."
        if note:
            words += f"\n\n{note}"
        if row.link:
            words += f"\n\n{row.link}"
        add_entry(workspace, mentorship, MentorshipEntry.Kind.CHECKIN, words, step=step)
    return row


def undo_step(workspace, step):
    StepProgress.objects.filter(member=workspace, step=step).delete()


# ---- Asking for a mentor -----------------------------------------------------------------------------------------------

def ask_for_mentor(workspace, *, goal, track=None, topic="", help=(), when="", mode=MentorshipRequest.Mode.ONLINE):
    if open_mentorship(workspace):
        raise Refused("You already have a mentor, or one is being asked. You can see them on Learn.")
    goal = (goal or "").strip()
    if len(goal) < 10:
        raise Refused("Say in a sentence what you'd like help with, so we can find the right person.")
    help = [choice for choice in help if choice in HELP_CHOICES]
    # MySQL ignores the conditional unique constraint, so check here as well.
    if MentorshipRequest.objects.filter(learner=workspace, status=MentorshipRequest.Status.WAITING).exists():
        raise Refused("You've already asked for a mentor. You can withdraw that request on Learn.")
    try:
        with transaction.atomic():
            request = MentorshipRequest.objects.create(learner=workspace, track=track, topic=(topic or "").strip()[:150],
                                                       goal=goal[:600], help=help, when=(when or "").strip()[:150], mode=mode)
    except IntegrityError:
        raise Refused("You've already asked for a mentor. You can change or withdraw that request on Learn.")
    record(workspace, "mentor_ask", "mentorrequest", request.pk, at=request.created)
    subject = request.track.name if request.track else (request.topic or "learning")
    for person in staff():
        tell(person, f"engage:learn:request:{request.pk}", f"{name_of(workspace)} would like a mentor",
             f"{subject}: {goal[:300]}", reverse("learning-staff") + f"?show=requests#request-{request.pk}")
    return request


def withdraw(workspace, request):
    if request.learner_id != workspace.pk or request.status != MentorshipRequest.Status.WAITING:
        raise Refused("That request can't be withdrawn.")
    request.status = MentorshipRequest.Status.WITHDRAWN
    request.save(update_fields=["status", "updated"])
    Mentorship.objects.filter(request=request, status=Mentorship.Status.PROPOSED).update(status=Mentorship.Status.DECLINED)


def close_request(by, request, note=""):
    request.status = MentorshipRequest.Status.CLOSED
    request.handled_by = by
    if note:
        request.staff_note = note.strip()[:1000]
    request.save(update_fields=["status", "handled_by", "staff_note", "updated"])


# ---- Mentors -----------------------------------------------------------------------------------------------------------

def invite(by, workspace, offer=""):
    """Ask someone to mentor. They are not a mentor, and nobody sees them listed, until they accept."""
    if workspace.pk == by.pk:
        raise Refused("Staff can take on a mentee directly from a request.")
    profile = MentorProfile.objects.filter(member=workspace).first()
    if profile and profile.status == MentorProfile.Status.ACTIVE:
        raise Refused(f"{name_of(workspace)} is already a mentor.")
    if profile and profile.status == MentorProfile.Status.DECLINED:
        raise Refused(f"{name_of(workspace)} said no on {timezone.localtime(profile.answered):%d %b}. Talk with them before asking again.")
    if profile is None:
        profile = MentorProfile.objects.create(member=workspace, offer=offer[:2000], invited_by=by, invited=timezone.now())
    else:
        profile.invited_by, profile.invited = by, timezone.now()
        profile.save(update_fields=["invited_by", "invited", "updated"])
    tell(workspace, f"engage:learn:invite:{profile.pk}", "Would you mentor someone on DigiNorth?",
         "When you applied, you offered to mentor others. Members are asking for help. Say yes or no, and choose how many people and which topics.",
         reverse("learn-mentor"))
    return profile


def answer_invite(workspace, accept, *, tracks=(), other_topics="", about="", capacity=2, availability=""):
    profile = MentorProfile.objects.filter(member=workspace).first()
    if profile is None:
        profile = MentorProfile(member=workspace)
    profile.answered = timezone.now()
    if not accept:
        profile.status = MentorProfile.Status.DECLINED
        profile.save()
        return profile
    if not tracks and not (other_topics or "").strip():
        raise Refused("Choose at least one topic you could help with.")
    profile.status = MentorProfile.Status.ACTIVE
    profile.other_topics = (other_topics or "").strip()[:200]
    profile.about = (about or "").strip()[:600]
    profile.capacity = max(1, min(int(capacity or 1), 5))
    profile.availability = (availability or "").strip()[:150]
    profile.save()
    profile.tracks.set(tracks)
    return profile


def pause(workspace, paused=True):
    profile = MentorProfile.objects.get(member=workspace)
    if profile.status not in (MentorProfile.Status.ACTIVE, MentorProfile.Status.PAUSED):
        raise Refused("Only mentors can pause.")
    profile.status = MentorProfile.Status.PAUSED if paused else MentorProfile.Status.ACTIVE
    profile.save(update_fields=["status", "updated"])


def load(workspace):
    return Mentorship.objects.filter(mentor=workspace, status__in=OPEN).count()


def suggestions(request):
    """Mentors who could take this request: active, with room, best topic match first. Staff are listed after them."""
    profiles = (MentorProfile.objects.filter(status=MentorProfile.Status.ACTIVE).exclude(member=request.learner)
                .select_related("member__identity__user").prefetch_related("tracks")
                .annotate(open=Count("member__mentoring", filter=Q(member__mentoring__status__in=OPEN))))
    rows = []
    for profile in profiles:
        if profile.open >= profile.capacity or not profile.member.active:
            continue
        same = bool(request.track_id and any(track.pk == request.track_id for track in profile.tracks.all()))
        rows.append({"workspace": profile.member, "name": name_of(profile.member), "profile": profile, "same": same,
                     "room": profile.capacity - profile.open, "staff": False,
                     "topics": ", ".join([track.name for track in profile.tracks.all()] + ([profile.other_topics] if profile.other_topics else []))})
    rows.sort(key=lambda row: (not row["same"], -row["room"], row["name"]))
    already = {row["workspace"].pk for row in rows}
    for person in staff():
        if person.pk not in already and person.pk != request.learner_id:
            rows.append({"workspace": person, "name": name_of(person), "profile": None, "same": False, "room": None,
                         "staff": True, "topics": "DigiNorth team"})
    return rows


def propose(by, request, mentor, note=""):
    """Suggest a mentor for a request. Staff who take it on themselves start straight away; anyone else is asked first."""
    if request.status != MentorshipRequest.Status.WAITING:
        raise Refused("That request isn't waiting for a mentor.")
    if mentor.pk == request.learner_id:
        raise Refused("Someone can't mentor themselves.")
    from config.mobile.safety import blocked_pair
    if blocked_pair(mentor, request.learner):
        raise Refused("These two people can't be matched, because one of them blocked the other.")
    allowed = {row["workspace"].pk for row in suggestions(request)}
    if mentor.pk not in allowed:
        raise Refused("That person isn't an available mentor right now.")
    if Mentorship.objects.filter(request=request, status=Mentorship.Status.PROPOSED).exists():
        raise Refused("A mentor has already been asked for this request. Wait for their answer, or close it first.")
    if Mentorship.objects.filter(learner=request.learner, status__in=OPEN).exists():
        raise Refused(f"{name_of(request.learner)} already has a mentor, or one is being asked.")
    direct = mentor.pk == by.pk
    with transaction.atomic():
        match = Mentorship.objects.create(request=request, mentor=mentor, learner=request.learner, proposed_by=by,
                                          note_to_mentor=(note or "").strip()[:600],
                                          status=Mentorship.Status.ACTIVE if direct else Mentorship.Status.PROPOSED,
                                          started=timezone.now() if direct else None)
        request.handled_by = by
        if direct:
            request.status = MentorshipRequest.Status.MATCHED
        request.save(update_fields=["handled_by", "status", "updated"])
    if direct:
        started(match)
    else:
        tell(mentor, f"engage:learn:match:{match.pk}", f"Would you mentor {name_of(request.learner)}?",
             f"{request.goal[:300]}", reverse("learn-mentorship", args=[match.pk]))
    return match


def started(match):
    MentorshipEntry.objects.create(mentorship=match, kind=MentorshipEntry.Kind.SYSTEM, body=(
        f"{name_of(match.mentor)} is now mentoring {name_of(match.learner)}. A good first step: agree what you'd like to "
        "achieve together and when you'll next talk. Write it here so you can both come back to it."))
    tell(match.learner, f"engage:learn:matched:{match.pk}", f"{name_of(match.mentor)} will be your mentor",
         "Say hello and share what you'd like help with first.", reverse("learn-mentorship", args=[match.pk]))


def answer_match(workspace, match, accept, reason=""):
    if match.mentor_id != workspace.pk or match.status != Mentorship.Status.PROPOSED:
        raise Refused("That request isn't waiting for your answer.")
    if not accept:
        match.status = Mentorship.Status.DECLINED
        match.end_reason = (reason or "").strip()[:300]
        match.ended = timezone.now()
        match.save(update_fields=["status", "end_reason", "ended"])
        for person in staff():
            tell(person, f"engage:learn:declined:{match.pk}", f"{name_of(workspace)} can't mentor {name_of(match.learner)}",
                 match.end_reason or "Please suggest someone else.", reverse("learning-staff") + f"?show=requests#request-{match.request_id}")
        return match
    with transaction.atomic():
        match.status, match.started = Mentorship.Status.ACTIVE, timezone.now()
        match.save(update_fields=["status", "started"])
        MentorshipRequest.objects.filter(pk=match.request_id).update(status=MentorshipRequest.Status.MATCHED, updated=timezone.now())
    started(match)
    return match


# ---- The shared space --------------------------------------------------------------------------------------------------

def can_see(workspace, match):
    return workspace.pk in (match.mentor_id, match.learner_id) or is_staff(workspace)


def can_write(workspace, match):
    return match.status == Mentorship.Status.ACTIVE and workspace.pk in (match.mentor_id, match.learner_id)


def other(match, workspace):
    return match.learner if workspace.pk == match.mentor_id else match.mentor


def add_entry(workspace, match, kind, body, step=None, title=None):
    if not can_write(workspace, match):
        raise Refused("Only the mentor and learner can write here while the mentorship is active.")
    body = (body or "").strip()
    if not body:
        raise Refused("Write something first.")
    if MentorshipEntry.objects.filter(author=workspace, created__gte=timezone.now() - timedelta(hours=1)).count() >= ENTRIES_PER_HOUR:
        raise Refused("That's a lot in one hour. Please wait a little before writing again.")
    entry = MentorshipEntry.objects.create(mentorship=match, author=workspace, kind=kind, body=body[:2000], step=step)
    record(workspace, "mentoring", "mentorentry", entry.pk, at=entry.created)
    words = {MentorshipEntry.Kind.QUESTION: "asked a question", MentorshipEntry.Kind.CHECKIN: "checked in",
             MentorshipEntry.Kind.PLAN: "added to your plan"}.get(kind, "wrote in your mentorship space")
    tell(other(match, workspace), f"engage:learn:entry:{entry.pk}", title or f"{name_of(workspace)} {words}", body[:300],
         reverse("learn-mentorship", args=[match.pk]) + f"#entry-{entry.pk}")
    return entry


def pulse(match):
    """A small value that changes when the conversation does. Phones ask for it every few seconds, so it reads no text."""
    entries = match.entries.aggregate(last=Max("pk"), count=Count("pk"))
    return salted_hmac("learning.pulse", repr((match.pk, match.status, match.next_meeting, match.next_where,
                                               entries["last"], entries["count"])), algorithm="sha256").hexdigest()[:32]


def seen(workspace, match):
    """Reading the conversation clears its message notices, so nobody is emailed about something they have read."""
    workspace.operations_notices.filter(read__isnull=True, event_key__startswith="engage:learn:entry:",
                                        link__startswith=reverse("learn-mentorship", args=[match.pk]) + "#").update(read=timezone.now())


def set_meeting(workspace, match, moment, where=""):
    if not can_write(workspace, match):
        raise Refused("Only the mentor and learner can change this.")
    match.next_meeting, match.next_where = moment, (where or "").strip()[:200]
    match.save(update_fields=["next_meeting", "next_where"])
    if moment:
        local = timezone.localtime(moment)
        text = f"Next time we talk: {local:%A %d %B, %H:%M} WAT" + (f", {match.next_where}" if match.next_where else "") + "."
        add_entry(workspace, match, MentorshipEntry.Kind.PLAN, text, title=f"{name_of(workspace)} set a time to talk")


def end(workspace, match, reason=""):
    if not (workspace.pk in (match.mentor_id, match.learner_id) or is_staff(workspace)) or not match.is_open:
        raise Refused("That mentorship can't be ended here.")
    with transaction.atomic():
        match.status, match.ended = Mentorship.Status.ENDED, timezone.now()
        match.end_reason = (reason or "").strip()[:300]
        match.save(update_fields=["status", "ended", "end_reason"])
        MentorshipRequest.objects.filter(pk=match.request_id, status=MentorshipRequest.Status.WAITING).update(
            status=MentorshipRequest.Status.CLOSED, updated=timezone.now())
        MentorshipEntry.objects.create(mentorship=match, kind=MentorshipEntry.Kind.SYSTEM,
                                       body=f"{name_of(workspace)} ended this mentorship." + (f" “{match.end_reason}”" if match.end_reason else ""))
    for person in {match.mentor, match.learner} - {workspace}:
        tell(person, f"engage:learn:ended:{match.pk}", "A mentorship ended",
             f"{name_of(workspace)} ended it." + (f" {match.end_reason}" if match.end_reason else ""), reverse("learn"))


# ---- Asking the community ----------------------------------------------------------------------------------------------

def ask_help(workspace, body, step=None):
    """A Community question from Learn. Active mentors on the same track hear about it under the bell."""
    from config.engage.models import Post
    body = (body or "").strip()
    if len(body) < 10:
        raise Refused("Say a little more about what you're stuck on, so people can help.")
    if Post.objects.filter(author=workspace, created__gte=timezone.now() - timedelta(hours=1)).count() >= POSTS_PER_HOUR:
        raise Refused("That's a lot of posts in one hour. Please wait a little before posting again.")
    plan = LearningPlan.objects.filter(member=workspace).select_related("track").first()
    track = step.track if step else (plan.track if plan else None)
    text = body[:2800]
    if step:
        text = f"{text}\n\n(While learning: {step.title})"
    with transaction.atomic():
        post = Post.objects.create(author=workspace, kind=Post.Kind.QUESTION, body=text[:3000])
        question = HelpQuestion.objects.create(post=post, track=track, asked_by=workspace, step=step)
    told = 0
    if track:
        mentors = (MentorProfile.objects.filter(status=MentorProfile.Status.ACTIVE, tracks=track, member__active=True)
                   .exclude(member=workspace).select_related("member")[:HELP_TO_TELL])
        for profile in mentors:
            tell(profile.member, f"engage:learn:help:{post.pk}", f"A {track.name} question from {name_of(workspace)}",
                 body[:300], reverse("community-post", args=[post.pk]))
            told += 1
    question.told = told
    question.save(update_fields=["told"])
    return post


# ---- Figures for staff -------------------------------------------------------------------------------------------------

def figures():
    from config.behaviour.populations import members
    ids = [workspace.pk for workspace in members()]
    week = timezone.now() - timedelta(days=7)
    return {
        "members": len(ids),
        "plans": LearningPlan.objects.filter(member_id__in=ids).count(),
        "learning_week": StepProgress.objects.filter(member_id__in=ids, done__gte=week).values("member").distinct().count(),
        "waiting": MentorshipRequest.objects.filter(status=MentorshipRequest.Status.WAITING).count(),
        "active": Mentorship.objects.filter(status=Mentorship.Status.ACTIVE).count(),
        "mentors": MentorProfile.objects.filter(status=MentorProfile.Status.ACTIVE).count(),
        "talked_week": Mentorship.objects.filter(status=Mentorship.Status.ACTIVE, entries__created__gte=week,
                                                 entries__kind__in=("note", "question", "checkin", "plan")).distinct().count(),
        "steps_approved": LearningStep.objects.filter(status=LearningStep.Status.APPROVED).count(),
        "steps_draft": LearningStep.objects.filter(status=LearningStep.Status.DRAFT).count(),
    }
