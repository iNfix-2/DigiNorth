from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role
from config.people.models import Application, ApplicationStatus

from . import models as m, policies as p, services as s
from .screens import action_link, meeting_state, record_row, row_link
from .templatetags.ui import span, when

PRESENCE = {True: "Present", False: "Absent", None: "Not recorded"}


def describe(workspace, kind, item):
    """What a record page shows: its state, short facts, longer text, grouped lists, links, files, history and actions."""
    facts, texts, sections, related, links, actions, history, files = [], [], [], [], [], [], [], []
    status, progress, next_action = "", None, False
    project_step = None
    management = workspace.role == Role.MANAGEMENT

    def action(label, op):
        actions.append(action_link(label, kind, op, item.pk))

    def first(label, op):
        """The one thing to do next. It leads the list and gets the orange button."""
        nonlocal next_action
        actions.insert(0, action_link(label, kind, op, item.pk))
        next_action = True

    def children(title, child_kind, query):
        rows = [record_row(child_kind, row, workspace, brief=child_kind == "enrollment") for row in query[:30]]
        if rows:
            related.append((title, rows))

    def people(title, rows, note=""):
        if rows:
            sections.append({"title": title, "rows": rows, "note": note, "compact": len(rows) > 5})

    if kind == "task":
        status = item.get_status_display() + (" · Overdue" if item.overdue else "")
        progress = item.progress
        facts = [("Due", item.due or "No deadline"), ("Assigned to", p.actor_name(item.assignee)),
                 ("Reviewer", p.actor_name(item.reviewer) if item.reviewer else "Not assigned"),
                 ("Priority", item.get_priority_display()), ("Starts", item.starts), ("Assigned", item.assigned),
                 ("Completed", item.completed), ("Finished", item.deadline_condition if item.completed else ""),
                 ("Area", item.get_scope_display()), ("Reference", item.reference)]
        if workspace.role == Role.MEMBER:
            # Members see what matters to them; internal labels stay with the team.
            facts = [(label, value) for label, value in facts if label not in ("Priority", "Area", "Reference", "Assigned to")]
        texts = [("Description", item.description),
                 ("Instructions", item.instructions if item.instructions != item.description else ""),
                 ("Expected deliverable", item.deliverable)]
        for origin, parent in (("meeting", item.meeting), ("cohort", item.cohort), ("project", item.project),
                               ("campaign", item.campaign), ("partnership", item.partnership), ("task", item.depends_on)):
            if parent and p.records(workspace, origin).filter(pk=parent.pk).exists():
                links.append((f"{'Depends on' if origin == 'task' else origin.capitalize()}: {parent}", row_link(origin, parent)))
        private = p.can_view_work(workspace, item)
        if private:
            files.extend(item.files.defer("data"))
        submissions = (item.submissions.prefetch_related("reviews", "files").order_by("-version") if private else ())
        for submission in submissions:
            title = f"Version {submission.version} · {submission.get_status_display()}"
            if submission.title:
                title += f" · {submission.title}"
            content = [submission.notes, submission.comments]
            if submission.period_start and submission.period_end:
                content.append(f"Reporting period {submission.period_start:%d %b %Y} to {submission.period_end:%d %b %Y}")
            for label, value in (("Achievements", submission.achievements), ("Challenges", submission.challenges),
                                 ("Next actions", submission.next_actions)):
                if value:
                    content.append(f"{label}: {value}")
            history.append((title, "\n".join(value for value in content if value), submission.created))
            if submission.link:
                links.append((f"Submission {submission.version} link", submission.link))
            files.extend(submission.files.all())
            history.extend((f"{review.get_status_display()} · {p.actor_name(review.reviewer)}", review.feedback, review.created)
                           for review in submission.reviews.all())
        if private:
            blockers = item.blockers.select_related("opened_by__identity__user", "owner__identity__user")
            if not p.can_manage_task(workspace, item):
                blockers = blockers.filter(opened_by=workspace)
            for blocker in blockers:
                label = blocker.title or "Blocker"
                history.append((f"{label} · {'Resolved' if blocker.resolved else 'Open'}",
                                "\n".join(filter(None, [p.actor_name(blocker.opened_by), blocker.description, blocker.impact])),
                                blocker.created))
                if blocker.resolved:
                    history.append(("Blocker resolution", f"{p.actor_name(blocker.owner) + chr(10) if blocker.owner_id else ''}{blocker.resolution}", blocker.resolved))
        history.sort(key=lambda entry: entry[2], reverse=True)
        if p.can_manage_task(workspace, item):
            blocked = item.blockers.filter(resolved__isnull=True).exists()
            unpublished = item.status == m.Task.Status.DRAFT
            if item.status not in (m.Task.Status.APPROVED, m.Task.Status.CANCELLED, m.Task.Status.ARCHIVED):
                action("Edit task", "edit")
                action("Change deadline", "deadline")
                if item.status in (m.Task.Status.DRAFT, m.Task.Status.ASSIGNED, m.Task.Status.PROGRESS) and not item.enrollment_id and not item.submissions.exists():
                    action("Reassign task", "reassign")
                action("Cancel task", "cancel")
            elif item.status != m.Task.Status.ARCHIVED:
                action("Archive task", "archive")
            if unpublished:
                first("Publish assignment", "publish")
            if blocked:
                first("Resolve blocker", "resolve")
        if item.assignee_id == workspace.pk and workspace.role == Role.MEMBER and not item.report and item.status in (
                m.Task.Status.SUBMITTED, m.Task.Status.REVIEW, m.Task.Status.APPROVED):
            actions.append(("See what I handed in", reverse("work-draft-preview", args=[item.pk])))
        if p.can_review(workspace, item) and item.status in s.WORK_TRANSITIONS:
            first("Review activity report" if item.report else "Review work", "review")
        if (item.assignee_id == workspace.pk and workspace.role == Role.MEMBER and not item.report and item.status in m.Task.ACCEPTS_WORK
                and (not item.starts or item.starts <= timezone.now())):
            # One clear way in: the private draft editor, which saves as you go and hands the work in when you're ready.
            from config.engage.drafts import form_for
            from config.engage.models import Draft
            draft = Draft.objects.filter(task=item, author=workspace).first()
            label = ("Add what's missing" if item.status == m.Task.Status.REVISION else "Continue my draft" if draft and draft.data
                     else "Write my Week 1" if form_for(item) == "week1" else "Start my work")
            actions.insert(0, (label, reverse("work-draft", args=[item.pk])))
            next_action = True
            actions[1:1] = [action_link("Report a problem", kind, "blocker", item.pk)]
        elif item.assignee_id == workspace.pk and item.status in m.Task.ACCEPTS_WORK and (not item.starts or item.starts <= timezone.now()):
            hand_in = "Submit activity report" if item.report else "Submit work"
            mine = [("Update progress", "progress"), ("Report blocker", "blocker")]
            if item.status == m.Task.Status.ASSIGNED:
                first("Start work", "start")
                mine.insert(0, (hand_in, "submit"))
            else:
                first(hand_in, "submit")
            actions[1:1] = [action_link(label, kind, op, item.pk) for label, op in mine]
    elif kind == "meeting":
        status = meeting_state(item)
        facts = [("When", span(item.starts, item.ends)), ("Where", item.location), ("Format", item.get_format_display()),
                 ("Type", "" if item.meeting_type == "general" else item.meeting_type.replace("_", " ").capitalize()),
                 ("Organiser", p.actor_name(item.created_by)), ("Reference", item.reference)]
        texts = [("Purpose", item.purpose), ("Description", item.description), ("Agenda", item.agenda),
                 ("Published summary", item.summary)]
        if item.homepage:
            facts.append(("Homepage", "Shown"))
        if item.flyer:
            links.append(("Open the flyer", item.flyer_url))
        started, managing = item.starts <= timezone.now(), p.can_manage(workspace, "meetings")
        decisions = item.decisions.all() if managing else item.decisions.filter(published=True)
        history = [("Decision", decision.text, decision.created) for decision in decisions]
        children("Follow-up tasks", "task", p.records(workspace, "task").filter(meeting=item))
        registration = item.registrations.filter(participant=workspace).select_related("attendance").first()
        if managing:
            texts.append(("Confidential minutes", item.minutes))
            if not item.cancelled:
                action("Invite participant", "invite")
                action("Record decision", "decision")
                if p.can_manage(workspace, "work") and decisions.filter(task__isnull=True).exists():
                    action("Create task from decision", "action-task")
            action("Edit meeting", "edit")
        if p.can_coordinate(workspace, item):
            action("Record coordination note", "coordination")
            for note in item.coordination_notes.prefetch_related("files").order_by("-created")[:30]:
                history.append((note.get_category_display(), note.notes, note.created))
                files.extend(note.files.all())
            rows = []
            for row in item.registrations.select_related("participant__identity__user", "attendance")[:100]:
                attendance = getattr(row, "attendance", None)
                state = PRESENCE[attendance.present if attendance else None] if started else row.get_response_display()
                role = "" if row.participant.role == Role.MEMBER else row.participant.get_role_display()
                rows.append((p.actor_name(row.participant), role, state))
            states = [state for _, _, state in rows]
            note = (f"{states.count('Present')} present, {states.count('Absent')} absent" if started
                    else f"{states.count('Accepted')} of {len(states)} accepted")
            people("Participants", rows, note)
            if not item.cancelled and started and rows:
                first("Record attendance", "attendance")
        if registration:
            facts.append(("Your reply", registration.get_response_display()))
            if hasattr(registration, "attendance"):
                facts.append(("Your attendance", PRESENCE[registration.attendance.present]))
        if item.online_url and not item.cancelled and item.ends > timezone.now():
            actions.insert(0, ("Join online meeting", item.online_url))
            next_action = True
        if not item.cancelled and not started:
            if not (registration and registration.confirmed):
                first("Confirm participation", "register")
            if registration:
                label, url = action_link("Respond to invitation" if registration.response == m.Registration.Response.PENDING else "Change your reply",
                                         kind, "respond", item.pk)
                actions.insert(1 if next_action else 0, (label, url))
        history.sort(key=lambda entry: entry[2], reverse=True)
    elif kind == "program":
        facts = [("Academy admission required", "Yes" if item.academy else "No")]
        children("Versions", "version", p.records(workspace, "version").filter(program=item))
        if p.can_manage(workspace, "programs"):
            actions.append(action_link("New program version", "version", "create"))
    elif kind == "stage":
        facts = [("Position", item.position), ("Counts as completed", "Yes" if item.completed else "No"),
                 ("Incubation", "Yes" if item.incubation else "No")]
    elif kind == "catalog":
        texts = [("Objectives", item.objectives), ("Eligibility", item.eligibility)]
        applications = Application.objects.filter(applicant=workspace.identity, program=item.program).order_by("-pk")
        for application in applications[:10]:
            facts.append((f"Application {application.pk}", application.get_status_display()))
        # Someone already in a cohort of this program has nothing to apply for: say where they are instead.
        enrolled = (m.Enrollment.objects.filter(member__identity=workspace.identity, cohort__version__program=item.program,
                                                completed__isnull=True).select_related("cohort").order_by("-pk").first())
        if enrolled:
            facts.insert(0, ("You're enrolled", enrolled.cohort.title))
        elif not applications.exclude(status=ApplicationStatus.DRAFT).exists():
            first("Apply for program", "apply")
    elif kind == "version":
        status = "Open for enrollment" if item.active else "Closed"
        facts = [("Tracks", ", ".join(map(str, item.track_set.all())))]
        texts = [("Objectives", item.objectives), ("Eligibility", item.eligibility)]
        for phase in item.phase_set.prefetch_related("requirements"):
            sections.append({"title": str(phase), "rows": [(requirement.title, "", "") for requirement in phase.requirements.all()],
                             "none": "No requirements yet."})
        children("Cohorts", "cohort", p.records(workspace, "cohort").filter(version=item))
        if p.can_manage(workspace, "programs"):
            if not m.Enrollment.objects.filter(cohort__version=item).exists():
                action("Add phase", "phase")
                if item.phase_set.exists():
                    action("Add requirement", "requirement")
                action("Add track", "track")
                actions.append(action_link("Add resource", "resource", "create"))
            action("Change program availability", "version-status")
    elif kind == "resource":
        status = "Archived" if item.archived else "Published" if item.published else "Draft"
        facts = [("Program", str(item.version)), ("Category", item.get_category_display())]
        texts = [("Description", item.description)]
        if item.external_url:
            links.append(("Open resource link", item.external_url))
        elif item.file:
            links.append(("Download resource", reverse("operations:resource-download", args=[item.pk])))
        if p.can_manage(workspace, "programs"):
            action("Edit resource", "edit")
    elif kind == "cohort":
        status = item.get_status_display()
        facts = [("Program", str(item.version)), ("Starts", item.starts), ("Ends", item.ends), ("Capacity", item.capacity),
                 ("Enrolled", item.enrollments.count())]
        texts = [("Objectives", item.version.objectives)]
        children("Participants", "enrollment", p.records(workspace, "enrollment").filter(cohort=item))
        if p.can_manage(workspace, "programs"):
            if item.version.active and item.status != "closed" and item.enrollments.count() < item.capacity:
                action("Enroll member", "enroll")
            action("Edit cohort", "edit")
        if workspace.role == Role.AMBASSADOR or p.can_manage(workspace, "programs"):
            action("Record coordination note", "coordination")
            for note in item.coordination_notes.prefetch_related("files").order_by("-created")[:30]:
                history.append((note.get_category_display(), note.notes, note.created))
                files.extend(note.files.all())
    elif kind == "enrollment":
        status = "Complete" if item.completed else "Enrolled"
        facts = [("Cohort", item.cohort.title), ("Program", str(item.cohort.version)), ("Track", str(item.track or "")),
                 ("Approved completion", item.completed)]
        texts = [("Objectives", item.cohort.version.objectives)]
        for entry in item.phases.select_related("phase").prefetch_related("decisions"):
            states, percent, _ = s.phase_progress(entry)
            sections.append({"title": entry.phase.name, "percent": percent, "none": "Requirements not configured yet.",
                             "rows": [(requirement.title, "", "Complete" if met else "Outstanding") for requirement, met in states]})
            history.extend(("Approved" if change.approved else "Returned", change.reason, change.created) for change in entry.decisions.all())
        children("Tasks", "task", p.records(workspace, "task").filter(enrollment=item))
        if p.can_manage(workspace, "programs") and not item.completed and item.member.identity_id != workspace.identity_id:
            first("Review progression", "progress")
    elif kind == "idea":
        status = item.get_status_display()
        facts = [("Who it is for", item.audience), ("How long it would take", item.duration), ("Time they can give", item.commitment)]
        texts = [("Problem", item.problem), ("Solution", item.solution), ("Why it matters here", item.relevance),
                 ("What it needs", item.resources), ("Skills it needs", item.skills)]
        history = [(review.get_decision_display(), f"{review.criteria}\n{review.notes}", review.created) for review in item.reviews.all()]
        files.extend(item.files.all())
        if item.created_by_id == workspace.pk and item.status in (m.Idea.Status.DRAFT, m.Idea.Status.CLARIFY):
            first("Revise idea", "revise")
        if p.can_manage(workspace, "innovation"):
            if item.status == m.Idea.Status.APPROVED and not hasattr(item, "project"):
                first("Convert to project", "convert")
            if item.status in s.IDEA_TRANSITIONS:
                (action if actions else first)("Evaluate idea", "evaluate")
        if hasattr(item, "project") and p.records(workspace, "project").filter(pk=item.project.pk).exists():
            links.append((f"Project: {item.project}", row_link("project", item.project)))
    elif kind == "project":
        status = item.stage.name
        facts = [("Lead", p.actor_name(item.lead)), ("Mentor", p.actor_name(item.mentor) if item.mentor else "Unassigned")]
        texts = [("Objectives", item.objectives)]
        participants = item.roster.select_related("participant__identity__user")
        if not management:
            participants = participants.filter(ended__isnull=True)
        people("Team", [(p.actor_name(row.participant), row.responsibility, "Ended" if row.ended else "") for row in participants])
        milestones = list(item.milestones.order_by("due")[:30])
        people("Milestones", [(milestone.title, f"{when(milestone.due)} · {milestone.outcome or milestone.deliverable}",
                               "Approved" if milestone.approved else "Open") for milestone in milestones])
        tasks = p.records(workspace, "task").filter(project=item)
        children("Tasks", "task", tasks)
        if not management:
            mine = tasks.filter(assignee=workspace).exclude(status__in=m.Task.INACTIVE)
            task = mine.filter(status__in=m.Task.ACCEPTS_WORK).order_by("due", "pk").first() or mine.order_by("pk").first()
            if task:
                project_step = (f"{task.title} · {task.get_status_display()}",
                                "Open your task to see its instructions, deliverable and current progress.",
                                "Open my task", row_link("task", task))
            elif pending := item.milestones.filter(approved=False).order_by("due", "pk").first():
                project_step = (f"Next project milestone · {pending.title}",
                                f"{pending.deliverable} You have no individual task assigned. Use a project update to share your input on this milestone.",
                                *action_link("Share a milestone update", kind, "project-update", item.pk))
            else:
                project_step = ("You have no open assignment on this project.",
                                "Review the project objectives below. If you’re ready to contribute, record a project update describing what you can take on. Your assigned work will appear here.",
                                *action_link("Record a project update", kind, "project-update", item.pk))
        history.extend((update.get_category_display(), update.notes, update.created) for update in item.updates.order_by("-created")[:25])
        action("Record project update", "project-update")
        links.extend((label, url) for label, url in [("Repository", item.repository), ("Demonstration", item.demo_url)] if url)
        if p.can_manage(workspace, "innovation"):
            action("Add milestone", "milestone")
            if any(not milestone.approved for milestone in milestones):
                action("Review milestone", "milestone-review")
            action("Add team member", "team")
            if item.roster.filter(ended__isnull=True).exists():
                action("End team membership", "end-team")
            action("Change stage", "stage")
            action("Edit project", "edit")
        if p.can_manage(workspace, "work"):
            actions.extend((f"Assign work for {milestone.title}",
                            reverse("operations:action", args=["task", "create", 0], query={"milestone": milestone.pk}))
                           for milestone in milestones)
    elif kind == "campaign":
        status = item.get_status_display()
        facts = [("Audience", item.audience), ("Location", item.location), ("Starts", item.starts), ("Ends", item.ends)]
        texts = [("Objectives", item.objectives)]
        activities = item.activities.prefetch_related("files")
        if not management:
            activities = activities.filter(ambassador=workspace)
        for activity in activities:
            history.append((activity.title + (" · Verified" if activity.verified else " · Pending verification"), activity.notes, activity.occurred))
            files.extend(activity.files.all())
        history.sort(key=lambda entry: entry[2], reverse=True)
        children("Tasks", "task", p.records(workspace, "task").filter(campaign=item))
        if workspace.role == Role.AMBASSADOR:
            first("Record outreach", "outreach")
            action("Record invitation", "campaign-invite")
        if p.can_manage(workspace, "community"):
            facts.append(("Recorded invitations", item.invitations.count()))
            action("Edit campaign", "edit")
            if activities.filter(verified=False).exists():
                first("Verify outreach", "verify")
    elif kind == "partnership":
        status = "Active" if item.active else "Inactive"
        facts = [("Contact", item.contact), ("Owner", p.actor_name(item.owner))]
        texts = [("Purpose", item.purpose), ("Commitments", item.commitments)]
        children("Tasks", "task", p.records(workspace, "task").filter(partnership=item))
        if p.can_manage(workspace, "work"):
            actions.append(("Assign follow-up", reverse("operations:action", args=["task", "create", 0], query={"partnership": item.pk})))
        if p.can_manage(workspace, "community"):
            action("Edit partnership", "edit")
    else:
        facts = [("Organisation", item.organisation), ("Deadline", item.deadline), ("Published", item.published)]
        texts = [("Details", item.body), ("Eligibility", item.eligibility)]
        if item.external_url:
            actions.append(("Visit opportunity", item.external_url))
            next_action = True
        if p.can_manage(workspace, "community"):
            status = "Archived" if item.archived else "Published" if item.published and item.published <= timezone.now() else "Scheduled" if item.published else "Draft"
            action("Edit publication", "edit")
            if item.kind == m.Publication.Kind.OPPORTUNITY:
                action("Record referral", "referral")
                history.extend(("Referral", f"{referral.member}: {referral.outcome}", referral.created)
                               for referral in item.referrals.select_related("member__identity__user").order_by("-created")[:30])
    return {"project_step": project_step, "status": status, "progress": progress, "facts": [fact for fact in facts if fact[1] not in (None, "")],
            "flyer": (item.flyer_url, item.flyer_small_url) if kind == "meeting" and item.flyer else None,
            "texts": [text for text in texts if text[1]], "sections": sections, "related": related, "links": links,
            "actions": actions, "next_action": next_action, "history": history,
            "files": [(file.filename, reverse("operations:evidence", args=[file.pk])) for file in files]}
