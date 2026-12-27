from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from config.accounts.access import available_roles
from config.accounts.models import Role, RoleAssignment
from config.people.models import AuditEvent

from . import forms, models as m, policies as p
from .work_files import cleanup_on_failure, save_uploads


WORK_TRANSITIONS = {
    m.Task.Status.SUBMITTED: (m.Task.Status.REVIEW, m.Task.Status.REVISION, m.Task.Status.APPROVED),
    m.Task.Status.REVIEW: (m.Task.Status.REVISION, m.Task.Status.APPROVED),
}
IDEA_TRANSITIONS = {
    m.Idea.Status.SUBMITTED: (m.Idea.Status.REVIEW, m.Idea.Status.CLARIFY, m.Idea.Status.DECLINED),
    m.Idea.Status.REVIEW: (m.Idea.Status.CLARIFY, m.Idea.Status.SHORTLISTED, m.Idea.Status.APPROVED, m.Idea.Status.DECLINED),
    m.Idea.Status.SHORTLISTED: (m.Idea.Status.CLARIFY, m.Idea.Status.APPROVED, m.Idea.Status.DECLINED),
}


def audit(actor, action, target, before=None, after=None, reason="", token=None):
    AuditEvent.objects.create(
        actor=actor, action=action, target=target, previous=before or {}, current=after or {},
        reason=reason[:3000], token=token,
    )


def transact(workspace, token, action, callback):
    with cleanup_on_failure(), transaction.atomic():
        return audited_action(workspace, token, action, callback)


def audited_action(workspace, token, action, callback):
    actor = RoleAssignment.objects.select_for_update().select_related("identity__user").get(pk=workspace.pk)
    if (not actor.active or not actor.identity.user.is_active or actor.scope != workspace.scope
            or actor.role != workspace.role or not available_roles().filter(pk=actor.pk).exists()):
        raise PermissionDenied
    recorded = AuditEvent.objects.filter(actor=actor, token=token).first()
    if recorded:
        if action == "task_create" and recorded.action == "ops_task_create":
            return p.records(actor, "task").filter(pk=recorded.target).first()
        return None
    instance, before, after, reason = callback(actor)
    audit(actor, f"ops_{action}", instance.pk, before, after, reason, token)
    return instance


def inform(workspace, kind, pk, event, title, *, body="", link="", allow_historical_member=False):
    allowed = p.records(workspace, kind).filter(pk=pk).exists()
    # A just-ended support relationship is the one narrow exception: its two
    # former participants may receive the closure notice, but are not granted
    # continuing access to the member record.
    if allow_historical_member and kind == "member" and event.startswith("support:") and ":ended:" in event:
        allowed = True
    if workspace.active and allowed:
        notice, created = m.Notice.objects.get_or_create(
            workspace=workspace, event_key=event,
            defaults={"kind": kind, "target": pk, "module": p.KINDS[kind], "title": title,
                      "body": body[:2000], "link": link[:500]},
        )
        if created and preference_enabled(workspace, p.KINDS[kind], "email"):
            m.NotificationEmail.objects.get_or_create(notice=notice, recipient=workspace,
                dedupe_key=f"{workspace.pk}:{event}")


def preference_enabled(workspace, category, channel):
    return m.NotificationPreference.objects.filter(workspace=workspace, category=category,
                                                   channel=channel).values_list("enabled", flat=True).first() is not False


def broadcast(recipients, kind, target, key, title):
    m.Notice.objects.bulk_create([
        m.Notice(workspace_id=pk, module=p.KINDS[kind], kind=kind, target=target, event_key=key, title=title)
        for pk in recipients.values_list("pk", flat=True).distinct().iterator()
    ], batch_size=500, ignore_conflicts=True)


def evidence(upload, **parent):
    result = forms.validate_evidence(upload)
    if result:
        m.Evidence.objects.create(filename=result[0], data=result[1], **parent)


def create_task(actor, data, decision=None):
    p.require_manager(actor, "work")
    fields = dict(data)
    fields.pop("token", None)
    uploads = fields.pop("attachments", ())
    fields["status"] = fields.get("status") or m.Task.Status.ASSIGNED
    fields["priority"] = fields.get("priority") or "normal"
    if not (fields.get("description") or "").strip():
        raise ValidationError("Provide a task description.")
    if not p.assignees(actor).filter(pk=fields["assignee"].pk).exists():
        raise ValidationError("Choose an eligible assignee within this operational area.")
    if fields.get("reviewer") and not p.reviewers(actor).filter(pk=fields["reviewer"].pk).exists():
        raise ValidationError("Choose an authorised reviewer within this operational area.")
    report_value = fields.get("report")
    is_report = report_value not in (False, None, "", "0", "false", "off", "no")
    fields["report"] = is_report
    if is_report and fields["assignee"].role != Role.AMBASSADOR:
        raise ValidationError("Assign activity reports to an ambassador.")
    if fields.get("starts") and fields.get("due") and fields["starts"] > fields["due"]:
        raise ValidationError("The start must be on or before the deadline.")
    if fields.get("reviewer") and fields["reviewer"].identity_id == fields["assignee"].identity_id:
        raise ValidationError("Select a reviewer other than the assignee.")
    if fields.get("status") not in (None, m.Task.Status.DRAFT, m.Task.Status.ASSIGNED):
        raise ValidationError("Create tasks as drafts or assigned work.")
    enrollment, requirement = fields.get("enrollment"), fields.get("requirement")
    if requirement and not enrollment:
        raise ValidationError("A learning requirement needs an enrollment.")
    if enrollment:
        if (fields["assignee"].identity_id != enrollment.member.identity_id
                or fields.get("cohort") not in (None, enrollment.cohort)
                or (requirement and requirement.phase.version_id != enrollment.cohort.version_id)):
            raise ValidationError("The assignee, cohort and requirement must match the enrollment.")
        fields["cohort"] = enrollment.cohort
    milestone = fields.get("milestone")
    if milestone:
        if fields.get("project") not in (None, milestone.project):
            raise ValidationError("The milestone belongs to a different project.")
        fields["project"] = milestone.project
    if fields.get("team_visible") and not fields.get("project"):
        raise ValidationError("Select a project before sharing work with its team.")
    if decision:
        if hasattr(decision, "task"):
            raise ValidationError("This decision already has a task.")
        fields["meeting"] = decision.meeting
    task = m.Task.objects.create(
        **fields, decision=decision, scope=actor.scope,
        demo=fields["assignee"].identity.development_only, created_by=actor,
    )
    save_uploads(uploads, task=task)
    if task.status == m.Task.Status.ASSIGNED:
        task.assigned, task.assigned_by = timezone.now(), actor
        task.save(update_fields=["assigned", "assigned_by"])
        inform(task.assignee, "task", task.pk, f"task:{task.pk}:assigned", "New task assignment")
    return task


def submit(actor, task_id, data):
    task = p.locked_records(actor, "task").get(pk=task_id)
    if task.assignee_id != actor.pk:
        raise PermissionDenied
    if task.status not in m.Task.ACCEPTS_WORK or (task.starts and task.starts > timezone.now()):
        raise ValidationError("This task is not accepting submissions.")
    if task.depends_on_id and not m.Task.objects.filter(m.Task.COMPLETED, pk=task.depends_on_id).exists():
        raise ValidationError("The prerequisite task must be approved first.")
    old = task.status
    version = (task.submissions.aggregate(maximum=Max("version"))["maximum"] or 0) + 1
    values = {key: data[key] for key in (
        "title", "notes", "comments", "link", "period_start", "period_end", "achievements", "challenges", "next_actions",
    ) if key in data}
    if task.report and (not values.get("title") or not values.get("period_start") or not values.get("period_end")
                        or values["period_start"] > values["period_end"]):
        raise ValidationError("Provide a title and a valid reporting period.")
    item = m.Submission.objects.create(task=task, author=actor, version=version, **values)
    save_uploads(data["evidence"], submission=item)
    task.status = m.Task.Status.SUBMITTED
    task.save(update_fields=["status"])
    title = "Activity report submitted" if task.report else "Work submitted for review"
    # A reviewer is optional for ordinary work.  Submission must remain usable
    # when management has chosen to track the work without a review workflow.
    if task.reviewer_id:
        inform(task.reviewer, "task", task.pk, f"submission:{item.pk}:review", title)
    return task, {"status": old}, {"status": task.status, "version": version}, ""


def review(actor, task_id, data):
    task = p.locked_records(actor, "task").get(pk=task_id)
    if not p.can_review(actor, task):
        raise PermissionDenied
    old, status = task.status, data["status"]
    submission = task.submissions.order_by("-version").first()
    if (not submission or data["version"] != submission.version
            or status not in WORK_TRANSITIONS.get(old, ())):
        raise ValidationError("This review transition is unavailable.")
    item = m.WorkReview.objects.create(submission=submission, reviewer=actor, status=status, feedback=data["feedback"])
    submission.status = status
    submission.save(update_fields=["status"])
    task.status = status
    if status == m.Task.Status.APPROVED:
        task.completed = timezone.now()
    task.save(update_fields=["status", "completed"])
    title = {m.Task.Status.APPROVED: "Work approved", m.Task.Status.REVISION: "Work revision requested"}.get(status, "Work under review")
    inform(task.assignee, "task", task.pk, f"review:{item.pk}", title)
    return task, {"status": old}, {"status": status, "version": submission.version, "review": item.pk}, ""


def phase_progress(entry):
    enrollment = entry.enrollment
    requirements = list(entry.phase.requirements.select_related("meeting").all())
    approved = set(m.Task.objects.filter(
        m.Task.COMPLETED, enrollment=enrollment,
        assignee__identity=enrollment.member.identity,
        scope=enrollment.cohort.scope, demo=enrollment.cohort.demo,
        requirement__in=requirements,
    ).values_list("requirement_id", flat=True))
    attended = set(m.Attendance.objects.filter(
        registration__meeting_id__in=[item.meeting_id for item in requirements if item.meeting_id],
        registration__participant__identity=enrollment.member.identity, registration__meeting__cancelled=False, present=True,
    ).values_list("registration__meeting_id", flat=True))
    states = [(item, item.meeting_id in attended if item.meeting_id else item.pk in approved) for item in requirements]
    weight = sum(item.weight for item in requirements)
    complete = sum(item.weight for item, met in states if met)
    return states, (100 * complete // weight if weight else None), bool(states) and all(met for _, met in states)


def enroll(actor, cohort_id, data):
    p.require_manager(actor, "programs")
    cohort = p.locked_records(actor, "cohort").get(pk=cohort_id)
    version = m.ProgramVersion.objects.select_for_update().get(pk=cohort.version_id)
    if not version.active or cohort.status == "closed" or cohort.enrollments.count() >= cohort.capacity:
        raise ValidationError("This cohort is closed, full, or unavailable for new enrollments.")
    member, application, track = data["member"], data["application"], data["track"]
    if track and track.version_id != cohort.version_id:
        raise ValidationError("Select a track from the cohort program version.")
    if cohort.version.program.academy and not application:
        raise ValidationError("Academy enrollment requires an accepted application.")
    if application:
        application = p.available_applications(actor).select_for_update(of=("self",)).filter(pk=application.pk).first()
        if (not application or application.applicant_id != member.identity_id or
                application.program_id != cohort.version.program_id or m.Enrollment.objects.filter(application=application).exists()):
            raise ValidationError("Select an unused accepted application for this member and program.")
    if cohort.enrollments.filter(member=member).exists():
        raise ValidationError("This member is already enrolled in the cohort.")
    first = cohort.version.phase_set.first()
    if not first:
        raise ValidationError("Configure a starting phase before enrolling members.")
    entry = m.Enrollment.objects.create(cohort=cohort, member=member, application=application, track=track)
    m.PhaseEnrollment.objects.create(enrollment=entry, phase=first)
    if not member.enrolled:
        member.enrolled = True
        member.save(update_fields=["enrolled"])
    for workspace in p.actors(actor).filter(identity=member.identity, role="member"):
        inform(workspace, "enrollment", entry.pk, f"enrollment:{entry.pk}", "Program enrollment recorded")
    return entry


def progress(actor, enrollment_id, data):
    p.require_manager(actor, "programs")
    enrollment = p.locked_records(actor, "enrollment").get(pk=enrollment_id)
    if enrollment.member.identity_id == actor.identity_id:
        raise PermissionDenied
    entry = enrollment.phases.filter(approved__isnull=True).select_related("phase").first()
    if not entry:
        raise ValidationError("This enrollment has no open phase.")
    _, _, eligible = phase_progress(entry)
    approved = data["approved"] == "yes"
    if approved and not eligible:
        raise ValidationError("Progression requires all configured evidence to be complete.")
    decision = m.Progression.objects.create(
        phase_enrollment=entry, reviewer=actor, approved=approved, reason=data["reason"],
    )
    if approved:
        now = timezone.now()
        entry.approved = now
        entry.save(update_fields=["approved"])
        following = enrollment.cohort.version.phase_set.filter(position__gt=entry.phase.position).first()
        if following:
            m.PhaseEnrollment.objects.create(enrollment=enrollment, phase=following)
        else:
            enrollment.completed = now
            enrollment.save(update_fields=["completed"])
    for workspace in p.actors(actor).filter(identity=enrollment.member.identity, role="member"):
        inform(workspace, "enrollment", enrollment.pk, f"progress:{decision.pk}", "Program progression decision")
    return enrollment


def evaluate_idea(actor, idea_id, data):
    p.require_manager(actor, "innovation")
    idea = p.locked_records(actor, "idea").get(pk=idea_id)
    previous = idea.status
    if data["decision"] not in IDEA_TRANSITIONS.get(previous, ()) or idea.created_by.identity_id == actor.identity_id:
        raise ValidationError("This idea review transition is unavailable.")
    review = m.IdeaReview.objects.create(idea=idea, reviewer=actor, **{
        key: data[key] for key in ("decision", "criteria", "notes")
    })
    idea.status = review.decision
    idea.save(update_fields=["status"])
    inform(idea.created_by, "idea", idea.pk, f"idea-review:{review.pk}", "Idea review available")
    return idea, {"status": previous}, {"status": idea.status}, review.notes


def convert(actor, idea_id, data):
    p.require_manager(actor, "innovation")
    idea = p.locked_records(actor, "idea").get(pk=idea_id)
    if idea.status != m.Idea.Status.APPROVED or hasattr(idea, "project"):
        raise ValidationError("Only an approved idea without an existing project can be converted.")
    project = m.Project.objects.create(
        idea=idea, scope=actor.scope, demo=actor.identity.development_only, created_by=actor,
        title=idea.title, objectives=idea.solution, lead=data["lead"], stage=data["stage"], mentor=data.get("mentor"),
    )
    m.ProjectMember.objects.create(project=project, participant=idea.created_by, responsibility="Idea contributor")
    inform(idea.created_by, "project", project.pk, f"project:{project.pk}:created", "Idea converted to a project")
    return project

