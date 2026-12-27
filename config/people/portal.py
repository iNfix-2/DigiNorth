import csv
from itertools import groupby
from uuid import uuid4

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.sessions.models import Session
from .intake import owner_intake
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.accounts.throttle import APPLY_LIMIT, BUSY, _take_attempt, visitor
from config.operations.models import Notice, NotificationEmail, Task
from config.operations.services import preference_enabled
from config.operations.screens import record_row
from config.operations.templatetags.ui import said
from config.operations.wording import plain_form
from . import models as m, portal_forms as f
from .access import require
from .invitations import deliver_email, provider_message_id
from .views import people_view
from .activity import attach_activity, session_tag
from .registration_report import application_entries, application_entry, intake_entry, registration_counts, registration_rows, report_row, trends
from .public_events import first_meetup_missing, homepage_events
from .rows import person_name

FORMS = {"personal": f.PersonalForm, "interests": f.InterestsForm, "idea": f.IdeaForm,
         "skills": f.SkillsForm, "commitment": f.CommitmentForm}
STATUSES = ("Submitted", "Under Review", "More Information Required", "Shortlisted",
            "Invited", "Onboarded", "Waitlisted", "Declined")


@never_cache
def landing(request):
    draft = request.session.get("portal_draft", {})
    events = homepage_events()
    return render(request, "portal/landing.html", {
        "events": events, "next_event": events[0] if events and events[0]["upcoming"] else None,
        "first_meetup_missing": first_meetup_missing(),
        "showcase": m.CommunityShowcase.objects.filter(published=True)[:8],
        "resume": next((s for s in steps(draft) if s not in draft), "review") if draft else None,
    })


EXTRA = ("idea", "skills", "commitment")
CONSENT = ("processing", "guidelines", "updates")


def short_join():
    """Easy start (switch short_join): after the Join page and the account email, registration is two screens, your
    interests and then check and submit. Skills, idea and availability are asked after joining, by tapping, on Home."""
    from config.behaviour.features import for_web
    return for_web("short_join")


def steps(draft):
    if short_join():
        return ["personal", "interests", "review"]
    interests = draft.get("interests", {}).get("interests", [])
    return ["personal", "interests", *(["idea"] if "Idea development" in interests else []),
            *(["skills"] if "Skills development" in interests else []), "commitment", "review"]


def sent_short(app):
    """Sent on the short form: agreements recorded, none of the longer form's availability answers given."""
    commitment = getattr(app, "commitment", None) if hasattr(app, "commitment") else None
    return bool(commitment and commitment.processing and not (commitment.motivation or commitment.goals or commitment.hours
                                                                   or commitment.availability or commitment.contribution))


def kept(draft, confirmed, sequence, step):
    """What a save keeps: the current steps and, on the short form, anything saved on the longer form before, so nobody
    loses answers they already gave (and a 'no' to news stays a no)."""
    extra = set(EXTRA) if short_join() else set()
    keep = {k: v for k, v in draft.items() if k in sequence or k in extra}
    done = [s for s in sequence if s in confirmed or s == step] + [s for s in confirmed if s in extra and s in keep]
    return keep, done


def idea_later(draft):
    """They chose "No idea yet? Skip for now" on the idea step. Not everyone has an idea when they join: they can share
    one later from My ideas, so the application goes ahead without an idea or a proposal."""
    return draft.get("idea") == {"later": True}


LATER = "Not yet. You can share one after you join, from My ideas in your account menu."


def answers(section, values):
    rows = []
    for key, field in FORMS[section].base_fields.items():
        value = values.get(key)
        if isinstance(value, bool):
            value = "Yes" if value else "No"
        elif isinstance(value, list):
            value = ", ".join(value)
        if value is None or value == "":
            value = "No separate WhatsApp number provided" if key == "whatsapp" else "Not provided"
        rows.append((field.label, value))
    if section == "commitment":
        rows.extend((f.CommitmentForm.prompts.get(key,key), value) for key,value in values.get("participation", {}).items())
    return rows


def send_event(pk):
    event = m.PortalEvent.objects.select_related("application").get(pk=pk)
    if not event.email_pending:
        return
    try:
        result = deliver_email(event.application.email, "DigiNorth application update",
                      render_to_string("portal/email.html", {"event":event}), event.message,
                      idempotency_key=f"portal-event-{pk}")
    except Exception:
        return  # The pending event can be retried with the same provider key.
    message_id = provider_message_id(result)
    if message_id:
        from config.operations.models import ProviderWebhookEvent
        with transaction.atomic():
            locked = m.PortalEvent.objects.select_for_update().get(pk=pk)
            locked.provider_id = message_id
            locked.email_pending = False
            locked.delivery_status = locked.delivery_status or "accepted"
            locked.save(update_fields=["provider_id", "email_pending", "delivery_status"])
        for event_type in ProviderWebhookEvent.objects.filter(provider_id=message_id).values_list("event_type", flat=True):
            record_delivery(message_id, event_type)


def record_delivery(message_id, event_type):
    states = {"email.delivered": "delivered", "email.bounced": "bounced",
              "email.complained": "complained", "email.failed": "failed"}
    if message_id and event_type in states:
        rows = m.PortalEvent.objects.filter(provider_id=message_id)
        if event_type == "email.delivered":
            rows = rows.exclude(delivery_status__in=("bounced", "complained", "failed"))
        rows.update(delivery_status=states[event_type])


def log(app, actor, note, message=""):
    event = app.events.create(status=app.status, actor=actor, note=note,
                              message=message, email_pending=bool(message))
    if message:
        transaction.on_commit(lambda: send_event(event.pk))


class ReviewSubmission(forms.Form):
    attachment = forms.FileField(label="Idea proposal (PDF, up to 2 MB, optional)", required=False)

    def clean_attachment(self):
        file = self.cleaned_data.get("attachment")
        if file:
            if file.size > 2 * 1024 * 1024 or not file.name.lower().endswith(".pdf") or file.read(5) != b"%PDF-":
                raise forms.ValidationError("Choose a PDF of 2 MB or less.")
            file.seek(0)
        return file


def application_form(row, step, data=None, files=None):
    draft, confirmed = row.draft, row.confirmed
    sequence = steps(draft)
    if step == "review":
        # Unbound on a plain visit (an empty upload list would bind it), so the agreements don't show errors before Submit.
        form = ReviewSubmission(data, files if data is not None else None)
        if "idea" not in sequence or idea_later(draft):
            form.fields.pop("attachment")
        if short_join():
            # The agreements and the news choice used to be on the availability step; on the short form they're here.
            import copy
            before = draft.get("commitment", {})
            for key in CONSENT:
                form.fields[key] = copy.deepcopy(f.CommitmentForm.base_fields[key])
            form.initial = {key: ("yes" if before[key] else "no") if key == "updates" else before[key]
                            for key in CONSENT if isinstance(before.get(key), bool)}
    elif step == "commitment":
        initial = dict(draft.get(step, {}))
        if isinstance(initial.get("updates"), bool) and step in confirmed:
            initial["updates"] = "yes" if initial["updates"] else "no"
        initial.update({k.lower().replace(" ", "_"): v for k,v in initial.get("participation", {}).items()})
        form = f.CommitmentForm(data, initial=initial,
                                interests=draft.get("interests", {}).get("interests", []),
                                level=draft.get("skills", {}).get("level", ""))
    else:
        initial = dict(draft.get(step, {}))
        if step == "personal":
            initial.setdefault("full_name",row.name)
            initial["email"] = row.email
        form = FORMS[step](data, initial=initial)
        if step == "personal":
            form.fields["email"].disabled = True
    return form


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def apply(request, step="personal"):
    row = owner_intake(request.user)
    if not row or row.application_id:
        return redirect("dashboard")
    draft = row.draft
    confirmed = row.confirmed
    institution = draft.get("personal", {}).get("institution", "")
    corrected = f.institution_name(institution)
    if corrected != institution:
        draft["personal"]["institution"] = corrected
    from .approvals import progress
    sequence, _, available = progress(row)
    if request.resolver_match.url_name == "portal-home" and request.method == "GET" and draft:
        return redirect("portal-step", step=available)
    if step not in sequence or sequence.index(step) > sequence.index(available):
        return redirect("portal-step", step=available)
    if step == "idea" and request.method == "POST" and request.POST.get("skip") == "later":
        # "Skip for now": the idea step counts as done, with no idea, and they go on to the next step.
        draft["idea"] = {"later": True}
        sequence = steps(draft)
        row.draft, row.confirmed = kept(draft, confirmed, sequence, step)
        row.save(update_fields=["draft", "confirmed"])
        request.saved_checklist_step = step
        return redirect("portal-step", step=next((key for key in sequence if key not in row.confirmed), "review"))
    form = application_form(row, step, request.POST if request.method == "POST" else None, request.FILES)
    valid = request.method == "POST" and form.is_valid()
    busy = valid and step == "review" and not _take_attempt("portal:" + visitor(request), APPLY_LIMIT, timezone.now())
    if busy:
        form.add_error(None, BUSY)
    elif valid:
        if step != "review":
            longer = not short_join()   # on the short form there's no availability step to confirm again
            if longer and step in ("interests", "skills") and draft.get(step) != form.cleaned_data:
                confirmed = [s for s in confirmed if s != "commitment"]
            if longer and step in ("interests","skills") and draft.get(step) != form.cleaned_data and "commitment" in draft:
                # Reconfirm participation when eligibility for follow-up questions changes.
                draft["commitment"].pop("participation", None)
            draft[step] = form.cleaned_data
            sequence = steps(draft)
            row.draft, row.confirmed = kept(draft, confirmed, sequence, step)
            row.save(update_fields=["draft","confirmed"])
            next_step = next((key for key in sequence if key not in row.confirmed), "review")
            request.saved_checklist_step = step
            return redirect("portal-step", step=next_step)
        personal = {key: value for key, value in draft["personal"].items() if key in f.PersonalForm.base_fields}
        email = personal.pop("email").strip().lower()
        ref = str(row.reference)
        with transaction.atomic():
            row = m.ApplicantIntake.objects.select_for_update().get(pk=row.pk)
            app, created = m.PortalApplication.objects.get_or_create(email=email, defaults={
                **personal, "reviewer":row.reviewer, "follow_up":row.follow_up, "reference": ref, "interests": draft["interests"]["interests"]})
            if created:
                short = short_join()
                for section, model in (("idea", m.PortalIdea), ("skills", m.PortalSkills), ("commitment", m.PortalCommitment)):
                    if short and section == "commitment":
                        # Anything saved on the longer form, with the agreements given on this screen.
                        model.objects.create(application=app, **{**draft.get("commitment", {}),
                                                                 **{key: form.cleaned_data[key] for key in CONSENT}})
                    elif (section in draft if short else section in sequence) and not (section == "idea" and idea_later(draft)):
                        model.objects.create(application=app, **draft[section])
                if form.cleaned_data.get("attachment"):
                    m.PortalAttachment.objects.create(application=app, data=form.cleaned_data["attachment"].read())
                log(app, None, "Application received." + (" No idea yet: they chose to share one after joining." if idea_later(draft) else "")
                    + (" Sent on the short form: skills, idea and availability are asked after joining." if short else ""),
                    f"DigiNorth received your application. Your reference is {app.reference}.")
                for manager in reviewers():
                    notice = Notice.objects.create(workspace=manager, event_key=f"portal:{app.pk}", module="people",
                                          kind="application", target=app.pk, title="New public application",
                                          link=reverse("portal-detail", args=[app.pk]))
                    if preference_enabled(manager, "people", "email"):
                        NotificationEmail.objects.create(notice=notice, recipient=manager, dedupe_key=f"portal:{app.pk}:{manager.pk}")
            row.application = app
            row.draft = {}
            row.save(update_fields=["application","draft"])
            from .approvals import grant
            grant(row)
        request.session["portal_receipt"] = str(app.reference)
        request.session.pop("portal_draft", None)
        request.session.pop("portal_required_steps", None)
        request.session.pop("portal_reference", None)
        request.saved_checklist_step = step
        return redirect("portal-received")
    if getattr(request, "mobile_api", False):
        request.mobile_errors = form.errors
        return HttpResponse(status=429 if busy else 422)
    labels = {"personal": "Your details", "interests": "Your interests", "idea": "Your idea",
              "skills": "Your skills", "commitment": "Your availability", "review": "Check and submit" if short_join() else "Review and submit"}
    return render(request, "portal/apply.html", {"step": step, "form": form, "sequence": sequence,
                  "step_title": labels[step], "navigation": [(s,labels[s],s in confirmed) for s in sequence],
                  "number": sequence.index(step)+1, "back": sequence[sequence.index(step)-1] if step != "personal" else "",
                  "idea_later": idea_later(draft), "short": short_join(),
                  "summary": [(s, labels[s], [("Your idea", LATER)] if s == "idea" and idea_later(draft) else answers(s, draft[s]))
                              for s in sequence[:-1]] if step == "review" else []},
                  status=429 if busy else 200)


@never_cache
def receipt(request):
    return render(request, "portal/receipt.html", {"reference": request.session.get("portal_receipt")})


def reviewers():
    return RoleAssignment.objects.filter(role=Role.MANAGEMENT, scope=Scope.ECOSYSTEM, active=True,
        identity__user__is_active=True, identity__development_only=False, people_grants__capability=m.Capability.REVIEW)


def manager(context):
    actor = context["workspace"]
    require(actor, Role.MANAGEMENT, m.Capability.REVIEW)
    if actor.scope != Scope.ECOSYSTEM or actor.identity.development_only:
        raise PermissionDenied
    return actor


STAGES = (("all", "Everyone"), ("submitted", "Submitted"), ("started", "Still filling in"))
ACTIVITY = (("responded", "Came back after approval"), ("awaiting", "Not heard from yet"), ("signed_in", "Signed in"), ("recent", "Online now"))
# Filters that only make sense once an application has been sent.
APPLICATION_FILTERS = {"status": "status", "interest": "interests__icontains", "skill": "skills__topics__icontains",
                       "location": "city__icontains", "institution": "institution__icontains"}
EXPORT = ("Reference", "Name", "Email", "Phone", "Institution", "Stage", "Follow-up owner", "Follow-up date", "Next action", "Membership approval",
          "Next section", "Approval email", "Account issue", "Approval response", "Last sign-in", "Valid sessions",
          "Longest known session (minutes)", "Last observed activity", "Activity")


def waiting_applications():
    return m.PortalApplication.objects.filter(status="Submitted").order_by("submitted", "pk")


@people_view
@require_safe
def queue(request, context):
    actor = manager(context)
    filters = {key: request.GET.get(key, "").strip()[:150] for key in ("q", "activity", *APPLICATION_FILTERS)}
    narrowed = {APPLICATION_FILTERS[key]: value for key, value in filters.items() if value and key in APPLICATION_FILTERS}
    stage = request.GET.get("stage", "all")
    if stage not in dict(STAGES) or stage == "all" and narrowed:
        stage = "submitted" if narrowed else "all"
    if stage == "submitted":
        entries = application_entries(m.PortalApplication.objects.filter(**narrowed))
    else:
        entries = registration_rows(stage == "started")
    attach_activity(entries)
    if filters["activity"] == "awaiting":
        entries = [entry for entry in entries if not entry["responded"]]
    elif filters["activity"] in dict(ACTIVITY):
        entries = [entry for entry in entries if entry[filters["activity"]]]
    words = filters["q"].casefold()
    if words:
        entries = [entry for entry in entries if any(words in str(entry[key]).casefold() for key in ("name", "email", "phone", "institution", "stage"))]
    if request.GET.get("export"):
        require(actor, Role.MANAGEMENT, m.Capability.EXPORT)
        return export_registrations(entries, stage)
    counts = registration_counts()
    page = Paginator(entries, 30).get_page(request.GET.get("page"))
    keep = request.GET.copy()
    keep.pop("page", None)
    export = keep.copy()
    export["export"] = "csv"
    waiting = waiting_applications()
    more = sum(bool(filters[key]) for key in APPLICATION_FILTERS if key != "status")
    return render(request, "portal/queue.html", {
        **context, "heading": "Registrations", "intro": "Everyone who has registered to join DigiNorth, and what to do next for each person.",
        "back": reverse("people:index"), "stages": [(key, name, counts[key]) for key, name in STAGES], "stage": stage,
        "rows": [report_row(entry) for entry in page], "page": page, "query": keep.urlencode(), "export_query": export.urlencode(),
        "filters": filters, "filtering": any(filters.values()), "more_filters": more, "statuses": STATUSES, "activities": ACTIVITY,
        "waiting": waiting.count(), "oldest": waiting.first(),
        "trends": trends(m.PortalApplication.objects.all()) if stage == "submitted" and not any(filters.values()) else [],
        "can_export": actor.people_grants.filter(capability=m.Capability.EXPORT).exists(),
    })


def export_registrations(entries, stage):
    """The same columns as before: submitted applications leave out the activity ones."""
    columns, name = (EXPORT[:13], "applications") if stage == "submitted" else (EXPORT, "registrations")
    response = HttpResponse(content_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
    writer = csv.writer(response)
    writer.writerow(columns)
    for entry in entries:
        values = [entry[key] for key in ("reference", "name", "email", "phone", "institution", "stage")]
        values += [entry["reviewer"].identity.email if entry["reviewer"] else "Unassigned", entry["follow_up"] or "", entry["action"],
                   entry["approval_label"], entry["next_section"], entry["email_state"], entry["account_issue"], entry["response_label"],
                   entry["last_login"] or "", entry["sessions"], "" if entry["duration"] is None else entry["duration"],
                   entry["last_seen"] or "", entry["last_action"]]
        writer.writerow(["'" + str(value) if str(value).lstrip().startswith(("=", "+", "-", "@")) else value for value in values[:len(columns)]])
    return response


def reviewer_field():
    """Choose a reviewer by name."""
    field = forms.ModelChoiceField(queryset=RoleAssignment.objects.none(), required=False, empty_label="Nobody yet")
    field.label_from_instance = lambda item: person_name(item.identity)
    return field


def date_field():
    return forms.DateField(required=False, label="Follow-up date", widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))


class FollowUp(forms.Form):
    reviewer = reviewer_field()
    follow_up = date_field()


class Decision(forms.Form):
    status = forms.ChoiceField(choices=[(v,v) for v in STATUSES], label="Decision",
                               help_text="Shortlist someone first. Choosing Invited then prepares their invitation.")
    reviewer = reviewer_field()
    follow_up = date_field()
    note = forms.CharField(max_length=2000, label="Internal note", help_text="Only the team can see this.", widget=forms.Textarea(attrs={"rows": 3}))
    message = forms.CharField(required=False, max_length=1500, label="Message to the applicant", widget=forms.Textarea(attrs={"rows": 3}),
                              help_text="We email this to them. If you change the decision and leave this empty, they get a short update.")


def review_fields(app):
    fields = {}
    if "Idea development" in app.interests and hasattr(app, "idea"):
        fields.update(problem_clarity="Problem clarity and impact", feasibility="Feasibility, technical complexity and resources",
                      collaborators="Potential collaborators")
    if "Skills development" in app.interests:
        fields.update(knowledge="Current knowledge and learning objectives", suitability="Availability and practical project suitability",
                      potential="Potential contribution")
    return fields


def link_member(app, member):
    profile, _ = m.Profile.objects.select_for_update().get_or_create(identity=member.identity)
    for field, value in (("phone",app.phone),("location",app.city),("institution",app.institution),
                         ("interests",", ".join(app.interests)),("skills",", ".join(app.skills.topics) if hasattr(app,"skills") else "")):
        previous = getattr(profile, field)
        if field in ("interests", "skills") and previous:
            values = [item.strip() for item in (previous + ", " + value).split(",") if item.strip()]
            value = ", ".join(dict.fromkeys(values))
        elif previous:
            continue
        setattr(profile, field, value[:profile._meta.get_field(field).max_length])
    profile.save()
    app.member, app.onboarded, app.status = member, timezone.now(), "Onboarded"
    app.save()


def accepted_invitation(invitation, member):
    app = m.PortalApplication.objects.select_for_update().filter(invitation=invitation, member=None).first()
    if app and member and app.status == "Invited" and member.identity.email.lower() == app.email.lower():
        link_member(app, member)
        log(app, invitation.invited_by, "Member activated by invitation.", "Welcome to the DigiNorth community.")


@people_view
@require_http_methods(["GET", "POST"])
def detail(request, context, pk):
    actor = manager(context)
    app = get_object_or_404(m.PortalApplication, pk=pk)
    form = Decision(request.POST if request.method=="POST" else None, initial={
        "status":app.status,"reviewer":app.reviewer_id,"follow_up":app.follow_up})
    form.fields["reviewer"].queryset = reviewers()
    criteria = review_fields(app)
    for key, label in criteria.items():
        form.fields[key] = forms.CharField(label=label, required=False, max_length=600, widget=forms.Textarea(attrs={"rows":2}))
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            app = m.PortalApplication.objects.select_for_update().get(pk=pk)
            previous = app.status
            target = data["status"]
            member = m.Membership.objects.filter(identity__email__iexact=app.email,scope=Scope.ECOSYSTEM,
                                                  identity__development_only=False).first()
            verified = m.ApplicantIntake.objects.filter(application=app,identity__email__iexact=app.email,
                identity__development_only=False,identity__user__is_active=True).select_related("identity").first()
            if app.invitation_id and previous == "Invited" and target not in ("Invited", "Onboarded") and app.invitation.status in ("outstanding", "draft"):
                form.add_error("status", "Revoke the active invitation before changing this decision.")
            elif app.member_id and previous == "Onboarded" and target != "Onboarded":
                form.add_error("status","This application is already linked to a member.")
            elif target in ("Invited","Onboarded") and previous not in ("Shortlisted","Invited","Onboarded"):
                form.add_error("status","Shortlist the application before onboarding.")
            elif target == "Onboarded" and not member and not verified:
                form.add_error("status","Invite the applicant to activate their membership first.")
            elif target == "Invited" and not app.invitation_id and not member and not verified:
                require(actor, Role.MANAGEMENT, m.Capability.INVITE)
                phones = m.Profile.objects.exclude(phone="").values_list("phone", flat=True).iterator()
                if EmailIdentity.objects.filter(email__iexact=app.email).exists() or any(
                    "".join(c for c in phone if c.isdigit()) == app.phone for phone in phones
                ):
                    form.add_error("status","Possible existing account. Reconcile the member identity before inviting.")
                else:
                    first, _, last = app.full_name.partition(" ")
                    app.invitation, _ = m.Invitation.objects.get_or_create(scope=Scope.ECOSYSTEM,email=app.email,
                        status__in=["draft","outstanding"],defaults={"first_name":first,"last_name":last,"phone":app.phone,
                        "invited_by":actor,"role":Role.MEMBER,"status":"draft"})
                    if app.invitation.role != Role.MEMBER or app.invitation.invited_by.identity.development_only:
                        form.add_error("status","An incompatible invitation already exists.")
            if not form.errors:
                if target=="Onboarded" and previous != "Onboarded":
                    require(actor, Role.MANAGEMENT, m.Capability.MEMBERS)
                    if not member:
                        assignment, _ = RoleAssignment.objects.get_or_create(identity=verified.identity,
                            scope=Scope.ECOSYSTEM, role=Role.MEMBER)
                        if not assignment.active:
                            raise PermissionDenied
                        member = m.Membership.objects.get(identity=verified.identity,scope=Scope.ECOSYSTEM)
                    link_member(app,member)
                app.status, app.reviewer, app.follow_up = target, data["reviewer"], data["follow_up"]
                app.save()
                message = data["message"] or (f"Your DigiNorth application {app.reference} is now {target}." if previous!=target else "")
                notes = [data["note"], f"Reviewer: {person_name(app.reviewer.identity) if app.reviewer else 'Unassigned'}", f"Follow-up: {app.follow_up or 'Unscheduled'}"]
                notes.extend(f"{label}: {data[key]}" for key,label in criteria.items() if data[key])
                log(app,actor,"\n".join(notes),message)
                messages.success(request, f"Review saved for {app.full_name}.")
                following = waiting_applications().exclude(pk=pk).first() if "next" in request.POST else None
                return redirect("portal-detail",pk=following.pk if following else pk)
    # Their name, email and phone number are already at the top of the page.
    personal_answers = [row for row in answers("personal", app.__dict__) if row[0] not in HEADING_ANSWERS]
    for label, value in (("Country of residence", app.country), ("State of residence", app.state), ("City", app.city)):
        if value:
            personal_answers.append((label, value))
    sections = [("About them", personal_answers)]
    short_form = sent_short(app)
    for section in ("idea","skills","commitment"):
        if hasattr(app,section):
            rows = answers(section,getattr(app,section).__dict__)
            if short_form and section == "commitment":
                # Only the agreements and the news choice were asked; the rest isn't 'unanswered', it comes after joining.
                labels = {f.CommitmentForm.base_fields[key].label for key in CONSENT}
                rows = [row for row in rows if row[0] in labels]
            sections.append(("Agreements" if short_form and section == "commitment" else SECTION_TITLES[section], rows))
        elif section == "idea" and "Idea development" in app.interests and not short_form:
            sections.append((SECTION_TITLES[section], [("Idea", "Not yet. They chose to share one when they're ready.")]))
    if short_form:
        sections.append(("After joining", [("Skills, idea and availability", "Sent on the short form. They're asked on the member's "
                                            "Home after joining, by tapping, and show on their profile.")]))
    sections = [(title, [row for row in rows if row[1] not in UNANSWERED], [label for label, value in rows if value in UNANSWERED])
                for title, rows in sections]
    history = []
    for event in app.events.select_related("actor__identity__user").order_by("-created", "-pk"):
        text = event.note
        if event.message:
            state = "not sent yet" if event.email_pending else event.delivery_status or "sent"
            text += f"\nEmailed to them ({state}): {event.message}"
        who = person_name(event.actor.identity) if event.actor else "They applied"
        history.append((f"{event.status} · {who}", text.strip(), event.created))
    plain_form(form)
    intake = getattr(app, "applicantintake", None)
    facts = [("Sent", app.submitted), ("Reviewer", person_name(app.reviewer.identity) if app.reviewer else "Nobody yet"),
             ("Follow up", app.follow_up), ("Came for", ", ".join(app.interests)),
             ("Membership", "Approved" if getattr(intake, "approval", None) else ""), ("Reference", str(app.reference)[:8])]
    return render(request,"portal/detail.html",{
        **context, "app": app, "heading": app.full_name, "status": app.status, "sections": sections, "form": form,
        "fields": [form[name] for name in ("status", "reviewer", "follow_up", "note", "message")], "criteria": [form[name] for name in criteria],
        "criteria_open": any(form[name].errors for name in criteria), "facts": [row for row in facts if row[1]], "history": history, "intake": intake,
        "others_waiting": waiting_applications().exclude(pk=pk).count(),
        "work": project_work(app.member, actor) if app.member_id else None,
    })


SECTION_TITLES = {"idea": "Their idea", "skills": "Skills and learning goals", "commitment": "Availability and participation"}
UNANSWERED = ("Not provided", "No separate WhatsApp number provided")
HEADING_ANSWERS = [f.PersonalForm.base_fields[name].label for name in ("full_name", "email", "phone") if name in f.PersonalForm.base_fields]


def project_work(member, actor):
    from config.operations.policies import records
    tasks = records(actor, "task").filter(assignee__identity=member.identity, project__isnull=False).exclude(
        status=Task.Status.DRAFT).select_related("project").prefetch_related("submissions__files")
    completed = tasks.filter(status=Task.Status.APPROVED, completed__isnull=False,
        submissions__author__identity=member.identity, submissions__reviews__status=Task.Status.APPROVED).distinct()
    return {"rows": [record_row("task", task, brief=True) for task in tasks], "completed": completed.count(), "assigned": tasks.count()}


@people_view
def attachment(request, context, pk):
    manager(context)
    item = get_object_or_404(m.PortalAttachment, application_id=pk)
    return HttpResponse(bytes(item.data), content_type="application/octet-stream",
                        headers={"Content-Disposition":'attachment; filename="idea-proposal.pdf"'})


@people_view
@require_http_methods(["GET", "POST"])
def activity_history(request, context, reference):
    """One person's registration: how far they have got, who follows up, and what they did."""
    manager(context)
    intake = get_object_or_404(m.ApplicantIntake.objects.select_related("identity__user", "activity", "approval", "reviewer__identity__user",
                                                                        "application"), reference=reference)
    form = FollowUp(request.POST if request.method == "POST" else None, initial={"reviewer": intake.reviewer_id, "follow_up": intake.follow_up})
    form.fields["reviewer"].queryset = reviewers()
    if request.method == "POST" and form.is_valid():
        saved = m.ApplicantIntake.objects.filter(pk=intake.pk, application=None).update(**form.cleaned_data)
        if saved:
            messages.success(request, "Follow-up saved.")
        else:
            messages.error(request, "They have just sent their application. Open it to choose a reviewer.")
        return redirect(request.path)
    now = timezone.now()
    user = intake.identity.user if intake.identity_id else None
    active = open_sessions(user)
    page = Paginator(intake.activity_events.order_by("-at", "-pk"), 40).get_page(request.GET.get("page"))
    history = []
    for action, repeats in groupby(page, key=lambda event: event.action):
        repeats = list(repeats)
        if action not in ("Signed in", "Signed out") and len(repeats) > 1:
            history.append((action, f"{len(repeats)} times in a row", repeats[0].at))
            continue
        for event in repeats:
            open_now = action == "Signed in" and event.session_tag in active
            text = ""
            if event.started:
                length = elapsed(event.started, now if open_now else event.at)
                text = f"Still signed in, for {length}" if open_now else f"Signed in for {length}" if action == "Signed out" else ""
            history.append((action, text, event.at))
    entry = application_entry(intake.application) if intake.application_id else intake_entry(intake)
    approval = getattr(intake, "approval", None)
    activity = getattr(intake, "activity", None)
    facts = [("Form", entry.get("progress", "Sent").replace(" complete", "")), ("Next section", entry["next_section"] if not intake.application_id else ""),
             ("Institution", entry["institution"]), ("Registered", intake.requested),
             ("Membership", said(approval.approved_at, "Approved") if approval else "Not approved yet"),
             ("Approval email", entry["email_state"].replace("_", " ").capitalize())]
    live = [("Last sign-in", user.last_login if user and user.last_login else "Not yet"),
            ("Last seen", activity.last_seen if activity else "Not yet"),
            ("Signed in now", f"Yes, on {len(active)} device{'' if len(active) == 1 else 's'}" if active else "No")]
    return render(request, "portal/registration.html", {
        **context, "heading": intake.name, "intake": intake, "status": entry["stage"], "action": entry["action"], "form": plain_form(form),
        "facts": [row for row in facts if row[1]], "live": live, "history": history, "page": page,
        "phone": entry["phone"], "problem": account_problem(intake, entry["account_issue"]),
    })


def account_problem(intake, issue):
    """What went wrong with this person's account, in words a manager can act on."""
    if issue:
        return f"This account needs attention: {issue}"
    if intake.mail_error:
        return (f"Our last email to them was not sent ({intake.mail_error}). Check the address with them, "
                "then ask them to request a new account link on the Join page.")
    return ""


def open_sessions(user):
    """Tags for every place this person is signed in right now."""
    if not user or not user.is_active:
        return set()
    hashes = {user.get_session_auth_hash(), *user.get_session_auth_fallback_hash()}
    tags = set()
    for session in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        data = session.get_decoded()
        if data.get("_auth_user_id") == str(user.pk) and data.get("_auth_user_hash") in hashes:
            tags.add(session_tag(session.session_key))
    return tags


def elapsed(start, end):
    minutes = max(0, int((end - start).total_seconds() // 60))
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"
