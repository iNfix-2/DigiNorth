import os
from secrets import token_urlsafe

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from config.accounts.access import development_accounts_enabled
from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope

ACCOUNTS = (
    (Role.MEMBER, Scope.ECOSYSTEM, "Alex", "Morgan"),
    (Role.AMBASSADOR, Scope.ACADEMY, "Jordan", "Lee"),
    (Role.MANAGEMENT, Scope.ECOSYSTEM, "John", "Okojere"),
)


class Command(BaseCommand):
    help = "Create DigiNorth local development accounts and print newly generated passwords."

    def add_arguments(self, parser):
        parser.add_argument("--rotate-passwords", action="store_true", help="Replace existing test passwords.")

    def handle(self, *args, **options):
        if not development_accounts_enabled():
            raise CommandError("Requires DJANGO_DEBUG=1 and DIGINORTH_DEV_ACCOUNTS=1.")
        users = get_user_model().objects
        results = []
        passwords = set()
        with transaction.atomic():
            for role, scope, first_name, last_name in ACCOUNTS:
                email = f"{role}@diginorth.test"
                identity = EmailIdentity.objects.select_related("user").filter(email__iexact=email).first()
                if identity and (
                    not identity.development_only or identity.user.is_staff or identity.user.is_superuser
                ):
                    raise CommandError(f"Refusing to modify existing account {email}.")
                if identity is None and (users.filter(username__iexact=email) | users.filter(email__iexact=email)).exists():
                    raise CommandError(f"Refusing to reuse existing account {email}.")

                user = identity.user if identity else get_user_model()(
                    username=email, email=email, first_name=first_name, last_name=last_name,
                )
                if identity is None or options["rotate_passwords"]:
                    supplied = os.environ.get(f"DIGINORTH_{role.upper()}_PASSWORD") or None
                    password = supplied or token_urlsafe(24)
                    if password in passwords:
                        raise CommandError("Each development account requires a separate password.")
                    if len(password) > 4096:
                        raise CommandError(f"Development password for {email} is too long.")
                    passwords.add(password)
                    try:
                        validate_password(password, user)
                    except ValidationError as error:
                        raise CommandError(f"Invalid development password for {email}: {' '.join(error.messages)}") from error
                    user.set_password(password)
                    user.save()
                    results.append(f"{email}  {password}" if supplied is None else f"{email}  (password supplied via environment)")
                else:
                    results.append(f"{email}  (existing password retained)")

                if identity is None:
                    identity = EmailIdentity.objects.create(user=user, email=email, development_only=True)
                    RoleAssignment.objects.create(identity=identity, role=role, scope=scope, is_default=True)

        for line in results:
            self.stdout.write(line)


