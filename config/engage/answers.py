"""The plan's fix 3 (switch request_followup): every request gets an answer, or a clear next step.

A request to join a project, a proposed mentor match or a feedback request that nobody has answered gets one reminder to
the person asked after 2 days. After 4 days it goes to the DigiNorth team and the person who asked is told:

- a join request: management is told (any of them can decide it), and the member hears the team is looking at it;
- a mentor match: management is told, to find another mentor, and the learner hears the same;
- a feedback request: it becomes "Needs help", so the facilitators can answer it, as when a member asks for help.

An invitation to join a project gets the reminder only: nothing is handed over for an invitation. Each notice is sent
once (its event key) under the bell, and the alert emails pick it up with their quiet hours. Only requests made after the
switch was turned on are followed up, so nobody who was already reminded by hand is reminded again. Nothing here decides
a request or writes words for anyone.

Members see what they're waiting for on Home ("Waiting on …"), with who has it and since when.
"""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role, RoleAssignment, Scope

from .models import FeedbackRequest, JoinRequest

REMIND = timedelta(days=2)
HANDOVER = timedelta(days=4)
WAITING_ROWS = 3


def switched_on():
    """When the switch was turned on (None when it is off). Requests older than this are left as they are."""
    from config.behaviour.features import feature
    from .models import Switch
    if not feature("request_followup"):
        return None
    row = Switch.objects.filter(key="request_followup").first()
    return row.changed if row else timezone.now()


def team():
    return list(RoleAssignment.objects.filter(role=Role.MANAGEMENT, scope=Scope.ECOSYSTEM, active=True,
                                              identity__development_only=False).select_related("identity__user"))


def name_of(workspace):
    return workspace.identity.user.get_full_name() or workspace.identity.email


def say(workspace, key, title, body, link, target=0):
    """One bell notice, once. Returns 1 when it is new, so the job can say how many it wrote."""
    from config.operations.models import Notice
    from .community import tell
    if not workspace.active or Notice.objects.filter(workspace=workspace, event_key=key[:100]).exists():
        return 0
    tell(workspace, key, title, body, link, target=target)
    return 1


def first_link(key, fallback):
    """The link the first notice about this request carried, so a reminder opens the same place."""
    from config.operations.models import Notice
    return Notice.objects.filter(event_key=key).exclude(link="").values_list("link", flat=True).first() or fallback


def run(now=None):
    """For the ten-minute job: reminders and handovers that are due. Returns how many notices were written."""
    start = switched_on()
    if start is None:
        return 0
    now = now or timezone.now()
    return joins(start, now) + matches(start, now) + feedback(start, now)


def joins(start, now):
    sent = 0
    rows = (JoinRequest.objects.filter(decided=None, created__gte=start, created__lte=now - REMIND)
            .select_related("project__lead__identity__user", "member__identity__user", "invited_by__identity__user"))
    for row in rows:
        project, member = row.project, row.member
        if row.invited_by_id:
            sent += say(member, f"engage:join-invite-reminder:{row.pk}",
                        f"{name_of(row.invited_by)} is still hoping you'll join {project.title}",
                        "One tap answers it: say yes, or not now.", reverse("open-projects"), target=row.pk)
            continue
        link = first_link(f"join-request:{row.pk}", reverse("open-projects") + "#requests")
        lead = name_of(project.lead) if project.lead_id else ""
        if project.lead_id:
            sent += say(project.lead, f"engage:join-reminder:{row.pk}",
                        f"{name_of(member)} is still waiting to hear about {project.title}",
                        "One tap answers it: say yes, or not now.", link, target=row.pk)
        if row.created <= now - HANDOVER:
            for person in team():
                if person.pk != project.lead_id:
                    sent += say(person, f"engage:join-handover:{row.pk}:{person.pk}",
                                f"No answer for 4 days: {name_of(member)} asked to join {project.title}",
                                f"{lead or 'The project lead'} hasn't answered. You can say yes or not now for them, or ask them directly.",
                                link, target=row.pk)
            sent += say(member, f"engage:join-waiting:{row.pk}", f"{lead or 'The project lead'} hasn't been able to answer yet",
                        f"So the DigiNorth team is looking at your request to join {project.title}. You'll hear either way.",
                        reverse("open-projects"), target=row.pk)
    return sent


def matches(start, now):
    from config.learning.models import Mentorship
    sent = 0
    rows = (Mentorship.objects.filter(status=Mentorship.Status.PROPOSED, proposed__gte=start, proposed__lte=now - REMIND)
            .select_related("mentor__identity__user", "learner__identity__user"))
    for row in rows:
        mentor, learner = name_of(row.mentor), name_of(row.learner)
        sent += say(row.mentor, f"engage:learn-match-reminder:{row.pk}", f"{learner} is still waiting to hear if you'll mentor them",
                    "One tap answers it: yes, or not this time. Saying no is fine.", reverse("learn-mentorship", args=[row.pk]),
                    target=row.pk)
        if row.proposed <= now - HANDOVER:
            for person in team():
                sent += say(person, f"engage:learn-match-handover:{row.pk}:{person.pk}", f"No answer for 4 days: {mentor} and {learner}",
                            f"{mentor} hasn't answered the mentor match. Find {learner} another mentor, or ask {mentor} directly.",
                            reverse("learning-staff"), target=row.pk)
            sent += say(row.learner, f"engage:learn-match-waiting:{row.pk}", f"{mentor} hasn't been able to answer yet",
                        "So the DigiNorth team is finding you a mentor. You'll hear when it's sorted.", reverse("learn"), target=row.pk)
    return sent


def feedback(start, now):
    from .drafts import facilitators
    sent = 0
    rows = (FeedbackRequest.objects.filter(state=FeedbackRequest.State.REQUESTED, created__gte=start, created__lte=now - REMIND)
            .select_related("recipient__identity__user", "draft__author__identity__user", "draft__task__reviewer"))
    for row in rows:
        author, task = row.draft.author, row.draft.task
        link = reverse("feedback-reply", args=[row.pk])
        helpers = {person.pk: person for person in facilitators(task, author)}
        if row.created > now - HANDOVER:
            for person in [row.recipient] if row.recipient_id else helpers.values():
                sent += say(person, f"engage:feedback-reminder:{row.pk}:{person.pk}", f"{name_of(author)} is still waiting for feedback",
                            row.question, link, target=row.pk)
            continue
        was = name_of(row.recipient) if row.recipient_id else ""
        row.state = FeedbackRequest.State.HELP
        row.history = [*row.history, {"to": None, "at": now.isoformat(), "why": "no answer after 4 days"}]
        row.save(update_fields=["state", "history"])
        for person in [*helpers.values(), *(p for p in team() if p.pk not in helpers)]:
            if person.pk != row.recipient_id:
                sent += say(person, f"engage:feedback-handover:{row.pk}:{person.pk}",
                            f"No answer for 4 days: {name_of(author)} would like feedback", row.question, link, target=row.pk)
        sent += say(author, f"engage:feedback-waiting:{row.pk}", f"{was or 'Nobody'} hasn't been able to answer yet",
                    "So a facilitator on the DigiNorth team will answer instead. You can still hand in without waiting.",
                    reverse("work-draft", args=[row.draft.task_id]), target=row.pk)
    return sent


def waiting_on(workspace):
    """What this member asked for and is still waiting on, newest first: up to three lines for Home."""
    from config.behaviour.features import feature
    if not feature("request_followup"):
        return []
    from config.learning.models import Mentorship, MentorshipRequest
    rows = []
    for row in (JoinRequest.objects.filter(member=workspace, decided=None, invited_by=None)
                .select_related("project__lead__identity__user").order_by("-created")[:WAITING_ROWS]):
        handed = timezone.now() - row.created >= HANDOVER
        who = "the DigiNorth team" if handed or not row.project.lead_id else name_of(row.project.lead)
        rows.append({"who": who, "what": f"an answer about joining {row.project.title}", "when": row.created, "url": reverse("open-projects")})
    for row in (FeedbackRequest.objects.filter(draft__author=workspace, state__in=(FeedbackRequest.State.REQUESTED, FeedbackRequest.State.HELP))
                .select_related("recipient__identity__user", "draft__task").order_by("-created")[:WAITING_ROWS]):
        who = name_of(row.recipient) if row.recipient_id and row.state == FeedbackRequest.State.REQUESTED else "the DigiNorth team"
        rows.append({"who": who, "what": "feedback on your work", "when": row.created,
                     "url": reverse("work-draft", args=[row.draft.task_id])})
    for row in (Mentorship.objects.filter(learner=workspace, status=Mentorship.Status.PROPOSED)
                .select_related("mentor__identity__user").order_by("-proposed")[:1]):
        rows.append({"who": name_of(row.mentor), "what": "an answer about mentoring you", "when": row.proposed, "url": reverse("learn")})
    if not any(row["what"] == "an answer about mentoring you" for row in rows):
        ask = MentorshipRequest.objects.filter(learner=workspace, status=MentorshipRequest.Status.WAITING).order_by("-created").first()
        if ask:
            rows.append({"who": "the DigiNorth team", "what": "a mentor", "when": ask.created, "url": reverse("learn")})
    return sorted(rows, key=lambda row: row["when"], reverse=True)[:WAITING_ROWS]
