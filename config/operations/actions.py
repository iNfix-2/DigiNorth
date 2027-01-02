from uuid import uuid4

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from config.accounts.models import Role
from config.guide.after import with_next
from config.people.access import memberships, visible_members
from config.people.models import Application, ApplicationStatus, FollowUp, Invitation, Profile, ProgramReference
from config.people.services import onboarding, record as record_people_action

from . import flyers, forms as f, models as m, policies as p, services as s
from .views import workspace_page
from .wording import DANGER, ESSENTIAL, MORE, REPORT_ORDER, form_words, plain_form
from .work_files import save_uploads

TASK_FIELDS = ("title", "description", "starts", "instructions", "deliverable", "assignee", "reviewer", "due", "priority",
               "required", "report", "depends_on", "meeting", "cohort", "enrollment", "requirement",
               "project", "milestone", "campaign", "partnership", "team_visible")
ROOT_FORMS = {
    "meeting": (m.Meeting, ("title", "description", "purpose", "meeting_type", "format", "starts", "ends",
                           "timezone_name", "location", "online_url", "audience", "homepage", "coordinators", "agenda", "summary", "minutes", "cancelled", "status")),
    "cohort": (m.Cohort, ("title", "version", "starts", "ends", "capacity", "coordinators", "status")),
    "project": (m.Project, ("title", "objectives", "stage", "lead", "mentor", "repository", "demo_url")),
    "campaign": (m.Campaign, ("title", "objectives", "audience", "location", "starts", "ends", "ambassadors", "status")),
    "partnership": (m.Partnership, ("title", "contact", "purpose", "commitments", "owner", "active")),
    "publication": (m.Publication, ("title", "kind", "body", "audience", "organisation",
                                   "eligibility", "external_url", "deadline", "published", "archived")),
    "resource": (m.ProgramResource, ("version", "title", "description", "category", "external_url", "file", "published", "archived")),
}


def outcome(instance, previous=None, current=None, reason=""):
    return instance, previous or {}, current or {}, reason


def locked(actor, kind, pk):
    return get_object_or_404(p.locked_records(actor, kind), pk=pk)


def root_choices(actor, kind):
    roles = p.actors(actor)
    ambassadors = roles.filter(role=Role.AMBASSADOR)
    choices = {
        "meeting": {"coordinators": ambassadors}, "campaign": {"ambassadors": ambassadors},
        "cohort": {"version": p.records(actor, "version").filter(active=True), "coordinators": ambassadors},
        "project": {"lead": roles, "mentor": roles, "stage": p.scoped(m.ProjectStage, actor)},
        "partnership": {"owner": roles},
    }
    return choices.get(kind, {})


def configure(workspace, request, kind, op, item):
    initial = {"token": uuid4()}
    binding = {"data": request.POST, "files": request.FILES} if request.method == "POST" else {}
    module = p.KINDS[kind]

    def plain(form_class):
        return form_class(initial=initial, **binding)

    def model(model_class, fields, choices=None, instance=None):
        return f.model_form(model_class, fields, workspace=workspace, choices=choices, instance=instance,
                            initial=initial, **binding)

    if op in ("create", "edit") and kind == "resource":
        p.require_manager(workspace, "programs")
        form = model(m.ProgramResource, ROOT_FORMS["resource"][1], {
            "version": p.records(workspace, "version"),
        }, item)
        def store(actor, data):
            p.require_manager(actor, "programs")
            record = item or m.ProgramResource(created_by=actor)
            for field in ROOT_FORMS["resource"][1]:
                setattr(record, field, data[field])
            record.created_by = actor
            record.full_clean()
            record.save()
            return outcome(record)
    elif op == "create" and kind in ("program", "stage"):
        p.require_manager(workspace, module)
        fields = ("name", "academy") if kind == "program" else ("name", "position", "completed", "incubation")
        model_class = ProgramReference if kind == "program" else m.ProjectStage
        form = model(model_class, fields)
        def store(actor, data):
            p.require_manager(actor, module)
            values = {key: data[key] for key in fields}
            if kind == "stage":
                values["demo"] = actor.identity.development_only
            row = model_class(scope=actor.scope, **values)
            row.full_clean()
            row.save()
            return outcome(row)
    elif op in ("create", "edit") and kind in ROOT_FORMS:
        p.require_manager(workspace, module)
        model_class, fields = ROOT_FORMS[kind]
        if item and kind in ("cohort", "project"):
            fields = tuple(field for field in fields if field != {"cohort": "version", "project": "stage"}[kind])
        form = model(model_class, fields, root_choices(workspace, kind), item)
        if kind == "meeting":
            form.initial.setdefault("status", m.Meeting.Status.SCHEDULED)
            form.initial.setdefault("format", m.Meeting.Format.PHYSICAL)
            form.initial.setdefault("meeting_type", "general")
            for name in ("status", "format", "meeting_type", "timezone_name"):
                form.fields[name].required = False
            form.fields["flyer"] = flyers.FlyerField(item.flyer_small_url if item else "")
            form.fields["homepage"].help_text = (
                "Anyone can see its title, flyer, description, time and place on the homepage, and everyone in this "
                "workspace gets it in the app. The online link is only shown to members.")
        def store(actor, data):
            p.require_manager(actor, module)
            if kind == "meeting":
                if data["homepage"]:  # A meeting the public can see is open to every member too.
                    data["audience"] = m.Meeting.Audience.SCOPE
                data["status"] = data.get("status") or m.Meeting.Status.SCHEDULED
                data["format"] = data.get("format") or m.Meeting.Format.PHYSICAL
                data["meeting_type"] = data.get("meeting_type") or "general"
                data["timezone_name"] = data.get("timezone_name") or "Africa/Lagos"
            record = locked(actor, kind, item.pk) if item else model_class(
                scope=actor.scope, demo=actor.identity.development_only, created_by=actor,
            )
            if kind == "meeting" and item:
                allowed = {
                    m.Meeting.Status.DRAFT: {m.Meeting.Status.DRAFT, m.Meeting.Status.SCHEDULED, m.Meeting.Status.CANCELLED},
                    m.Meeting.Status.SCHEDULED: {m.Meeting.Status.SCHEDULED, m.Meeting.Status.COMPLETED, m.Meeting.Status.CANCELLED},
                    m.Meeting.Status.COMPLETED: {m.Meeting.Status.COMPLETED, m.Meeting.Status.ARCHIVED},
                    m.Meeting.Status.CANCELLED: {m.Meeting.Status.CANCELLED, m.Meeting.Status.ARCHIVED},
                    m.Meeting.Status.ARCHIVED: {m.Meeting.Status.ARCHIVED},
                }
                requested = data.get("status") or record.status
                if requested not in allowed.get(record.status, ()):
                    raise ValidationError("This meeting status transition is unavailable.")
            was_cancelled = record.cancelled if kind == "meeting" else False
            previous = {key: str(getattr(record, key)) for key in ("status", "stage", "cancelled", "archived") if hasattr(record, key)}
            for field in fields:
                if not model_class._meta.get_field(field).many_to_many:
                    setattr(record, field, data[field])
            if kind == "meeting" and data["flyer"] is not None:  # None: no new picture. False: remove it.
                flyers.put(record, data["flyer"])
            if kind == "cohort" and record.pk and record.capacity < record.enrollments.count():
                raise ValidationError("Capacity cannot be below the current enrollment.")
            record.full_clean(exclude=["scope"] if not record.scope else None)
            record.save()
            for field in fields:
                if model_class._meta.get_field(field).many_to_many:
                    getattr(record, field).set(data[field])
            if (kind == "publication" and record.published and record.published <= timezone.now() and not record.archived
                    and not (record.kind == m.Publication.Kind.OPPORTUNITY and record.deadline and record.deadline < timezone.now())):
                recipients = p.actors(actor)
                if record.audience != "all":
                    recipients = recipients.filter(role=record.audience)
                s.broadcast(recipients, "publication", record.pk, f"publication:{record.pk}", "New community publication")
            if kind == "meeting":
                if record.status == m.Meeting.Status.CANCELLED:
                    record.cancelled = True
                elif record.cancelled:
                    record.status = m.Meeting.Status.CANCELLED
                record.full_clean(exclude=["scope"] if not record.scope else None)
                record.save()
                recipients = p.actors(actor).exclude(pk=actor.pk)
                if record.audience != m.Meeting.Audience.SCOPE:
                    from django.db.models import Q
                    recipients = recipients.filter(Q(pk__in=record.coordinators.values("pk")) |
                                                   Q(pk__in=record.registrations.values("participant")))
                if record.cancelled and not was_cancelled:
                    s.broadcast(recipients, "meeting", record.pk, f"meeting:{record.pk}:cancelled", "Meeting cancelled")
                elif not item and not record.cancelled:
                    s.broadcast(recipients, "meeting", record.pk, f"meeting:{record.pk}:scheduled", "Meeting scheduled")
            if kind == "campaign":
                recipients = p.actors(actor).filter(pk__in=record.ambassadors.values("pk"))
                s.broadcast(recipients, "campaign", record.pk, f"campaign:{record.pk}:assigned", "Campaign assignment")
            current = {key: str(getattr(record, key)) for key in previous}
            return outcome(record, previous, current)
    elif kind == "task" and op == "create":
        p.require_manager(workspace, "work")
        choices = f.task_choices(workspace)
        partnership = request.GET.get("partnership", "")
        if partnership.isascii() and partnership.isdecimal() and len(partnership) <= 18:
            initial["partnership"] = choices["partnership"].filter(pk=int(partnership)).values_list("pk", flat=True).first()
        milestone = request.GET.get("milestone", "")
        if milestone.isascii() and milestone.isdecimal() and len(milestone) <= 18:
            found = choices["milestone"].filter(pk=int(milestone)).first()
            if found:
                initial.update(milestone=found.pk, project=found.project_id, assignee=found.owner_id,
                               instructions=found.description, deliverable=found.deliverable, due=found.due)
        form = f.task_form(workspace, data=request.POST if request.method == "POST" else None,
                           files=request.FILES if request.method == "POST" else None, initial=initial)
        form.fields["status"].choices = [(value, m.Task.Status(value).label) for value in (m.Task.Status.DRAFT, m.Task.Status.ASSIGNED)]
        form.fields["attachments"] = f.WorkFilesField(required=False)
        form.initial["status"] = m.Task.Status.ASSIGNED
        def store(actor, data):
            row = s.create_task(actor, data)
            return outcome(row, current={"status": row.status, "assignee": row.assignee_id,
                                         "reviewer": row.reviewer_id, "due": row.due.isoformat() if row.due else ""})
    elif kind == "task" and op in ("edit", "deadline", "submit", "review", "start", "progress",
                                    "cancel", "archive", "publish", "reassign", "blocker", "resolve"):
        form, store = configure_task(workspace, item, op, plain, model)
    elif kind in ("meeting", "cohort") and op == "coordination":
        allowed = p.can_coordinate(workspace, item) if kind == "meeting" else (
            workspace.role == Role.AMBASSADOR or p.can_manage(workspace, "programs")
        )
        if not allowed:
            raise PermissionDenied
        form = model(m.CoordinationNote, ("category", "notes"))
        form.fields["evidence"] = f.evidence_field()
        def store(actor, data):
            row = locked(actor, kind, item.pk)
            if kind == "meeting" and not p.can_coordinate(actor, row):
                raise PermissionDenied
            if kind == "cohort" and not (actor.role == Role.AMBASSADOR or p.can_manage(actor, "programs")):
                raise PermissionDenied
            note = m.CoordinationNote.objects.create(**{kind: row}, author=actor, category=data["category"], notes=data["notes"])
            s.evidence(data["evidence"], coordination=note)
            if data["category"] == "escalation":
                recipients = p.actors(actor).filter(role=Role.MANAGEMENT,
                    people_grants__capability=p.GRANTS["meetings" if kind == "meeting" else "programs"])
                s.broadcast(recipients, kind, row.pk, f"coordination:{note.pk}", "Coordination issue escalated")
            return outcome(row, current={"note": note.pk, "category": note.category})
    elif kind == "publication" and op == "acknowledge":
        if workspace.role == Role.MANAGEMENT or not p.records(workspace, "publication").filter(pk=item.pk).exists():
            raise PermissionDenied
        form = plain(f.TokenForm)
        def store(actor, data):
            row = locked(actor, "publication", item.pk)
            m.PublicationAcknowledgement.objects.get_or_create(publication=row, user=actor)
            return outcome(row, current={"acknowledged": actor.pk})
    elif kind == "publication" and op == "referral":
        p.require_manager(workspace, "community")
        if item.kind != m.Publication.Kind.OPPORTUNITY:
            raise Http404
        form = model(m.Referral, ("member", "outcome"), {"member": memberships(workspace)})
        def store(actor, data):
            p.require_manager(actor, "community")
            row = locked(actor, kind, item.pk)
            referral = m.Referral.objects.create(opportunity=row, member=data["member"], actor=actor, outcome=data["outcome"])
            return outcome(row, current={"referral": referral.pk})
    elif kind == "meeting" and op in ("register", "respond", "invite", "attendance", "decision", "action-task"):
        meeting = item
        if op == "register":
            form = plain(f.TokenForm)
        elif op == "respond":
            if not meeting.registrations.filter(participant=workspace).exists():
                raise PermissionDenied
            form = plain(f.MeetingResponseForm)
            form.fields["response"].choices = [(value, label) for value, label in m.Registration.Response.choices
                                               if value != m.Registration.Response.PENDING]
        elif op == "invite":
            p.require_manager(workspace, "meetings")
            form = plain(f.RegistrationForm)
            invited = set(meeting.registrations.values_list("participant", flat=True))
            form.fields["participant"].queryset = p.actors(workspace)
            form.fields["participant"].label_from_instance = lambda actor: p.assignee_name(actor) + (" · already invited" if actor.pk in invited else "")
        elif op == "attendance":
            if not p.can_coordinate(workspace, meeting):
                raise PermissionDenied
            people = list(meeting.registrations.select_related("participant__identity__user", "attendance").order_by("pk"))
            form = f.MeetingAttendanceForm(initial=initial, registrations=people, **binding)
        elif op == "decision":
            p.require_manager(workspace, "meetings")
            form = plain(f.DecisionForm)
        else:
            p.require_manager(workspace, "meetings")
            p.require_manager(workspace, "work")
            # Meeting decision links historically supplied instructions only.
            # Keep them compatible with the required task description while
            # retaining the clearer Work Assignment form contract.
            if request.method == "POST" and not request.POST.get("description") and request.POST.get("instructions"):
                action_data = request.POST.copy()
                action_data["description"] = action_data["instructions"]
                binding = {"data": action_data, "files": request.FILES}
            form = model(m.Task, tuple(field for field in TASK_FIELDS if field != "meeting"), {
                key: value for key, value in f.task_choices(workspace).items() if key != "meeting"
            })
            form.fields["description"].required = True
            form.fields["decision"] = forms.ModelChoiceField(queryset=meeting.decisions.filter(task__isnull=True))
            form.fields["decision"].label_from_instance = lambda decision: decision.text[:120]
            form.order_fields(["decision"])
        def store(actor, data):
            row = locked(actor, "meeting", meeting.pk)
            if row.cancelled:
                raise ValidationError("This meeting is cancelled.")
            after = {}
            if op in ("decision", "invite", "action-task"):
                p.require_manager(actor, "meetings")
            if op == "register":
                if row.starts <= timezone.now():
                    raise ValidationError("This meeting has already started.")
                registration, _ = m.Registration.objects.get_or_create(meeting=row, participant=actor, defaults={"expected": True})
                registration.confirmed = True
                registration.response = m.Registration.Response.ACCEPTED
                registration.responded = timezone.now()
                registration.save(update_fields=["confirmed", "response", "responded"])
            elif op == "respond":
                registration = get_object_or_404(row.registrations, participant=actor)
                registration.response = data["response"]
                registration.confirmed = data["response"] == m.Registration.Response.ACCEPTED
                registration.responded = timezone.now()
                registration.save(update_fields=["response", "confirmed", "responded"])
            elif op == "invite":
                for participant in data["participant"]:
                    registration, _ = m.Registration.objects.get_or_create(meeting=row, participant=participant)
                    registration.expected = data["expected"]
                    registration.save(update_fields=["expected"])
                    s.inform(participant, "meeting", row.pk, f"meeting:{row.pk}:invited", "Meeting invitation")
                after = {"invited": [participant.pk for participant in data["participant"]]}
            elif op == "attendance":
                if not p.can_coordinate(actor, row):
                    raise PermissionDenied
                if row.starts > timezone.now():
                    raise ValidationError("Attendance can be recorded once the meeting starts.")
                marked = {registration: data.get(f"present_{registration.pk}") for registration in row.registrations.all()}
                for registration, answer in marked.items():
                    if answer:
                        m.Attendance.objects.update_or_create(registration=registration,
                                                              defaults={"present": answer == "yes", "actor": actor})
                after = {"attendance": {str(registration.pk): answer for registration, answer in marked.items() if answer}}
            elif op == "decision":
                decision = m.Decision.objects.create(meeting=row, actor=actor, text=data["text"], published=data["published"])
                after = {"decision": decision.pk, "published": decision.published}
            else:
                decision = get_object_or_404(row.decisions, pk=data["decision"].pk)
                task = s.create_task(actor, {key: value for key, value in data.items() if key != "decision"}, decision)
                after = {"task": task.pk, "decision": decision.pk}
            return outcome(row, current=after)
    elif kind == "catalog" and op == "apply":
        if workspace.role != Role.MEMBER:
            raise PermissionDenied
        form = model(Application, ("statement",))
        def store(actor, data):
            version = locked(actor, "catalog", item.pk)
            member = memberships(actor).filter(identity=actor.identity, status="active").first()
            if member is None:
                raise ValidationError("An active membership is needed to apply.")
            if m.Enrollment.objects.filter(member__identity=actor.identity, cohort__version__program=version.program,
                                           completed__isnull=True).exists():
                raise ValidationError("You're already enrolled in this program, so there's no need to apply.")
            profile = Profile.objects.filter(identity=actor.identity).defer("photo").first() or Profile(identity=actor.identity)
            steps = onboarding(member, profile, actor.scope)["steps"]
            if any(step["required"] and step["available"] and not step["done"] for step in steps):
                raise ValidationError("Complete the required People onboarding steps before applying.")
            applications = Application.objects.filter(applicant=actor.identity, program=version.program)
            if applications.exclude(status=ApplicationStatus.DRAFT).exists():
                raise ValidationError("An application is already on record for this program.")
            application = applications.filter(status=ApplicationStatus.DRAFT).order_by("-pk").first()
            if application is None:
                application = Application(applicant=actor.identity, program=version.program)
            application.statement = data["statement"]
            application.status, application.submitted = ApplicationStatus.SUBMITTED, timezone.now()
            application.save()
            record_people_action(actor, "application", application.pk,
                                 previous={"status": ApplicationStatus.DRAFT},
                                 current={"status": application.status})
            return outcome(version, current={"application": application.pk})
    elif kind == "version" and op in ("create", "track", "phase", "requirement", "version-status"):
        p.require_manager(workspace, "programs")
        if op == "create":
            form = model(m.ProgramVersion, ("program", "number", "objectives", "eligibility", "active"), {
                "program": ProgramReference.objects.filter(scope=workspace.scope),
            })
        elif op == "version-status":
            form = plain(f.ReasonForm)
            form.fields["active"] = forms.BooleanField(required=False, initial=item.active, label="Available for new enrollment and applications")
        elif op == "track":
            form = model(m.Track, ("name",))
        elif op == "phase":
            form = model(m.Phase, ("name", "position"))
        else:
            form = model(m.PhaseRequirement, ("phase", "title", "instructions", "weight", "meeting"),
                         {"phase": item.phase_set.all(), "meeting": p.records(workspace, "meeting")})
        def store(actor, data):
            p.require_manager(actor, "programs")
            values = {key: value for key, value in data.items() if key != "token"}
            if op == "create":
                row = m.ProgramVersion(demo=actor.identity.development_only, **values)
                row.full_clean()
                row.save()
            else:
                row = locked(actor, "version", item.pk)
                if op == "version-status":
                    previous = row.active
                    row.active = data["active"]
                    row.save(update_fields=["active"])
                    return outcome(row, {"active": previous}, {"active": row.active}, data["reason"])
                if m.Enrollment.objects.filter(cohort__version=row).exists():
                    raise ValidationError("Create a new version to change a program with enrollment history.")
                if op == "track":
                    child = m.Track(version=row, **values)
                elif op == "phase":
                    child = m.Phase(version=row, **values)
                else:
                    if values["weight"] < 1:
                        raise ValidationError("Requirement weight must be positive.")
                    child = m.PhaseRequirement(**values)
                child.full_clean()
                child.save()
            return outcome(row)
    elif kind == "cohort" and op == "enroll":
        p.require_manager(workspace, "programs")
        form = model(m.Enrollment, ("member", "application", "track"), {
            "member": memberships(workspace).filter(status="active"),
            "application": p.available_applications(workspace).filter(program=item.version.program),
            "track": item.version.track_set.all(),
        })
        store = lambda actor, data: outcome(s.enroll(actor, item.pk, data))
    elif kind == "enrollment" and op == "progress":
        p.require_manager(workspace, "programs")
        form = plain(f.ProgressionForm)
        store = lambda actor, data: outcome(s.progress(actor, item.pk, data), current={"approved": data["approved"] == "yes"}, reason=data["reason"])
    elif kind == "idea" and op in ("create", "revise", "evaluate", "convert"):
        if op in ("evaluate", "convert"):
            p.require_manager(workspace, "innovation")
        elif workspace.role == Role.MANAGEMENT or (item and item.created_by_id != workspace.pk):
            raise PermissionDenied
        if op == "evaluate":
            form = plain(f.IdeaReviewForm)
            form.fields["decision"].choices = [(value, m.Idea.Status(value).label) for value in s.IDEA_TRANSITIONS.get(item.status, ())]
            store = lambda actor, data: s.evaluate_idea(actor, item.pk, data)
        elif op == "convert":
            form = model(m.Project, ("lead", "stage", "mentor"), {
                key: value for key, value in root_choices(workspace, "project").items()
            })
            store = lambda actor, data: outcome(s.convert(actor, item.pk, data))
        else:
            fields = ("title", "problem", "solution", "audience", "relevance", "resources", "skills", "duration", "commitment")
            form = model(m.Idea, fields, instance=item)
            form.fields["submit"] = forms.BooleanField(required=False, label="Submit for review")
            form.fields["evidence"] = f.evidence_field()
            def store(actor, data):
                row = locked(actor, "idea", item.pk) if item else m.Idea(
                    scope=actor.scope, demo=actor.identity.development_only, created_by=actor,
                )
                if row.created_by_id != actor.pk or row.status not in (m.Idea.Status.DRAFT, m.Idea.Status.CLARIFY):
                    raise PermissionDenied
                old = row.status
                for key in fields:
                    setattr(row, key, data[key])
                if data["submit"]:
                    row.status, row.submitted = m.Idea.Status.SUBMITTED, timezone.now()
                row.save()
                s.evidence(data["evidence"], idea=row)
                return outcome(row, {"status": old}, {"status": row.status})
    elif kind == "project" and op == "project-update":
        form = model(m.ProjectUpdate, ("category", "notes"))
        def store(actor, data):
            row = locked(actor, "project", item.pk)
            update = m.ProjectUpdate.objects.create(project=row, author=actor, category=data["category"], notes=data["notes"])
            return outcome(row, current={"update": update.pk, "category": update.category})
    elif kind == "project" and op in ("team", "end-team", "milestone", "milestone-review", "stage"):
        p.require_manager(workspace, "innovation")
        roles = p.actors(workspace)
        if op == "team":
            form = model(m.ProjectMember, ("participant", "responsibility"), {"participant": roles})
        elif op == "end-team":
            form = plain(f.ReasonForm)
            form.fields["membership"] = forms.ModelChoiceField(queryset=item.roster.filter(ended__isnull=True).select_related("participant__identity__user"))
            form.fields["membership"].label_from_instance = lambda member: p.actor_name(member.participant)
        elif op == "milestone":
            form = model(m.Milestone, ("title", "description", "owner", "due", "deliverable"), {"owner": roles})
        elif op == "milestone-review":
            form = plain(f.ProgressionForm)
            form.fields["milestone"] = forms.ModelChoiceField(queryset=item.milestones.filter(approved=False))
            form.fields["milestone"].label_from_instance = lambda milestone: milestone.title
        else:
            form = plain(f.ReasonForm)
            form.fields["stage"] = forms.ModelChoiceField(queryset=p.scoped(m.ProjectStage, workspace))
        def store(actor, data):
            p.require_manager(actor, "innovation")
            row = locked(actor, "project", item.pk)
            values = {key: value for key, value in data.items() if key != "token"}
            if op == "team":
                member, _ = m.ProjectMember.objects.get_or_create(
                    project=row, participant=data["participant"], ended=None, defaults={"responsibility": data["responsibility"]},
                )
                s.inform(member.participant, "project", row.pk, f"project-member:{member.pk}", "Project assignment")
            elif op == "end-team":
                member = get_object_or_404(row.roster, pk=data["membership"].pk, ended__isnull=True)
                member.ended = timezone.now()
                member.save(update_fields=["ended"])
            elif op == "milestone":
                milestone = m.Milestone.objects.create(project=row, **values)
                s.inform(milestone.owner, "project", row.pk, f"milestone:{milestone.pk}", "Project milestone assigned")
            elif op == "milestone-review":
                milestone = get_object_or_404(row.milestones, pk=data["milestone"].pk, approved=False)
                milestone.approved = data["approved"] == "yes"
                milestone.outcome = data["reason"]
                milestone.save(update_fields=["approved", "outcome"])
            else:
                old = row.stage_id
                row.stage = data["stage"]
                row.save(update_fields=["stage"])
                return outcome(row, {"stage": old}, {"stage": row.stage_id}, data["reason"])
            return outcome(row, current={"operation": op}, reason=data.get("reason", ""))
    elif kind == "campaign" and op in ("outreach", "verify", "campaign-invite"):
        if op in ("outreach", "campaign-invite"):
            if workspace.role != Role.AMBASSADOR or not item.ambassadors.filter(pk=workspace.pk).exists():
                raise PermissionDenied
            if op == "campaign-invite":
                form = plain(f.TokenForm)
                form.fields["email"] = forms.EmailField()
            else:
                form = model(m.Outreach, ("title", "occurred", "notes", "engagements", "member", "follow_up"), {
                    "member": visible_members(workspace),
                    "follow_up": FollowUp.objects.filter(assignment__ambassador=workspace, assignment__active=True),
                })
                form.fields["evidence"] = f.evidence_field()
        else:
            p.require_manager(workspace, "community")
            form = plain(f.ReasonForm)
            form.fields["activity"] = forms.ModelChoiceField(queryset=item.activities.filter(verified=False))
            form.fields["activity"].label_from_instance = lambda activity: activity.title
        def store(actor, data):
            campaign = locked(actor, "campaign", item.pk)
            if op in ("outreach", "campaign-invite"):
                if actor.role != Role.AMBASSADOR or not campaign.ambassadors.filter(pk=actor.pk).exists():
                    raise PermissionDenied
                if op == "campaign-invite":
                    email = data["email"].lower()
                    if actor.identity.development_only and not email.endswith(".test"):
                        raise ValidationError("Use a synthetic .test address in the demo workspace.")
                    invitation, _ = Invitation.objects.get_or_create(
                        email=email, scope=actor.scope, defaults={"invited_by": actor},
                    )
                    if invitation.invited_by.identity.development_only != actor.identity.development_only:
                        raise ValidationError("This invitation is unavailable in the current workspace.")
                    relation, _ = m.CampaignInvitation.objects.get_or_create(
                        campaign=campaign, invitation=invitation, defaults={"recorded_by": actor},
                    )
                    return outcome(campaign, current={"invitation": relation.pk})
                if data["occurred"] > timezone.now():
                    raise ValidationError("Record outreach after it occurs.")
                if data["follow_up"] and (not data["member"] or data["follow_up"].assignment.member_id != data["member"].pk):
                    raise ValidationError("The follow-up must belong to the selected member.")
                activity = m.Outreach.objects.create(campaign=campaign, ambassador=actor, **{
                    key: data[key] for key in ("title", "occurred", "notes", "engagements", "member", "follow_up")
                })
                s.evidence(data["evidence"], outreach=activity)
            else:
                p.require_manager(actor, "community")
                activity = get_object_or_404(campaign.activities, pk=data["activity"].pk, verified=False)
                activity.verified = True
                activity.save(update_fields=["verified"])
            return outcome(campaign, current={"activity": activity.pk, "verified": activity.verified}, reason=data.get("reason", ""))
    else:
        raise Http404
    return form, store



# Week 1 is a member's first piece of work. Every hand-in so far came back for changes, so nobody had reached "done"
# and one of them never returned. The review keeps the same three decisions; Week 1 offers approval first, with the
# suggestion written in the feedback, which the member now sees on approved work too.
WEEK1_DECISIONS = {
    m.Task.Status.APPROVED: "Approve it, with one suggestion in your feedback",
    m.Task.Status.REVISION: "Ask for one change",
    m.Task.Status.REVIEW: "Keep it under review for now",
}


def week1_review(form, task):
    name = (task.assignee.identity.user.first_name or "").strip() or "They"
    status = form.fields["status"]
    order = [choice for choice in WEEK1_DECISIONS if choice in dict(status.choices)]
    status.choices = [(choice, WEEK1_DECISIONS[choice]) for choice in order]
    status.help_text = ("Week 1 is a first step. If all three parts are there and they're in the member's own words, approve "
                        "it. Ask for a change only when a part is missing or isn't theirs.")
    form.fields["feedback"].label = f"Your feedback for {name}"
    form.fields["feedback"].help_text = (f"One thing that's good about it, and one suggestion. {name} sees this whether you "
                                         "approve it or ask for a change.")


def configure_task(workspace, task, op, plain, model):
    management = op in {"edit", "deadline", "cancel", "archive", "publish", "reassign", "resolve"}
    if management:
        if not p.can_manage_task(workspace, task):
            raise PermissionDenied
    elif op == "review":
        if not p.can_review(workspace, task):
            raise PermissionDenied
    elif task.assignee_id != workspace.pk:
        raise PermissionDenied

    editable = ("title", "description", "instructions", "deliverable", "starts", "priority")
    if op == "review":
        form = plain(f.ReviewForm)
        form.initial["version"] = task.submissions.order_by("-version").values_list("version", flat=True).first()
        form.fields["status"].choices = [(status, status.label) for status in s.WORK_TRANSITIONS.get(task.status, ())]
        if task.title.lower().startswith("week 1"):
            week1_review(form, task)
        return form, lambda actor, data: s.review(actor, task.pk, data)
    if op == "submit":
        form = plain(f.SubmissionForm)
        if task.report:
            form.fields["title"].required = True
            form.fields["notes"].label = "Activity summary"
            for key in ("period_start", "period_end"):
                form.fields[key] = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
            for key in ("achievements", "challenges", "next_actions"):
                form.fields[key] = forms.CharField(required=False, max_length=5000, widget=forms.Textarea)
        return form, lambda actor, data: s.submit(actor, task.pk, data)
    if op == "edit":
        form = model(m.Task, editable, instance=task)
        form.fields["attachments"] = f.WorkFilesField(required=False)
    elif op == "deadline":
        form = model(m.Task, ("due",), instance=task)
        form.fields["reason"] = forms.CharField(max_length=3000, widget=forms.Textarea)
    else:
        form = plain(f.ReasonForm)
        if op in ("start", "publish", "progress", "archive"):
            form.fields["reason"].required = False
            form.fields["reason"].label = "Optional note"
        if op == "progress":
            form.fields["progress"] = forms.IntegerField(min_value=0, max_value=100, initial=task.progress)
        if op == "blocker":
            form.fields["title"] = forms.CharField(max_length=160)
            form.fields["reason"].label = "Description"
            form.fields["impact"] = forms.CharField(required=False, max_length=3000, widget=forms.Textarea)
        if op in ("resolve", "reassign"):
            roles = p.assignees(workspace) if op == "reassign" else p.work_actors(workspace)
            if op == "reassign":
                if task.reviewer_id:
                    roles = roles.exclude(identity=task.reviewer.identity)
                if task.report:
                    roles = roles.filter(role=Role.AMBASSADOR)
            form.fields["owner"] = forms.ModelChoiceField(queryset=roles, label="Responsible person")
            form.fields["owner"].label_from_instance = p.actor_name
        if op == "resolve":
            form.fields["blocker"] = forms.ModelChoiceField(queryset=task.blockers.filter(resolved__isnull=True))
            form.fields["blocker"].label_from_instance = lambda row: row.title or row.description[:100]

    def store(actor, data):
        row = locked(actor, "task", task.pk)
        if management:
            if not p.can_manage_task(actor, row):
                raise PermissionDenied
        elif row.assignee_id != actor.pk:
            raise PermissionDenied
        return change_task(row, actor, op, data, editable)

    return form, store


def change_task(row, actor, op, data, editable):
    status = m.Task.Status
    before = {"status": row.status, "assignee": row.assignee_id, "progress": row.progress}
    after = {}
    reason = data.get("reason", "")
    if op == "edit" and row.status not in (status.APPROVED, status.CANCELLED, status.ARCHIVED):
        if data["starts"] and row.due and data["starts"] > row.due:
            raise ValidationError("The start must be on or before the deadline.")
        for field in editable:
            setattr(row, field, data[field])
        save_uploads(data["attachments"], task=row)
        after["edited_fields"] = list(editable)
    elif op == "deadline" and row.status not in (status.APPROVED, status.CANCELLED, status.ARCHIVED):
        if data["due"] == row.due or (row.starts and data["due"] < row.starts):
            raise ValidationError("Choose a different deadline on or after the start date.")
        before["due"], after["due"] = (row.due.isoformat() if row.due else ""), data["due"].isoformat()
        row.due = data["due"]
        s.inform(row.assignee, "task", row.pk, f"task:{row.pk}:deadline:{data['token']}", "Task deadline changed")
    elif op in ("start", "progress") and row.status in m.Task.ACCEPTS_WORK:
        if row.starts and row.starts > timezone.now():
            raise ValidationError("This task has not reached its start time.")
        if row.status == status.ASSIGNED:
            row.status = status.PROGRESS
        elif op == "start":
            raise ValidationError("This task has already started.")
        if op == "progress":
            row.progress = data["progress"]
    elif op == "blocker" and row.status in m.Task.ACCEPTS_WORK:
        blocker = m.Blocker.objects.create(task=row, opened_by=actor, description=reason,
                                           title=data["title"], impact=data["impact"])
        after["blocker"] = blocker.pk
        managers = p.work_actors(actor).filter(people_grants__capability=p.GRANTS["work"])
        managers = managers.filter(role=Role.MANAGEMENT) | managers.filter(pk=row.created_by_id, role=Role.AMBASSADOR)
        for recipient in managers:
            s.inform(recipient, "task", row.pk, f"blocker:{blocker.pk}:opened", "Work blocker reported")
        reason = ""
    elif op == "resolve":
        blocker = get_object_or_404(row.blockers.select_for_update(), pk=data["blocker"].pk, resolved__isnull=True)
        if not p.work_actors(actor).filter(pk=data["owner"].pk).exists():
            raise ValidationError("Choose an eligible responsible person.")
        blocker.owner, blocker.resolution, blocker.resolved = data["owner"], reason, timezone.now()
        blocker.save(update_fields=["owner", "resolution", "resolved"])
        after["resolved_blocker"] = blocker.pk
        s.inform(blocker.opened_by, "task", row.pk, f"blocker:{blocker.pk}:resolved", "Work blocker resolved")
        reason = ""
    elif op == "publish" and row.status == status.DRAFT:
        if (not p.assignees(actor).filter(pk=row.assignee_id).exists()
                or (row.reviewer_id and not p.reviewers(actor).filter(pk=row.reviewer_id).exists())):
            raise ValidationError("The assignee or reviewer is no longer eligible.")
        row.status, row.assigned, row.assigned_by = status.ASSIGNED, timezone.now(), actor
    elif op == "cancel" and row.status not in (status.APPROVED, status.CANCELLED, status.ARCHIVED):
        row.status = status.CANCELLED
    elif op == "archive" and row.status in (status.APPROVED, status.CANCELLED):
        row.status = status.ARCHIVED
    elif (op == "reassign" and row.status in (status.DRAFT, status.ASSIGNED, status.PROGRESS)
          and not row.submissions.exists() and not row.enrollment_id):
        target = data["owner"]
        if (target.pk == row.assignee_id or (row.reviewer_id and target.identity_id == row.reviewer.identity_id)
                or not p.assignees(actor).filter(pk=target.pk).exists()
                or (row.report and target.role != Role.AMBASSADOR)):
            raise ValidationError("Choose a different eligible assignee.")
        before["assigned"] = row.assigned.isoformat() if row.assigned else None
        before["assigned_by"] = row.assigned_by_id
        row.assignee, row.progress = target, 0
        if row.status != status.DRAFT:
            row.status, row.assigned, row.assigned_by = status.ASSIGNED, timezone.now(), actor
    else:
        raise ValidationError("This change is unavailable for the current task state.")
    row.save()
    if op in ("publish", "reassign") and row.status == status.ASSIGNED:
        title = "New task assignment" if op == "publish" else "Task reassigned"
        s.inform(row.assignee, "task", row.pk, f"task:{row.pk}:{op}:{data['token']}", title)
    return outcome(row, before, {**after, "status": row.status, "assignee": row.assignee_id, "progress": row.progress}, reason)


@workspace_page
@require_http_methods(["GET", "POST"])
def action(request, context, kind, op, pk=0):
    if kind not in p.KINDS:
        raise Http404
    actor = context["workspace"]
    if not pk and op != "create":
        raise Http404
    if op == "create" and pk:
        raise Http404
    item = get_object_or_404(p.records(actor, kind), pk=pk) if pk else None
    form, callback = configure(actor, request, kind, op, item)
    plain_form(form, kind)
    heading, button, done = form_words(kind, op)
    is_report = kind == "task" and item and item.report and op in ("submit", "review")
    if is_report:
        heading = f"{op.capitalize()} activity report"
    if request.method == "POST" and form.is_valid():
        try:
            result = s.transact(actor, form.cleaned_data["token"], f"{kind}_{op}", lambda actual: callback(actual, form.cleaned_data))
        except ValidationError as error:
            form.add_error(None, error.messages)
        except IntegrityError:
            form.add_error(None, "A conflicting update was saved. Review the latest record and try again.")
        else:
            if kind == "idea" and "submit" in form.cleaned_data:
                done = "Idea submitted for review." if form.cleaned_data["submit"] else "Draft saved."
            if isinstance(result, m.Enrollment):
                landing = ("enrollment", result)
            elif isinstance(result, m.Project):
                landing = ("project", result)
            elif item or result:
                landing = (kind, item or result)
            else:
                landing = (None, None)
            messages.success(request, with_next(actor, kind, op, *landing, done))
            if landing[1] is not None:
                return redirect("operations:detail", kind=landing[0], pk=landing[1].pk)
            return redirect("operations:index", module=p.KINDS[kind])
    module = p.KINDS[kind]
    essential = () if is_report else ESSENTIAL.get((kind, op), ())
    form.order_fields(REPORT_ORDER if is_report else essential)
    shown = form.visible_fields()
    if kind == "idea" and "submit" in form.fields:
        shown = [field for field in shown if field.name != "submit"]
    if essential:
        shown = [field for field in shown if field.name in essential or has_choices(field)]
    extra = [field for field in shown if field.name not in essential] if essential else []
    return render(request, "operations/form.html", {
        **context, "active_nav": p.MODULES[module], "module": module, "form": form,
        "heading": heading, "intro": str(item) if item else "", "button": button, "danger": (kind, op) in DANGER,
        "fields": [field for field in shown if field not in extra], "extra_fields": extra, "more_hint": MORE.get((kind, op), ""),
        "more_open": bool(item) or any(field.errors or field.value() not in (None, "", False, [], field.field.initial) for field in extra),
        "attendance": op == "attendance", "can_draft": kind == "idea" and "submit" in form.fields, "submission": submitted_work(item) if kind == "task" and op == "review" else None,
        "idea": item if kind == "idea" and op == "evaluate" else None,
        "confirmation": {
            "cancel": "Confirm cancellation. The assignee will no longer be able to submit work.",
            "archive": "Confirm that this task is ready to archive.",
            "reassign": "Confirm the new assignee. The current assignee will lose access to private work details.",
        }.get(op) if kind == "task" else None,
        "task_assignment_form": "report" in form.fields,
        "stepped": op == "create" and bool(extra), "draft_key": f"{kind}-create",
        "back": reverse("operations:detail", args=[kind, pk]) if pk else reverse("operations:index", args=[module]),
        "back_label": f"Back to {str(item) if item else p.MODULES[module]}",
    })


def has_choices(field):
    """Leave out a list that has nothing to pick from."""
    queryset = getattr(field.field, "queryset", None)
    return queryset is None or field.field.required or queryset.exists()


def submitted_work(task):
    """What the reviewer is deciding on, shown above the review form."""
    row = task.submissions.order_by("-version").first()
    if row is None:
        return None
    parts = (("Comments", row.comments), ("Achievements", row.achievements), ("Challenges", row.challenges), ("Next actions", row.next_actions))
    return {"row": row, "parts": [part for part in parts if part[1]], "files": row.files.defer("data")}
