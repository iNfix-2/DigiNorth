"""Sample data for showing Brain Break in staging: three labelled sample accounts, one sample team and one Week 1 task.

The accounts are ordinary staging accounts (@staging.example, like the rest of the staging data), so the management
pages, which refuse development-only accounts, can be shown too.

It runs only where development accounts are allowed (DJANGO_DEBUG=1 and DIGINORTH_DEV_ACCOUNTS=1) and on SQLite, so it
cannot touch the live MySQL database. Passwords go to a private file (mode 600) and are never printed."""
import os
from datetime import timedelta
from pathlib import Path
from secrets import token_urlsafe

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from config.accounts.access import development_accounts_enabled
from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.behaviour.features import set_feature
from config.brainbreak.models import ProjectMatch
from config.engage.models import Opening
from config.operations import models as om, policies as p
from config.people import models as pm

ACCOUNTS = (
    ("john.sample@staging.example", Role.MEMBER, "John", "Sample"),
    ("ada.lead@staging.example", Role.MEMBER, "Ada", "Lead (sample)"),
    ("rita.reviewer@staging.example", Role.MANAGEMENT, "Rita", "Reviewer (sample)"),
)
SWITCHES = ("brain_break", "bb_suggest", "team_first", "bb_remind")


class Command(BaseCommand):
    help = "Create Brain Break sample accounts, a sample team and a Week 1 task in a staging database."

    def add_arguments(self, parser):
        parser.add_argument("--logins", required=True, help="Private file the sample passwords are written to.")

    def handle(self, *args, **options):
        if not development_accounts_enabled():
            raise CommandError("Requires DJANGO_DEBUG=1 and DIGINORTH_DEV_ACCOUNTS=1.")
        if settings.DATABASES["default"]["ENGINE"] != "django.db.backends.sqlite3":
            raise CommandError("Sample data goes only into a SQLite staging database.")
        logins, lines = Path(options["logins"]), []
        with transaction.atomic():
            people = {}
            for email, role, first, last in ACCOUNTS:
                people[email], password = self.account(email, role, first, last)
                lines.append(f"{email}  {password}" if password else f"{email}  (password unchanged)")
            john, ada, rita = (people[email] for email, *_ in ACCOUNTS)
            for capability in set(pm.Capability.values) | set(p.GRANTS.values()):
                pm.WorkspaceGrant.objects.get_or_create(workspace=rita, capability=capability)
            task = om.Task.objects.filter(assignee=john, title="Week 1: Problem mapping (sample)").first()
            if task is None:
                om.Task.objects.create(scope=Scope.ECOSYSTEM, created_by=rita, title="Week 1: Problem mapping (sample)", assignee=john,
                                       reviewer=rita, due=timezone.now() + timedelta(days=14), status=om.Task.Status.ASSIGNED,
                                       instructions="Sample task for the Brain Break demonstration.")
            stage = om.ProjectStage.objects.filter(scope=Scope.ECOSYSTEM, demo=False).order_by("position").first()
            if stage is None:
                top = om.ProjectStage.objects.filter(scope=Scope.ECOSYSTEM, demo=False).count()
                stage = om.ProjectStage.objects.create(scope=Scope.ECOSYSTEM, name="Idea", position=top + 1)
            project = om.Project.objects.filter(title="Solar Study Hub (sample)").first()
            if project is None:
                project = om.Project.objects.create(scope=Scope.ECOSYSTEM, created_by=ada, lead=ada, stage=stage,
                                                    title="Solar Study Hub (sample)",
                                                    objectives="Sample team: solar charging points so students can charge phones during power cuts.")
                Opening.objects.create(project=project, opened_by=ada, looking_for="Anyone curious about solar power",
                                       roles="Research\nDesign\nElectronics", capacity=6,
                                       first_task="Which campus spot would you choose for a solar charging point, and why?")
            ProjectMatch.objects.get_or_create(game="campus", project=project, defaults={"added_by": rita})
        for key in SWITCHES:
            set_feature(key, True)
        if any(password for password in lines if "unchanged" not in password):
            logins.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(logins, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as out:
                out.write("Brain Break staging sample accounts. Staging only; never commit or share.\n" + "\n".join(lines) + "\n")
            os.chmod(logins, 0o600)
        for email, *_ in ACCOUNTS:
            self.stdout.write(f"ready: {email}")
        self.stdout.write(f"switches on here: {', '.join(SWITCHES)}. Passwords are in {logins} (not shown).")

    def account(self, email, role, first, last):
        identity = EmailIdentity.objects.select_related("user").filter(email__iexact=email).first()
        if identity:
            return RoleAssignment.objects.get(identity=identity, role=role), ""
        password = token_urlsafe(18)
        user = get_user_model().objects.create_user(username=email, email=email, password=password, first_name=first, last_name=last)
        identity = EmailIdentity.objects.create(user=user, email=email)
        return RoleAssignment.objects.create(identity=identity, role=role, scope=Scope.ECOSYSTEM, is_default=True), password
