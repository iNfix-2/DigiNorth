from django import forms


class SignInForm(forms.Form):
    email = forms.EmailField(
        label="Email address", max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "username", "placeholder": "you@example.com", "autocapitalize": "none"}),
    )
    password = forms.CharField(
        label="Password", strip=False, max_length=4096,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "placeholder": "Enter your password"}),
    )
    remember = forms.BooleanField(label="Keep me signed in on this device", required=False, initial=True)


class AddressForm(forms.Form):
    email = forms.EmailField(
        label="Your email address", max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "email", "placeholder": "you@example.com", "autocapitalize": "none", "autofocus": True}),
    )
