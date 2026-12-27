from django import forms
from django.utils import timezone

from .models import (
    BlogPost,
    Enquiry,
    Event,
    EventRegistration,
    GalleryImage,
    JoinSubmission,
    LeadershipMember,
    Project,
    ProjectUpdate,
    Programme,
    Cohort,
    Milestone,
    FestivalRegistration,
    CommunityRegistration,
    HackathonIdeaSubmission,
)
from .nigeria_locations import NIGERIA_LOCATIONS


def normalize_nigerian_phone(value, *, required=True):
    phone = (value or "").strip().replace(" ", "").replace("-", "")
    if not phone and not required:
        return ""
    if phone.startswith("0"):
        phone = f"+234{phone[1:]}"
    elif phone.startswith("234"):
        phone = f"+{phone}"
    if not phone.startswith("+234") or not phone[1:].isdigit() or len(phone) != 14:
        raise forms.ValidationError("Enter a valid Nigerian phone number.")
    return phone


class HoneypotMixin:
    website = forms.CharField(required=False, widget=forms.HiddenInput, label="Leave this field empty")

    def clean_website(self):
        if self.cleaned_data.get("website"):
            raise forms.ValidationError("Unable to process this submission.")
        return ""


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = [
            "title", "summary", "description", "event_type", "start_date", "end_date",
            "display_date_label", "date_is_tba", "registration_opens_at", "registration_closes_at",
            "location", "city", "state", "format", "capacity", "allow_waitlist",
            "registration_url", "cover_image", "cover_image_url", "image_alt", "status",
            "is_published", "is_featured",
        ]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
            "registration_opens_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "registration_closes_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "summary": forms.Textarea(attrs={"rows": 3}),
            "description": forms.Textarea(attrs={"rows": 6}),
        }

    def clean(self):
        data = super().clean()
        if not data.get("start_date") and not data.get("display_date_label"):
            self.add_error("display_date_label", "Provide an exact date or a truthful display-date label.")
        if data.get("end_date") and data.get("start_date") and data["end_date"] < data["start_date"]:
            self.add_error("end_date", "End date cannot be before the start date.")
        if data.get("registration_closes_at") and data.get("registration_opens_at") and data["registration_closes_at"] < data["registration_opens_at"]:
            self.add_error("registration_closes_at", "Registration cannot close before it opens.")
        return data


class GalleryImageForm(forms.ModelForm):
    class Meta:
        model = GalleryImage
        fields = ["title", "image", "image_url", "image_alt", "caption", "category", "event", "is_published", "sort_order"]

    def clean(self):
        data = super().clean()
        if not data.get("image") and not data.get("image_url"):
            raise forms.ValidationError("Provide either an image upload or an image URL.")
        if not data.get("image_alt"):
            self.add_error("image_alt", "Describe the image for people using assistive technology.")
        return data


class BlogPostForm(forms.ModelForm):
    class Meta:
        model = BlogPost
        fields = ["title", "excerpt", "body", "category", "tags", "cover_image", "cover_image_url", "image_alt", "status", "is_published", "is_featured", "published_at", "seo_title", "meta_description"]
        widgets = {
            "excerpt": forms.Textarea(attrs={"rows": 3}),
            "body": forms.Textarea(attrs={"rows": 10}),
            "published_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
        }


class JoinSubmissionForm(HoneypotMixin, forms.ModelForm):
    website = forms.CharField(required=False, widget=forms.HiddenInput, label="Leave this field empty")
    consent = forms.BooleanField(required=True, label="I agree to the privacy notice")

    class Meta:
        model = JoinSubmission
        fields = ["full_name", "phone", "email", "state", "city", "tech_skill", "is_new_to_tech", "learning_goal", "consent"]
        widgets = {
            "learning_goal": forms.Textarea(attrs={"rows": 4}),
            "state": forms.Select(),
            "city": forms.Select(),
        }

    def clean_phone(self):
        return normalize_nigerian_phone(self.cleaned_data["phone"])

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if JoinSubmission.objects.filter(email__iexact=email, status__in=["new", "reviewing", "accepted"]).exists():
            raise forms.ValidationError("An active community application already exists for this email address.")
        return email

    def clean(self):
        data = super().clean()
        state, city = data.get("state"), data.get("city")
        if state not in NIGERIA_LOCATIONS:
            self.add_error("state", "Select a valid Nigerian state.")
        elif city not in NIGERIA_LOCATIONS[state]:
            self.add_error("city", "Select a city in the chosen state.")
        return data


class EventRegistrationForm(HoneypotMixin, forms.ModelForm):
    website = forms.CharField(required=False, widget=forms.HiddenInput, label="Leave this field empty")
    privacy_consent = forms.BooleanField(required=True, label="I agree to the privacy notice")

    class Meta:
        model = EventRegistration
        fields = ["full_name", "email", "phone", "note", "privacy_consent"]
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, event=None, **kwargs):
        self.event = event
        super().__init__(*args, **kwargs)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if self.event and EventRegistration.objects.filter(event=self.event, email__iexact=email).exclude(status="cancelled").exists():
            raise forms.ValidationError("This email is already registered for the event.")
        return email

    def clean_phone(self):
        phone = normalize_nigerian_phone(self.cleaned_data.get("phone"), required=False)
        if phone and self.event and EventRegistration.objects.filter(event=self.event, phone=phone).exclude(status="cancelled").exists():
            raise forms.ValidationError("This phone number is already registered for the event.")
        return phone

    def save(self, commit=True):
        registration = super().save(commit=False)
        registration.event = self.event
        if self.event.capacity and self.event.registrations.filter(status="registered").count() >= self.event.capacity:
            registration.status = "waitlist"
        if commit:
            registration.save()
        return registration


class EnquiryForm(HoneypotMixin, forms.ModelForm):
    website = forms.CharField(required=False, widget=forms.HiddenInput, label="Leave this field empty")
    consent = forms.BooleanField(required=True, label="I agree to the privacy notice")

    class Meta:
        model = Enquiry
        fields = ["full_name", "organisation", "email", "phone", "message", "consent"]
        widgets = {"message": forms.Textarea(attrs={"rows": 5})}

    def __init__(self, *args, enquiry_type=None, **kwargs):
        self.enquiry_type = enquiry_type
        super().__init__(*args, **kwargs)

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_phone(self):
        return normalize_nigerian_phone(self.cleaned_data.get("phone"), required=False)

    def clean(self):
        data = super().clean()
        if self.enquiry_type and Enquiry.objects.filter(enquiry_type=self.enquiry_type, email__iexact=data.get("email", ""), status__in=["new", "reviewing"]).exists():
            raise forms.ValidationError("We already have an active enquiry from this email address.")
        return data

    def save(self, commit=True):
        enquiry = super().save(commit=False)
        enquiry.enquiry_type = self.enquiry_type
        if commit:
            enquiry.save()
        return enquiry


class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        exclude = ("slug", "created_at", "updated_at")
        widgets = {"summary": forms.Textarea(attrs={"rows": 3}), "problem_statement": forms.Textarea(attrs={"rows": 5}), "proposed_solution": forms.Textarea(attrs={"rows": 5}), "why_it_matters": forms.Textarea(attrs={"rows": 4}), "contribution_details": forms.Textarea(attrs={"rows": 4})}


class LeadershipMemberForm(forms.ModelForm):
    class Meta:
        model = LeadershipMember
        exclude = ("slug", "created_at", "updated_at")
        widgets = {
            "short_bio": forms.Textarea(attrs={"rows": 3}),
            "full_bio": forms.Textarea(attrs={"rows": 6}),
        }


class ProjectUpdateForm(forms.ModelForm):
    class Meta:
        model = ProjectUpdate
        fields = ["title", "summary", "work_completed", "learning", "blocker", "next_step", "category", "project", "programme", "cohort", "milestone", "external_url", "evidence_image", "image_alt"]
        widgets = {name: forms.Textarea(attrs={"rows": 4}) for name in ("summary", "work_completed", "learning", "blocker", "next_step")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["project"].queryset = Project.objects.filter(is_published=True, is_archived=False)
        self.fields["programme"].queryset = Programme.objects.filter(is_published=True)
        self.fields["cohort"].queryset = Cohort.objects.filter(is_published=True)
        self.fields["milestone"].queryset = Milestone.objects.filter(is_public=True, project__is_published=True, project__is_archived=False)

    def save(self, commit=True, author=None):
        update = super().save(commit=False)
        update.author = author
        update.status = "submitted"
        update.submitted_at = timezone.now()
        if commit:
            update.save()
        return update


class FestivalRegistrationForm(HoneypotMixin, forms.ModelForm):
    website = forms.CharField(required=False, widget=forms.HiddenInput, label="Leave this field empty")
    consent = forms.BooleanField(required=True, label="I agree to the privacy notice & terms of participation")

    class Meta:
        model = FestivalRegistration
        fields = [
            "full_name", "phone", "email", "state", "city",
            "tech_skill", "interested_in_hackathon", "consent"
        ]
        widgets = {
            "state": forms.Select(),
            "city": forms.Select(),
            "interested_in_hackathon": forms.RadioSelect(choices=(("yes", "Yes, I am interested in the hackathon"), ("no", "No, I am only attending the festival"))),
        }

    def clean_phone(self):
        return normalize_nigerian_phone(self.cleaned_data["phone"])

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if FestivalRegistration.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("You have already registered for the festival with this email address.")
        return email

    def clean(self):
        data = super().clean()
        state, city = data.get("state"), data.get("city")
        if state not in NIGERIA_LOCATIONS:
            self.add_error("state", "Select a valid Nigerian state.")
        elif city not in NIGERIA_LOCATIONS[state]:
            self.add_error("city", "Select a city in the chosen state.")
        return data


class CommunityRegistrationForm(forms.ModelForm):
    """Validate the multi-step community form before any personal data is saved."""

    MULTI_VALUE_FIELDS = ("links", "tech_areas", "reasons_joining", "activities", "learning_format", "contributions", "opportunities", "hackathon_areas")
    REQUIRED_FIELDS = (
        "full_name", "email", "location", "participant_type",
        "tools_languages", "tech_experience", "years_in_tech", "goals", "learning_topics",
        "teaching_interest",
    )

    class Meta:
        model = CommunityRegistration
        fields = [
            "full_name", "preferred_name", "email", "location", "preferred_channel", "links",
            "participant_type", "tech_areas", "tools_languages", "tech_experience", "years_in_tech",
            "current_project", "proud_achievement", "reasons_joining", "goals", "learning_topics",
            "activities", "learning_format", "contributions", "teaching_interest", "teaching_topic",
            "opportunities", "valuable_expectations", "participation_frequency", "announcement_consent",
            "rules_agreement", "additional_info", "hackathon_interest", "hackathon_areas", "hackathon_other",
        ]

    def __init__(self, *args, **kwargs):
        self.hackathon_interest_choice = ""
        if args:
            data = args[0].copy()
            # Community communication is email-only. Keep the legacy model field
            # populated without exposing a redundant choice in the public form.
            data["preferred_channel"] = "Email"
            # HTML radios use readable Yes/No labels; the model stores a boolean.
            self.hackathon_interest_choice = args[0].get("hackathon_interest", "").strip().lower()
            data["hackathon_interest"] = self.hackathon_interest_choice == "yes"
            for field in self.MULTI_VALUE_FIELDS:
                data[field] = ", ".join(value.strip() for value in args[0].getlist(field) if value.strip())
            args = (data, *args[1:])
        super().__init__(*args, **kwargs)
        self.fields["preferred_channel"].required = False
        for field in self.REQUIRED_FIELDS:
            self.fields[field].required = True

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean(self):
        data = super().clean()
        if self.hackathon_interest_choice not in {"yes", "no"}:
            self.add_error("hackathon_interest", "Select Yes or No for hackathon interest.")
        for field in ("tech_areas", "reasons_joining", "activities", "learning_format", "contributions"):
            if not data.get(field):
                self.add_error(field, "Select at least one option.")
        if not data.get("rules_agreement"):
            self.add_error("rules_agreement", "You must agree to the community rules.")
        if data.get("teaching_interest") == "Yes" and not data.get("teaching_topic"):
            self.add_error("teaching_topic", "Please tell us what you could teach or host.")
        if data.get("hackathon_interest"):
            if not data.get("hackathon_areas"):
                self.add_error("hackathon_areas", "Select at least one hackathon area.")
            if "Other" in data.get("hackathon_areas", "") and not data.get("hackathon_other"):
                self.add_error("hackathon_other", "Please specify the other hackathon area.")
        else:
            data["hackathon_areas"] = ""
            data["hackathon_other"] = ""
        return data


class HackathonIdeaSubmissionForm(forms.ModelForm):
    MULTI_VALUE_FIELDS = ("roles", "top_tasks", "supporting_materials_types")
    REQUIRED_FIELDS = (
        "full_name", "email", "phone", "location", "submission_type", "roles", "experience_level",
        "need_team_members", "idea_title", "one_sentence_description", "problem_solved",
        "who_experiences_problem", "current_handling", "proposed_solution", "main_features",
        "differentiation", "category", "target_beneficiaries", "impact", "top_tasks",
        "worked_on_before", "current_stage", "can_attend_full_period", "willing_to_present",
    )

    class Meta:
        model = HackathonIdeaSubmission
        exclude = ("invitation", "submission_id", "status", "assigned_judge", "admin_notes", "score", "created_at")

    def __init__(self, *args, **kwargs):
        if args:
            data = args[0].copy()
            for field in self.MULTI_VALUE_FIELDS:
                separator = "\n" if field == "top_tasks" else ", "
                data[field] = separator.join(value.strip() for value in args[0].getlist(field) if value.strip())
            raw_names = args[0].getlist("team_member_name") if hasattr(args[0], "getlist") else []
            raw_contacts = args[0].getlist("team_member_contact") if hasattr(args[0], "getlist") else []
            if raw_names or raw_contacts:
                members = []
                for n, c in zip(raw_names, raw_contacts):
                    n_str = n.strip()
                    c_str = c.strip()
                    if n_str or c_str:
                        members.append(f"{n_str} — {c_str}" if (n_str and c_str) else (n_str or c_str))
                data["team_members"] = "\n".join(members)
            args = (data, *args[1:])
        super().__init__(*args, **kwargs)
        for field in self.REQUIRED_FIELDS:
            self.fields[field].required = True

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean(self):
        data = super().clean()
        if data.get("submission_type") == "Team":
            if not data.get("team_name"):
                self.add_error("team_name", "Team name is required for a team submission.")

            raw_names = self.data.getlist("team_member_name") if hasattr(self.data, "getlist") else []
            raw_contacts = self.data.getlist("team_member_contact") if hasattr(self.data, "getlist") else []
            if raw_names or raw_contacts:
                pairs = list(zip(raw_names, raw_contacts))
                non_empty_pairs = [(n.strip(), c.strip()) for n, c in pairs if n.strip() or c.strip()]
                if len(non_empty_pairs) > 5 or len(pairs) > 5:
                    self.add_error("team_members", "A maximum of 5 team members is allowed.")
                elif not non_empty_pairs:
                    self.add_error("team_members", "Please list at least one team member.")
                else:
                    for i, (name, contact) in enumerate(non_empty_pairs, 1):
                        if not name:
                            self.add_error("team_members", f"Name is required for Member {i}.")
                        elif not contact:
                            self.add_error("team_members", f"Contact details are required for Member {i}.")
            else:
                tm_val = (data.get("team_members") or "").strip()
                if not tm_val:
                    self.add_error("team_members", "This field is required for a team submission.")
                else:
                    lines = [l for l in tm_val.splitlines() if l.strip()]
                    if len(lines) > 5:
                        self.add_error("team_members", "A maximum of 5 team members is allowed.")
        else:
            data["team_name"] = ""
            data["team_members"] = ""

        if "Other" in data.get("roles", "") and not data.get("role_other"):
            self.add_error("role_other", "Please specify the other role.")
        if data.get("category") == "Other" and not data.get("category_other"):
            self.add_error("category_other", "Please specify the other category.")
        if data.get("need_team_members") == "Yes" and not data.get("looking_for_skills"):
            self.add_error("looking_for_skills", "Tell us which skills you are looking for.")
        if not data.get("agree_review"):
            self.add_error("agree_review", "You must agree to idea review.")
        if not data.get("agree_rules"):
            self.add_error("agree_rules", "You must agree to the hackathon rules.")
        return data
