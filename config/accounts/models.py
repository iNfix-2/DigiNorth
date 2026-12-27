from django.conf import settings
from django.db import models
from django.db.models.functions import Lower


class DigiMailIdentity(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    issuer = models.CharField(max_length=255)
    subject = models.CharField(max_length=255)
    last_logout_at = models.PositiveBigIntegerField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['issuer', 'subject'], name='unique_hub_digimail_identity')]


class DigiMailSession(models.Model):
    identity = models.ForeignKey(DigiMailIdentity, on_delete=models.CASCADE)
    session = models.OneToOneField('sessions.Session', on_delete=models.CASCADE)
    issued_at = models.PositiveBigIntegerField()


class DigiMailLogoutReceipt(models.Model):
    jwt_id = models.CharField(max_length=128, unique=True)
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)


class EmailIdentity(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="email_identity",
    )
    email = models.EmailField()
    development_only = models.BooleanField(default=False, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="accounts_unique_login_email"),
        ]

    def __str__(self):
        return self.email


class Role(models.TextChoices):
    MEMBER = "member", "Member"
    AMBASSADOR = "ambassador", "Ambassador"
    MANAGEMENT = "management", "Management"


class Scope(models.TextChoices):
    ECOSYSTEM = "ecosystem", "DigiNorth Ecosystem"
    ACADEMY = "academy", "Emerging Tech Academy"


class RoleAssignment(models.Model):
    identity = models.ForeignKey(EmailIdentity, on_delete=models.CASCADE, related_name="assignments")
    role = models.CharField(max_length=16, choices=Role)
    scope = models.CharField(max_length=16, choices=Scope)
    active = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("identity", "scope", "role"), name="accounts_unique_scoped_role",
            ),
            models.UniqueConstraint(
                fields=("identity",), condition=models.Q(active=True, is_default=True),
                name="accounts_unique_active_default",
            ),
            models.CheckConstraint(condition=models.Q(role__in=Role.values), name="accounts_valid_role"),
            models.CheckConstraint(condition=models.Q(scope__in=Scope.values), name="accounts_valid_scope"),
        ]

    def __str__(self):
        return f"{self.get_scope_display()} / {self.get_role_display()}"


class LoginWindow(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    ends_at = models.DateTimeField(db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)


class SignInLink(models.Model):
    """A link that signs one person in once, sent to their own address when they ask for it on the sign-in page.

    Only a hash of the secret is kept, so reading the database can never sign anyone in. The link expires quickly and
    works once. Opening it shows a page with a button: mail programs and link checkers that open it are not enough."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    digest = models.CharField(max_length=64, unique=True)
    destination = models.CharField(max_length=300, blank=True)
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    expires = models.DateTimeField()
    used = models.DateTimeField(null=True, blank=True)
