from django import forms
from django.contrib.auth import authenticate, get_user_model


class HubLoginForm(forms.Form):
    identifier = forms.CharField(
        label="Email or username",
        max_length=254,
        widget=forms.TextInput(
            attrs={
                "autocomplete": "username",
                "autofocus": True,
                "placeholder": "you@example.com",
            }
        ),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "current-password",
                "placeholder": "Enter your password",
            }
        ),
    )

    error_messages = {
        "invalid_login": "We couldn't sign you in with those details.",
        "inactive": "This account is not active.",
    }

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        identifier = (cleaned_data.get("identifier") or "").strip()
        password = cleaned_data.get("password")

        if not identifier or not password:
            return cleaned_data

        UserModel = get_user_model()
        username_field = UserModel.USERNAME_FIELD
        login_identifier = identifier

        # The current project uses Django's username-based auth, while the
        # Member Hub product direction is email-first. Resolve an unambiguous
        # email address back to the model's authentication field without
        # changing the staff/admin authentication flow.
        if username_field != "email" and "@" in identifier:
            matches = list(
                UserModel._default_manager.filter(email__iexact=identifier)[:2]
            )
            if len(matches) == 1:
                login_identifier = getattr(matches[0], username_field)

        self.user_cache = authenticate(
            self.request,
            **{username_field: login_identifier, "password": password},
        )

        if self.user_cache is None:
            raise forms.ValidationError(
                self.error_messages["invalid_login"],
                code="invalid_login",
            )

        if not self.user_cache.is_active:
            raise forms.ValidationError(
                self.error_messages["inactive"],
                code="inactive",
            )

        return cleaned_data

    def get_user(self):
        return self.user_cache
