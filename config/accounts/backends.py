from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.hashers import make_password
from django.db.models import Value
from django.db.models.functions import Lower

from .access import development_accounts_enabled
from .models import EmailIdentity
from .throttle import allow_login_attempt


class EmailBackend(ModelBackend):
    """Use provisioned email identities for DigiNorth and username for Django admin."""

    def user_can_authenticate(self, user):
        if not super().user_can_authenticate(user):
            return False
        identity = getattr(user, "email_identity", None)
        return not (identity and identity.development_only and not development_accounts_enabled())

    def authenticate(self, request, username=None, password=None, *, email=None, **kwargs):
        if email is None:
            if request is not None and not allow_login_attempt(request, username):
                return None
            return super().authenticate(request, username=username, password=password, **kwargs)
        if password is None:
            return None
        identity = (
            EmailIdentity.objects.select_related("user")
            .alias(login_email=Lower('email'))
            .filter(login_email=Lower(Value(email.strip())))
            .first()
        )
        if identity is None or (identity.development_only and not development_accounts_enabled()):
            make_password(password)
            return None
        user = identity.user
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None




