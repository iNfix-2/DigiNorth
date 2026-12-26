"""Remove the isolated local demonstration dataset without touching real data."""

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from config.accounts.models import EmailIdentity, Role, RoleAssignment
from config.people import models as people


MANAGEMENT_EMAIL = "management@diginorth.test"


class Command(BaseCommand):
    help = "Remove confirmed synthetic local data while retaining the management account."

    def add_arguments(self, parser):
        parser.add_argument(
            "--confirm", action="store_true",
            help="Acknowledge that this only runs against a confirmed synthetic local database.",
        )
        parser.add_argument(
            "--include-confirmed-non-development-identities", action="store_true",
            help=(
                "Also remove non-development identities only after their owner has explicitly "
                "confirmed they are disposable local test accounts."
            ),
        )
        parser.add_argument(
            "--include-confirmed-non-demo-operational-records", action="store_true",
            help=(
                "Also remove non-demo operational records only after their owner has explicitly "
                "confirmed they are disposable local test data."
            ),
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if not options["confirm"]:
            raise CommandError("Pass --confirm after verifying the database contains only synthetic data.")

        manager = EmailIdentity.objects.select_related("user").filter(
            email=MANAGEMENT_EMAIL, development_only=True,
        ).first()
        if manager is None:
            raise CommandError("The isolated management account was not found; refusing to clean data.")
        if (
            EmailIdentity.objects.exclude(development_only=True).exists()
            and not options["include_confirmed_non_development_identities"]
        ):
            raise CommandError(
                "A non-development identity exists; refusing to remove potentially genuine data. "
                "Use --include-confirmed-non-development-identities only after explicit owner confirmation."
            )
        if not RoleAssignment.objects.filter(identity=manager, role=Role.MANAGEMENT, active=True).exists():
            raise CommandError("The management account has no active management workspace; refusing to continue.")

        # All root operational records must be marked demo. Models without a
        # demo field are children of those roots and are deleted only after this
        # check establishes that the database is the isolated seed dataset.
        for model in apps.get_app_config("operations").get_models():
            if (
                any(field.name == "demo" for field in model._meta.fields)
                and model.objects.filter(demo=False).exists()
                and not options["include_confirmed_non_demo_operational_records"]
            ):
                raise CommandError(
                    f"{model._meta.label} contains non-demo data; refusing to continue. "
                    "Use --include-confirmed-non-demo-operational-records only after explicit owner confirmation."
                )

        removed = {}

        def purge(model, queryset=None):
            count, _ = (queryset if queryset is not None else model.objects.all()).delete()
            if count:
                removed[model._meta.label] = removed.get(model._meta.label, 0) + count

        # Model declaration order is parent-first, so reverse it to satisfy
        # PROTECT relationships while retaining the schema and configuration.
        for model in reversed(list(apps.get_app_config("operations").get_models())):
            purge(model)

        manager_assignments = RoleAssignment.objects.filter(identity=manager)
        synthetic_identities = EmailIdentity.objects.exclude(pk=manager.pk)
        synthetic_user_ids = list(synthetic_identities.values_list("user_id", flat=True))

        for model in (
            people.ApplicationDocument, people.AuditEvent, people.Application,
            people.Appointment, people.Invitation, people.FollowUp, people.SupportNote,
            people.SupportCase, people.SupportAssignment, people.RequirementReview,
            people.RequirementCompletion,
        ):
            purge(model)
        purge(people.Membership)
        purge(people.ProgramReference)
        purge(people.Profile)
        purge(people.WorkspaceGrant, people.WorkspaceGrant.objects.exclude(workspace__in=manager_assignments))
        purge(RoleAssignment, RoleAssignment.objects.exclude(identity=manager))
        purge(EmailIdentity, synthetic_identities)
        users = get_user_model().objects.filter(pk__in=synthetic_user_ids)
        count = users.count()
        users.delete()
        if count:
            removed["auth.User"] = count

        # These rate-limit windows belong to the disposable local accounts;
        # clearing them prevents a previous test login from locking the retained
        # management account out of the newly clean environment.
        purge(apps.get_model("accounts", "LoginWindow"))

        self.stdout.write(self.style.SUCCESS(
            f"Removed {sum(removed.values())} synthetic rows; retained {MANAGEMENT_EMAIL}."
        ))
