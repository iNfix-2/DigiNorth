from pathlib import Path

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from config.accounts.models import Role, RoleAssignment
from config.people.access import memberships
from config.people.models import FollowUp, ProgramReference

from . import models as m, policies as p
from .work_files import validate_upload


class TokenForm(forms.Form):
    token = forms.UUIDField(widget=forms.HiddenInput)


def model_form(model, fields, *, workspace, data=None, files=None, instance=None, initial=None, choices=None):
    model_class = forms.modelform_factory(model, fields=fields)
    form = model_class(data, files, instance=instance, initial=initial)
    form.fields["token"] = forms.UUIDField(widget=forms.HiddenInput, initial=(initial or {}).get("token"))
    for name, query in (choices or {}).items():
        if name not in form.fields:  # An edit form leaves out what cannot change, such as a project's stage.
            continue
        form.fields[name].queryset = query
        if query.model.__name__ == "RoleAssignment":
            form.fields[name].label_from_instance = p.actor_name
    for name, field in form.fields.items():
        if isinstance(field, forms.DateTimeField):
            field.widget = forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"})
        elif isinstance(field, forms.DateField):
            field.widget = forms.DateInput(attrs={"type": "date"})
        elif isinstance(field, forms.URLField):
            field.validators.append(URLValidator(schemes=["http", "https"]))
        elif isinstance(field, forms.ModelMultipleChoiceField):
            field.widget = forms.CheckboxSelectMultiple()
            field.widget.choices = field.choices
    return form


def task_choices(workspace):
    return {
        "assignee": p.assignees(workspace), "reviewer": p.reviewers(workspace),
        "depends_on": p.records(workspace, "task"), "meeting": p.records(workspace, "meeting"),
        "cohort": p.records(workspace, "cohort"), "enrollment": p.records(workspace, "enrollment"),
        "requirement": m.PhaseRequirement.objects.filter(phase__version__in=p.records(workspace, "version")),
        "project": p.records(workspace, "project"),
        "milestone": m.Milestone.objects.filter(project__in=p.records(workspace, "project")),
        "campaign": p.records(workspace, "campaign"), "partnership": p.records(workspace, "partnership"),
    }


def task_form(workspace, *, data=None, files=None, initial=None, instance=None):
    # Preserve older internal action links that supplied instructions but no
    # description while requiring a description in the current form.
    if data is not None and not data.get("description") and data.get("instructions"):
        data = data.copy()
        data["description"] = data["instructions"]
    form = model_form(m.Task, ("title", "description", "starts", "instructions", "deliverable", "assignee",
                               "reviewer", "due", "priority", "required", "report", "depends_on", "meeting",
                               "cohort", "enrollment", "requirement", "project", "milestone", "campaign",
                               "partnership", "team_visible", "status"), workspace=workspace, data=data, files=files,
                      initial=initial, instance=instance, choices=task_choices(workspace))
    report_value = (data or {}).get("report") if data is not None else (initial or {}).get("report", False)
    is_report = report_value in (True, "1", "true", "on", "yes")
    form.fields["report"] = forms.BooleanField(
        required=False,
        initial=is_report,
        label="Ambassador activity report",
        help_text="Select this only when the assignee must submit an activity report.",
    )
    form.fields["assignee"].queryset = (p.assignees(workspace).filter(role=Role.AMBASSADOR)
                                         if is_report else p.assignees(workspace))
    form.fields["assignee"].label_from_instance = p.assignee_name
    form.fields["description"].required = True
    # A regular work assignment does not require scheduling, review, or any
    # relationship metadata.  Those details remain optional enhancements.
    for name in ("starts", "instructions", "deliverable", "reviewer", "due", "depends_on", "meeting", "cohort",
                 "enrollment", "requirement", "project", "milestone", "campaign", "partnership"):
        form.fields[name].required = False
    form.fields["priority"].required = False
    form.fields["priority"].initial = "normal"
    form.fields["status"].required = False
    form.fields["status"].initial = m.Task.Status.ASSIGNED
    form.fields["required"].required = False
    form.fields["required"].initial = False
    form.fields["team_visible"].required = False
    form.fields["team_visible"].initial = False
    # These relationships are optional.  Keep the blank choice informative so
    # an empty operational area never looks like a failed form or blocks work.
    for name in ("depends_on", "meeting", "cohort", "enrollment", "requirement", "project", "milestone",
                 "campaign", "partnership"):
        field = form.fields[name]
        field.empty_label = "No related record" if field.queryset.exists() else "No eligible records available"
    if not form.fields["assignee"].queryset.exists():
        form.fields["assignee"].help_text = "No eligible active members or ambassadors are available in this workspace scope."
    return form


def evidence_field():
    return forms.FileField(required=False, help_text="PDF or plain text file, up to 5 MB.")


def validate_evidence(upload):
    if not upload:
        return None
    if upload.size > 5 * 1024 * 1024:
        raise ValidationError("Choose a file under 5 MB.")
    name = Path(upload.name).name[:140]
    data = upload.read()
    if name.lower().endswith(".pdf") and data.startswith(b"%PDF-"):
        return name, data
    if name.lower().endswith(".txt"):
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            if b"\0" not in data:
                return name, data
    raise ValidationError("Choose a PDF or UTF-8 plain text file.")


class WorkFilesInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class WorkFilesField(forms.FileField):
    widget = WorkFilesInput
    default_validators = [validate_upload]

    def clean(self, data, initial=None):
        uploads = data if isinstance(data, (list, tuple)) else [data] if data else []
        if len(uploads) > 5:
            raise ValidationError("Attach up to five files.")
        return [super(WorkFilesField, self).clean(upload, initial) for upload in uploads]


class SubmissionForm(TokenForm):
    title = forms.CharField(required=False, max_length=160)
    notes = forms.CharField(label="Completion summary", max_length=5000, widget=forms.Textarea)
    comments = forms.CharField(required=False, max_length=5000, widget=forms.Textarea)
    link = forms.URLField(required=False, max_length=500, validators=[URLValidator(schemes=["http", "https"])])
    evidence = WorkFilesField(required=False)


class ReviewForm(TokenForm):
    version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    status = forms.ChoiceField(label="Your decision", choices=[], widget=forms.RadioSelect)
    feedback = forms.CharField(max_length=5000, widget=forms.Textarea)


class ReasonForm(TokenForm):
    reason = forms.CharField(max_length=3000, widget=forms.Textarea)


class ProgressionForm(ReasonForm):
    approved = forms.ChoiceField(label="Your decision", widget=forms.RadioSelect,
                                 choices=[("yes", "Approve progression"), ("no", "Return with feedback")])
    field_order = ["approved", "reason"]


class IdeaReviewForm(TokenForm):
    decision = forms.ChoiceField(label="Your decision", choices=[], widget=forms.RadioSelect)
    criteria = forms.CharField(max_length=3000, widget=forms.Textarea)
    notes = forms.CharField(max_length=4000, widget=forms.Textarea)


class DecisionForm(TokenForm):
    text = forms.CharField(max_length=4000, widget=forms.Textarea)
    published = forms.BooleanField(required=False, label="Share this decision with authorised participants")


class MeetingAttendanceForm(TokenForm):
    """Present or absent for everyone on the list, saved together."""

    def __init__(self, *args, registrations, **kwargs):
        super().__init__(*args, **kwargs)
        for row in registrations:
            attendance = getattr(row, "attendance", None)
            self.fields[f"present_{row.pk}"] = forms.ChoiceField(
                label=p.actor_name(row.participant), choices=[("yes", "Present"), ("no", "Absent")], required=False,
                widget=forms.RadioSelect, initial=None if attendance is None else "yes" if attendance.present else "no",
            )

    def clean(self):
        data = super().clean()
        if not self.errors and not any(value for key, value in data.items() if key.startswith("present_")):
            raise ValidationError("Mark at least one person as present or absent.")
        return data


class RegistrationForm(TokenForm):
    participant = forms.ModelMultipleChoiceField(label="Who to invite", queryset=RoleAssignment.objects.none(),
                                                 widget=forms.CheckboxSelectMultiple)
    expected = forms.BooleanField(required=False, initial=True, label="Count towards expected attendance")


class MeetingResponseForm(TokenForm):
    response = forms.ChoiceField(label="Will you attend?", choices=m.Registration.Response.choices, widget=forms.RadioSelect)

