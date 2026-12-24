from io import BytesIO

from django import forms
from django.conf import settings
from django.utils import timezone
from PIL import Image, ImageOps

from config.accounts.models import Role, RoleAssignment

from . import models as m
from .access import eligible_ambassadors


class ProfileForm(forms.ModelForm):
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)

    class Meta:
        model = m.Profile
        fields = ("first_name", "last_name", "phone", "location", "education", "occupation", "institution", "department",
                  "academic_level", "skills", "interests", "biography")
        labels = {"phone": "Phone number", "biography": "About me"}
        help_texts = {
            "location": "Your town or city, for example Kaduna.", "education": "Your highest or current qualification.",
            "academic_level": "For example 300 level.", "skills": "Separate them with commas.",
            "interests": "What you would like to learn or build.", "biography": "A few sentences about you and your work.",
        }

    def clean(self):
        data = super().clean()
        protected = {"email", "role", "scope", "status", "permissions", "joined", "activated_at",
                     "identity", "identity_id", "membership", "is_active", "user", "user_id", "password"}
        if protected.intersection(self.data):
            raise forms.ValidationError("Protected account and membership fields cannot be edited here.")
        return data

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        if phone and (not all(ch in "+-(). 0123456789" for ch in phone) or sum(ch.isdigit() for ch in phone) < 7):
            raise forms.ValidationError("Enter a valid phone number.")
        return phone


class PhotoForm(forms.Form):
    photo = forms.FileField(required=False, label="Choose a photo", help_text="A clear picture of your face works best. JPEG, PNG or WebP.",
                            widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}))
    remove = forms.BooleanField(required=False, label="Remove my current photo")

    def clean(self):
        data = super().clean()
        if not self.errors and bool(data.get("photo")) == data.get("remove"):
            raise forms.ValidationError("Choose a picture or select removal.")
        return data

    def clean_photo(self):
        upload = self.cleaned_data["photo"]
        if upload is None:
            return None
        limit = settings.PROFILE_PHOTO_MAX_BYTES
        if upload.size > limit:
            raise forms.ValidationError(f"Choose an image no larger than {limit / (1024 * 1024):g} MB.")
        try:
            with Image.open(upload, formats=("JPEG", "PNG", "WEBP")) as image:
                image.verify()
            upload.seek(0)
            with Image.open(upload, formats=("JPEG", "PNG", "WEBP")) as image:
                if image.width * image.height > 12_000_000 or getattr(image, "is_animated", False):
                    raise ValueError
                picture = ImageOps.exif_transpose(image).convert("RGB")
                picture.thumbnail((384, 384))
                result = BytesIO()
                picture.save(result, format="JPEG", quality=85)
                return result.getvalue()
        except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError):
            raise forms.ValidationError("Choose a valid, static JPEG, PNG or WebP image up to 12 megapixels.")


class ActionForm(forms.Form):
    token = forms.UUIDField(widget=forms.HiddenInput)


class RequirementConfigForm(forms.ModelForm):
    class Meta:
        model = m.Requirement
        fields = ("source", "title", "description", "position", "required", "method", "material")
        labels = {"source": "Type of step", "position": "Order in the list", "required": "Everyone must finish this step",
                  "method": "Who confirms it", "material": "Text to read"}
        help_texts = {"material": "The approved guidelines or orientation instructions. The step opens once this is filled in."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["source"].disabled = True

    def clean(self):
        data = super().clean()
        source, method = data.get("source"), data.get("method")
        if source == m.Requirement.Source.GUIDELINES and method not in ("", m.Requirement.Method.MEMBER):
            self.add_error("method", "Guidelines use member acknowledgement.")
        if source == m.Requirement.Source.ORIENTATION and (data.get("material") or "").strip() and not method:
            self.add_error("method", "Choose who confirms orientation. Until you do, members see this step as \u201cNot open yet\u201d.")
        if source not in (m.Requirement.Source.GUIDELINES, m.Requirement.Source.ORIENTATION) and (method or data.get("material")):
            raise forms.ValidationError("This requirement uses its built-in completion rule.")
        return data


class CompletionForm(forms.Form):
    version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)


class MembershipForm(forms.ModelForm):
    token = forms.UUIDField(widget=forms.HiddenInput)
    class Meta:
        model = m.Membership
        fields = ("status", "program", "track")
    reason = forms.CharField(max_length=1000, widget=forms.Textarea)
    confirm_status = forms.BooleanField(required=False, label="Yes, change this person's membership status",
                                        help_text="Only needed when you choose a different status.")


class AssignForm(ActionForm):
    ambassador = forms.ModelChoiceField(queryset=RoleAssignment.objects.none())
    status = forms.ChoiceField(choices=m.SupportStatus.choices)
    active = forms.BooleanField(required=False, initial=True, label="Keep this assignment active")
    reason = forms.CharField(max_length=1000, required=False, widget=forms.Textarea, help_text="Needed when you replace the current ambassador.")

    def __init__(self, *args, workspace, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["ambassador"].queryset = eligible_ambassadors(workspace)

        self.fields["ambassador"].label_from_instance = lambda obj: obj.identity.user.get_full_name() or obj.identity.email


class EndAssignmentForm(ActionForm):
    reason = forms.CharField(max_length=1000, widget=forms.Textarea)
    confirm = forms.BooleanField(label="Yes, end this support")


class SupportStatusForm(ActionForm):
    status = forms.ChoiceField(choices=m.SupportStatus.choices, label="How are they doing?", widget=forms.RadioSelect)
    reason = forms.CharField(max_length=1000, widget=forms.Textarea)


class CaseForm(ActionForm):
    subject = forms.CharField(max_length=160)
    description = forms.CharField(max_length=3000, label="What is happening?", widget=forms.Textarea)
    priority = forms.ChoiceField(choices=m.SupportCase._meta.get_field("priority").choices)
    next_action = forms.CharField(max_length=250, required=False)


class CaseUpdateForm(ActionForm):
    note = forms.CharField(max_length=3000, widget=forms.Textarea)
    status = forms.ChoiceField(choices=m.CaseStatus.choices, widget=forms.RadioSelect)
    next_action = forms.CharField(max_length=250, required=False)


class FollowForm(ActionForm):
    subject = forms.CharField(max_length=160)
    scheduled = forms.DateTimeField(widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}))

    def clean_scheduled(self):
        scheduled = self.cleaned_data["scheduled"]
        if scheduled <= timezone.now():
            raise forms.ValidationError("Choose a future time.")
        return scheduled


class FollowOutcomeForm(ActionForm):
    status = forms.ChoiceField(choices=[(m.FollowStatus.COMPLETE, "Done"), (m.FollowStatus.ESCALATED, "Management needs to help")],
                               label="Result", widget=forms.RadioSelect)
    outcome = forms.CharField(max_length=3000, label="What happened?", widget=forms.Textarea)


class InvitationForm(ActionForm):
    role = forms.ChoiceField(choices=Role.choices, initial=Role.MEMBER, required=False)
    responsibility = forms.CharField(max_length=250, required=False, help_text="What they will look after.")
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField(label="Email address")
    phone = forms.CharField(max_length=32, required=False, label="Phone number")
    message = forms.CharField(max_length=2000, required=False, label="Personal message", widget=forms.Textarea(attrs={"rows": 4}),
                              help_text="Appears in the invitation email.")

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_role(self):
        return self.cleaned_data.get("role") or Role.MEMBER

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        if phone and (not all(ch in "+-(). 0123456789" for ch in phone) or sum(ch.isdigit() for ch in phone) < 7):
            raise forms.ValidationError("Enter a valid phone number.")
        return phone


class LegacyInvitationForm(ActionForm):
    """Compatibility endpoint used by older management clients; stores an email-only draft."""
    email = forms.EmailField()

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class ActivationForm(forms.Form):
    password1 = forms.CharField(strip=False, max_length=4096, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}), label="Create password")
    password2 = forms.CharField(strip=False, max_length=4096, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}), label="Confirm password")

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        data = super().clean()
        if data.get("password1") != data.get("password2"):
            self.add_error("password2", "Passwords do not match.")
        if data.get("password1"):
            from django.contrib.auth.password_validation import validate_password
            try:
                validate_password(data["password1"], self.user)
            except forms.ValidationError as error:
                self.add_error("password1", error)
        return data


class AppointmentForm(ActionForm):
    role = forms.ChoiceField(choices=[])
    responsibility = forms.CharField(max_length=250, help_text="What they will look after.")
    reason = forms.CharField(max_length=2000, widget=forms.Textarea)
    effective = forms.DateField(label="Starts on", widget=forms.DateInput(attrs={"type": "date"}))
    expires_on = forms.DateField(required=False, label="Last day", widget=forms.DateInput(attrs={"type": "date"}),
                                 help_text="They keep access until the end of this day.")

    def clean(self):
        data = super().clean()
        start, end = data.get("effective"), data.get("expires_on")
        if end and (end < timezone.localdate() or (start and end < start)):
            self.add_error("expires_on", "Choose a date on or after today and the effective date.")
        return data


class AppointmentUpdateForm(ActionForm):
    status = forms.ChoiceField(choices=m.AppointmentStatus.choices, label="Change to", widget=forms.RadioSelect)
    reason = forms.CharField(max_length=2000, widget=forms.Textarea)
    confirm = forms.BooleanField(label="Yes, make this change")


class DecisionForm(ActionForm):
    status = forms.ChoiceField(choices=[], label="Decision", widget=forms.RadioSelect)
    reason = forms.CharField(max_length=2000, widget=forms.Textarea)
    evidence = forms.CharField(max_length=1000, required=False, help_text="For example a meeting date or a document name.")
    confirm = forms.BooleanField(label="Yes, save this decision")


class ReviewRequirementForm(ActionForm):
    state = forms.ChoiceField(choices=m.RequirementReview.State.choices, label="Result", widget=forms.RadioSelect)
    reason = forms.CharField(max_length=2000, widget=forms.Textarea)

