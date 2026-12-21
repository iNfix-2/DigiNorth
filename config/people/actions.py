from uuid import uuid4

from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from config.accounts.models import EmailIdentity, Role
from config.operations.wording import plain_form

from . import forms as f, models as m, selectors as s, services as service
from .access import assignments, memberships, require
from .invitations import (prepare_appointment_send, provider_message_id, sanitise_mail_error,
                          send_appointment_email, transmission_is_uncertain)
from .views import people_view, profile_for, tab_url


# The button on each form and the message after saving.
WORDS = {
    "profile": ("Save my details", "Your details are saved."), "photo": ("Save photo", "Your photo is updated."),
    "case-new": ("Create case", "Support case created."), "case-update": ("Save update", "Support case updated."),
    "follow-new": ("Schedule follow-up", "Follow-up scheduled."), "follow-edit": ("Save new time", "Follow-up updated."),
    "follow-outcome": ("Save outcome", "Outcome saved."), "support-status": ("Save status", "Support status updated."),
    "member-edit": ("Save changes", "Membership updated."), "assign": ("Save ambassador", "Ambassador updated."),
    "assignment-end": ("End support", "Ambassador support ended."), "invite": ("Save invitation", "Invitation saved as a draft."),
    "appoint": ("Create appointment", "Appointment saved."), "appointment-update": ("Save change", "Appointment updated."),
    "decision": ("Save decision", "Decision saved."), "requirement-review": ("Save review", "Onboarding review saved."),
}
PROFILE_PARTS = {"location": "Add your name and location", "education": "Add your education", "interests": "Tell us your interests"}
LOCAL_TIME = "Times are Nigerian time."
APPOINTMENT_UNSENT = "The appointment is saved, but the email could not be sent. To send a new one, revoke it and appoint them again."
# Where the link at the top of a form leads, by the address it goes back to.
BACK = (("/member/", "Back to this member"), ("/record/case/", "Back to this case"), ("/record/followup/", "Back to this follow-up"),
        ("/record/application/", "Back to this application"), ("/record/appointment/", "Back to this appointment"), ("tab=appointments", "Back to appointments"))
INTROS = {
    "profile": "Only your name is required. Adding your location completes your profile.",
    "follow-new": LOCAL_TIME, "follow-edit": LOCAL_TIME,
    "appoint": "They will get an email to accept the role. Nothing changes until they do.",
    "invite": "This saves a draft only. Nothing is sent yet.",
    "assignment-end": "The member and the ambassador will both be told.",
}


@people_view
@require_http_methods(["GET", "POST"])
def action(request, context, kind, pk):
    workspace = context["workspace"]
    binding = (request.POST, request.FILES) if request.method == "POST" else ()
    args = {"initial": {"token": uuid4()}}
    if kind in ("profile", "photo"):
        require(workspace, Role.MEMBER)
        if pk:
            raise Http404
        profile = profile_for(workspace)
        if kind == "profile":
            user = workspace.identity.user
            form = f.ProfileForm(*binding, instance=profile, initial={
                "first_name": user.first_name, "last_name": user.last_name,
            })
            field = request.GET.get("field")
            groups = {"location": {"first_name", "last_name", "location"},
                      "education": {"institution", "department", "academic_level", "education"},
                      "interests": {"interests"}}
            if field in groups:
                for key in tuple(form.fields):
                    if key not in groups[field]:
                        del form.fields[key]
        else:
            form = f.PhotoForm(*binding)
            if not context["has_photo"]:
                form.fields["remove"].widget = forms.HiddenInput()

        def save(actor, token):
            require(actor, Role.MEMBER)
            identity = EmailIdentity.objects.select_for_update().get(pk=actor.identity_id)
            locked, _ = m.Profile.objects.get_or_create(identity=identity)
            if kind == "photo":
                locked.photo = form.cleaned_data["photo"]
                locked.save(update_fields=["photo", "updated"])
            else:
                member = memberships(actor).filter(identity=actor.identity).first()
                before = service.onboarding(member, locked, actor.scope)
                data = form.cleaned_data
                for field, value in data.items():
                    if field not in ("first_name", "last_name"):
                        setattr(locked, field, value)
                locked.save(update_fields=["updated", *(field for field in data if field not in ("first_name", "last_name"))])
                user = identity.user
                names = {key: data[key] for key in ("first_name", "last_name") if key in data}
                for key, value in names.items():
                    setattr(user, key, value)
                if names:
                    user.save(update_fields=names)
                after = service.onboarding(member, locked, actor.scope)
                if member:
                    previous_steps = {step["id"]: step["done"] for step in before["steps"]}
                    for step in after["steps"]:
                        if step["field"] and step["done"] != previous_steps.get(step["id"], False):
                            records = m.RequirementCompletion.objects.filter(member=member, requirement_id=step["id"])
                            if step["done"]:
                                records.get_or_create(member=member, requirement_id=step["id"],
                                                      defaults={"actor": actor, "version": step["version"]})
                            else:
                                records.delete()
                if member and before["percent"] != after["percent"]:
                    service.record(actor, "onboarding_progress", member.pk,
                                   previous={"percent": before["percent"]}, current={"percent": after["percent"]})

        title = PROFILE_PARTS.get(request.GET.get("field"), "Edit my details") if kind == "profile" else "Change my photo"
        target = reverse("people:index")
    elif kind in ("case-new", "case-update", "follow-new", "follow-edit", "follow-outcome", "support-status"):
        require(workspace, Role.AMBASSADOR)
        title, form, target, save = support_action(workspace, kind, pk, binding, args)
    elif kind in ("member-edit", "assign", "assignment-end", "invite", "appoint", "appointment-update", "decision", "requirement-review"):
        require(workspace, Role.MANAGEMENT)
        title, form, target, save = management_action(workspace, kind, pk, binding, args)
    else:
        raise Http404
    if request.method == "POST" and form.is_valid():
        try:
            result = service.run_action(workspace, kind, form.cleaned_data.get("token"), save)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            if kind == "appoint" and result:
                appointment = result
                with transaction.atomic():
                    appointment = m.Appointment.objects.select_for_update().get(pk=appointment.pk)
                    raw = prepare_appointment_send(appointment)
                    appointment.delivery_attempts += 1
                    appointment.email_status = m.Invitation.EmailStatus.SENDING
                    appointment.delivery_error = ""
                    appointment.save(update_fields=["token_hash", "expires_at", "delivery_attempts", "email_status", "delivery_error"])
                try:
                    response = send_appointment_email(appointment, raw)
                except Exception as error:
                    appointment.email_status = (m.Invitation.EmailStatus.UNCERTAIN if transmission_is_uncertain(error)
                                                else m.Invitation.EmailStatus.FAILED)
                    appointment.delivery_error = sanitise_mail_error(error)
                    appointment.save(update_fields=["email_status", "delivery_error"])
                    messages.error(request, APPOINTMENT_UNSENT)
                else:
                    message_id = provider_message_id(response)
                    if message_id:
                        appointment.email_status = m.Invitation.EmailStatus.SENT
                        appointment.provider_email_id = message_id
                        appointment.sent_at = timezone.now()
                        appointment.save(update_fields=["email_status", "provider_email_id", "sent_at"])
                        from config.operations.models import Notice
                        Notice.objects.get_or_create(workspace=appointment.assignment, event_key=f"appointment:{appointment.pk}:created", defaults={
                            "module": "people", "kind": "appointment", "target": appointment.pk,
                            "title": "You have a pending DigiNorth appointment",
                        })
                        messages.success(request, "Appointment saved. They will get an email to accept it.")
                    else:
                        appointment.email_status = m.Invitation.EmailStatus.UNCERTAIN
                        appointment.delivery_error = "Resend returned no provider message ID. Delivery is uncertain."
                        appointment.save(update_fields=["email_status", "delivery_error"])
                        messages.error(request, "The appointment is saved, but we could not confirm that the email was sent.")
            else:
                messages.success(request, WORDS[kind][1])
            return redirect(target)
    return render(request, "people/form.html", {
        **context, "heading": title, "form": plain_form(form), "fields": form.visible_fields(), "back": target, "button": WORDS[kind][0],
        "back_label": "Back to my profile" if workspace.role == Role.MEMBER else next((text for part, text in BACK if part in target), "Back to People"),
        "photo_form": kind == "photo",
        "danger": kind == "assignment-end", "intro": "" if request.GET.get("field") in ("education", "interests") else INTROS.get(kind, ""), "hide_optional": kind in ("profile", "photo"),
    })


def offer(form, choices):
    """Show only the decisions that are possible now. A single one is already chosen."""
    form.fields["status"].choices = choices
    if len(choices) == 1:
        form.fields["status"].initial = choices[0][0]


def support_action(workspace, kind, pk, binding, args):
    _, cases, followups = s.ambassador_records(workspace)
    assignment_id = None
    if kind in ("case-new", "follow-new", "support-status"):
        assignment = get_object_or_404(assignments(workspace), pk=pk)
        assignment_id = assignment.pk
        if kind == "support-status":
            args["initial"]["status"] = assignment.status
        options = {
            "case-new": ("Create support case", f.CaseForm), "follow-new": ("Schedule follow-up", f.FollowForm),
            "support-status": ("Update support status", f.SupportStatusForm),
        }
        title, form_class = options[kind]
        form = form_class(*binding, **args)
        back = reverse("people:member", args=[assignment.member_id])
    elif kind == "case-update":
        case = get_object_or_404(cases, pk=pk)
        args["initial"].update(status=case.status, next_action=case.next_action)
        title, form = "Update support case", f.CaseUpdateForm(*binding, **args)
        choices = (case.status, *service.CASE_TRANSITIONS.get(case.status, ()))
        form.fields["status"].choices = [(value, m.CaseStatus(value).label) for value in choices]
        back = reverse("people:record", args=["case", pk])
        assignment_id = case.assignment_id
    else:
        follow = get_object_or_404(followups, pk=pk, status=m.FollowStatus.SCHEDULED)
        args["initial"].update(subject=follow.subject, scheduled=timezone.localtime(follow.scheduled))
        title = "Reschedule follow-up" if kind == "follow-edit" else "Record follow-up outcome"
        form_class = f.FollowForm if kind == "follow-edit" else f.FollowOutcomeForm
        form = form_class(*binding, **args)
        back = reverse("people:record", args=["followup", pk])
        assignment_id = follow.assignment_id

    def save(actor, token):
        require(actor, Role.AMBASSADOR)
        assignment = get_object_or_404(assignments(actor).select_for_update(of=("self",)), pk=assignment_id)
        data = form.cleaned_data
        previous, current, reason = {}, {}, ""
        if kind == "support-status":
            item = assignment
            previous = {"status": item.status}
            item.status = data["status"]
            item.save(update_fields=["status"])
            current, reason = {"status": item.status}, data["reason"]
        elif kind == "case-new":
            item = m.SupportCase.objects.create(assignment=assignment, **{
                key: data[key] for key in ("subject", "description", "priority", "next_action")
            })
            current = {"status": item.status}
        elif kind == "case-update":
            item = get_object_or_404(m.SupportCase.objects.select_for_update(), pk=pk, assignment=assignment)
            old = item.status
            if data["status"] not in (old, *service.CASE_TRANSITIONS.get(old, ())):
                raise ValidationError("That case transition is unavailable.")
            item.status, item.next_action = data["status"], data["next_action"]
            item.save(update_fields=["status", "next_action", "updated"])
            m.SupportNote.objects.create(case=item, author=actor, body=data["note"])
            previous, current = {"status": old}, {"status": item.status}
        elif kind == "follow-new":
            item = m.FollowUp.objects.create(assignment=assignment, subject=data["subject"], scheduled=data["scheduled"])
            current = {"scheduled": item.scheduled.isoformat()}
        else:
            item = get_object_or_404(m.FollowUp.objects.select_for_update(), pk=pk, assignment=assignment)
            if item.status != m.FollowStatus.SCHEDULED:
                raise ValidationError("This follow-up already has an outcome.")
            previous = {"status": item.status, "scheduled": item.scheduled.isoformat()}
            if kind == "follow-edit":
                item.subject, item.scheduled = data["subject"], data["scheduled"]
            else:
                item.status, item.outcome = data["status"], data["outcome"]
                reason = item.outcome
                if item.status == m.FollowStatus.ESCALATED:
                    case = m.SupportCase.objects.create(
                        assignment=assignment, subject=item.subject, description=item.outcome,
                        status=m.CaseStatus.ESCALATED, next_action="Review the follow-up escalation.",
                    )
                    service.record(actor, "case-new", case.pk, current={"status": case.status})
            item.save()
            current = {"status": item.status, "scheduled": item.scheduled.isoformat()}
        service.record(actor, kind, item.pk, previous=previous, current=current, reason=reason, token=token)
    return title, form, back, save


def management_action(workspace, kind, pk, binding, args):
    _, appointments, applications, _ = s.management_records(workspace)
    capabilities = {"member-edit": m.Capability.MEMBERS, "assign": m.Capability.SUPPORT,
                    "assignment-end": m.Capability.SUPPORT,
                    "invite": m.Capability.INVITE, "decision": m.Capability.REVIEW,
                    "requirement-review": m.Capability.MEMBERS}
    capability = capabilities.get(kind)
    require(workspace, Role.MANAGEMENT, capability)
    if kind in ("member-edit", "assign", "appoint", "requirement-review"):
        member = None if kind == "appoint" and pk == 0 else get_object_or_404(memberships(workspace), pk=pk)
        back = reverse("people:member", args=[pk]) if member else tab_url("appointments")
        if kind == "member-edit":
            title = "Edit membership"
            form = f.MembershipForm(*binding, instance=member, **args)
            form.fields["program"].queryset = m.ProgramReference.objects.filter(scope=workspace.scope)
        elif kind == "assign":
            title, form = f"Choose an ambassador for {member.name}", f.AssignForm(*binding, workspace=workspace, **args)
            form.fields["ambassador"].queryset = form.fields["ambassador"].queryset.exclude(identity=member.identity)
        elif kind == "requirement-review":
            if not m.Requirement.objects.filter(scope=workspace.scope, source=m.Requirement.Source.REVIEW).exists():
                raise Http404
            title, form = "Record onboarding review", f.ReviewRequirementForm(*binding, **args)
        else:
            if not service.appointment_roles(workspace) or (member and member.identity_id == workspace.identity_id):
                raise PermissionDenied
            title, form = f"Appoint {member.name}" if member else "New appointment", f.AppointmentForm(*binding, **args)
            form.fields["role"].choices = [(value, Role(value).label) for value in service.appointment_roles(workspace)]
            if member is None:
                form.fields["member"] = forms.ModelChoiceField(label="Who are you appointing?", queryset=memberships(workspace)
                                                               .exclude(identity=workspace.identity).order_by("identity__user__first_name", "pk"))
                form.order_fields(["member", "role", "responsibility", "effective", "expires_on", "reason", "token"])
    elif kind == "assignment-end":
        assignment = get_object_or_404(m.SupportAssignment, pk=pk, active=True, member__in=memberships(workspace),
                                       ambassador__scope=workspace.scope)
        title, form = "End ambassador assignment", f.EndAssignmentForm(*binding, **args)
        back = reverse("people:member", args=[assignment.member_id])
    elif kind == "invite":
        title, form, back = "Record member invitation", f.LegacyInvitationForm(*binding, **args), tab_url("members")
    elif kind == "decision":
        item = get_object_or_404(applications, pk=pk)
        title, form, back = "Review application", f.DecisionForm(*binding, **args), reverse("people:record", args=["application", pk])
        offer(form, [(value, m.ApplicationStatus(value).label) for value in service.APPLICATION_TRANSITIONS.get(item.status, ())])
    else:
        item = get_object_or_404(appointments, pk=pk)
        if item.assignment.role not in service.appointment_roles(workspace) or item.assignment.identity_id == workspace.identity_id:
            raise PermissionDenied
        title, form, back = "Update appointment", f.AppointmentUpdateForm(*binding, **args), reverse("people:record", args=["appointment", pk])
        offer(form, [(value, m.AppointmentStatus(value).label) for value in service.APPOINTMENT_TRANSITIONS.get(item.status, ())])

    def save(actor, token):
        require(actor, Role.MANAGEMENT, capability)
        data = form.cleaned_data
        reason = data.get("reason", "")
        previous, current = {}, {}
        if kind == "invite":
            email = data["email"].lower()
            if memberships(actor).filter(identity__email__iexact=email).exists():
                raise ValidationError("This address already belongs to a member in your scope.")
            item, created = m.Invitation.objects.get_or_create(
                scope=actor.scope, email=email,
                defaults={"invited_by": actor, "status": m.Invitation.Status.DRAFT},
            )
            if not created:
                return
        elif kind == "appoint":
            # Return the appointment so the outer request handler can prepare
            # and send its one-time review link after the database transaction.
            # Losing this return previously left every appointment at NOT_SENT.
            return service.appoint(actor, member or data["member"], data, token)
        elif kind == "assign":
            service.assign_ambassador(actor, get_object_or_404(memberships(actor), pk=pk), data, token)
            return
        elif kind == "assignment-end":
            m.Membership.objects.select_for_update().get(pk=assignment.member_id)
            current_assignment = get_object_or_404(
                m.SupportAssignment.objects.select_for_update(), pk=pk, active=True,
                member__in=memberships(actor), ambassador__scope=actor.scope,
            )
            service.end_support(actor, current_assignment, reason, token)
            return
        elif kind == "appointment-update":
            get_object_or_404(s.management_records(actor)[1], pk=pk)
            service.update_appointment(actor, pk, data, token)
            return
        elif kind == "decision":
            item = get_object_or_404(s.management_records(actor)[2].select_for_update(of=("self",)), pk=pk)
            old, old_reviewer = item.status, item.reviewer_id
            item.status = data["status"]
            if item.status not in service.APPLICATION_TRANSITIONS.get(old, ()):
                raise ValidationError("That application decision is unavailable.")
            item.reviewer = actor
            if item.status == m.ApplicationStatus.ACCEPTED:
                item.onboarding_requested = timezone.now()
            item.save(update_fields=["status", "reviewer", "onboarding_requested", "updated"])
            previous = {"status": old, "reviewer": old_reviewer}
            current = {"status": item.status, "reviewer": actor.pk, "evidence": data["evidence"]}
        else:
            item = get_object_or_404(memberships(actor).select_for_update(of=("self",)), pk=pk)
            if kind == "requirement-review":
                review, _ = m.RequirementReview.objects.get_or_create(member=item)
                previous, review.state = {"state": review.state}, data["state"]
                review.save(update_fields=["state", "updated"])
                current = {"state": review.state}
            else:
                if data["status"] != item.status and not data["confirm_status"]:
                    raise ValidationError("Confirm the membership status change before saving.")
                previous = {"status": item.status, "program": item.program_id, "track": item.track}
                item.status, item.program, item.track = data["status"], data["program"], data["track"]
                item.save(update_fields=["status", "program", "track"])
                current = {"status": item.status, "program": item.program_id, "track": item.track}
        service.record(actor, "application" if kind == "decision" else kind, item.pk,
                       previous=previous, current=current, reason=reason, token=token)
    return title, form, back, save

