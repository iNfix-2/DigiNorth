from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from config.accounts.access import development_accounts_enabled
from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope
from config.people import models as m


class Command(BaseCommand):
    help = "Populate People with synthetic records for the local development accounts."

    @transaction.atomic
    def handle(self, *args, **options):
        if not development_accounts_enabled():
            raise CommandError("Requires DJANGO_DEBUG=1 and DIGINORTH_DEV_ACCOUNTS=1.")
        identities = {}
        for role in Role.values:
            identity = EmailIdentity.objects.filter(email=f"{role}@diginorth.test", development_only=True).first()
            if not identity:
                raise CommandError("Run seed_dev_accounts first.")
            identities[role] = identity

        management = self.workspace(identities[Role.MANAGEMENT], Role.MANAGEMENT, Scope.ECOSYSTEM)
        academy_management = self.workspace(identities[Role.MANAGEMENT], Role.MANAGEMENT, Scope.ACADEMY)
        ambassador = self.workspace(identities[Role.AMBASSADOR], Role.AMBASSADOR, Scope.ACADEMY)
        self.workspace(identities[Role.MEMBER], Role.MEMBER, Scope.ECOSYSTEM)
        self.workspace(identities[Role.MEMBER], Role.MEMBER, Scope.ACADEMY)
        for manager in (management, academy_management):
            for grant in m.Capability.values:
                if grant != m.Capability.APPOINT_MANAGEMENT:
                    m.WorkspaceGrant.objects.get_or_create(workspace=manager, capability=grant)

        sample = [
            (identities[Role.MEMBER], "Alex", "Morgan"),
            (self.person("aisha", "Aisha", "Muhammad"), "Aisha", "Muhammad"),
            (self.person("emeka", "Emeka", "Okafor"), "Emeka", "Okafor"),
            (self.person("fatima", "Fatima", "Yusuf"), "Fatima", "Yusuf"),
            (self.person("samuel", "Samuel", "Adamu"), "Samuel", "Adamu"),
            (self.person("zainab", "Zainab", "Bello"), "Zainab", "Bello"),
            (identities[Role.AMBASSADOR], "Martha", "Eboh"),
            (identities[Role.MANAGEMENT], "John", "Okojere"),
        ]
        now = timezone.now()
        for scope, manager in ((Scope.ECOSYSTEM, management), (Scope.ACADEMY, academy_management)):
            program, _ = m.ProgramReference.objects.get_or_create(
                scope=scope, name="Emerging Tech Academy", defaults={"academy": True},
            )
            for idx, (identity, _, _) in enumerate(sample):
                member, _ = m.Membership.objects.get_or_create(identity=identity, scope=scope, defaults={
                    "program": program, "track": ("Software Development", "Data & AI", "Product Design")[idx % 3],
                    "enrolled": idx in (1, 2, 4), "joined": timezone.localdate() - timedelta(days=idx * 7),
                })
                m.Profile.objects.get_or_create(identity=identity, defaults={
                    "location": "Kano, Nigeria", "interests": "Digital skills and community technology",
                    "education": "Computer Science" if idx % 2 else "", "skills": "Python, Django",
                })
                if idx < 6:
                    self.workspace(identity, Role.MEMBER, scope)
                    state = [m.ApplicationStatus.SUBMITTED, m.ApplicationStatus.ACCEPTED, m.ApplicationStatus.REVIEW,
                             m.ApplicationStatus.WAITLISTED, m.ApplicationStatus.REJECTED, m.ApplicationStatus.CLARIFY][idx]
                    m.Application.objects.get_or_create(applicant=identity, program=program, defaults={
                        "status": state, "submitted": now - timedelta(days=idx + 2),
                        "statement": "Synthetic application submitted for local workflow testing.",
                    })
                if scope == Scope.ACADEMY and idx in (0, 2, 3, 4):
                    assignment, _ = m.SupportAssignment.objects.get_or_create(member=member, ambassador=ambassador, defaults={
                        "status": [m.SupportStatus.SUPPORT, m.SupportStatus.TRACK, m.SupportStatus.TRACK,
                                   m.SupportStatus.FOLLOWUP, m.SupportStatus.INACTIVE][idx],
                    })
                    m.SupportCase.objects.get_or_create(assignment=assignment, subject="Program check-in", defaults={
                        "description": "Synthetic support case.", "status": m.CaseStatus.OPEN if idx % 2 else m.CaseStatus.RESOLVED,
                    })
                    m.FollowUp.objects.get_or_create(assignment=assignment, subject="Review learning progress", defaults={
                        "scheduled": now + timedelta(days=idx + 1 if idx != 4 else -2),
                        "status": m.FollowStatus.COMPLETE if idx == 4 else m.FollowStatus.SCHEDULED,
                        "outcome": "Reviewed learning plan." if idx == 4 else "",
                    })
            appointed = self.workspace(sample[1][0], Role.AMBASSADOR, scope)
            m.Appointment.objects.get_or_create(assignment=appointed, defaults={
                "appointed_by": manager, "responsibility": "Campus ambassador",
                "reason": "Synthetic local demonstration appointment.",
                "effective": timezone.localdate(), "status": m.AppointmentStatus.ACTIVE,
            })
        self.stdout.write(self.style.SUCCESS("People demonstration data is ready."))

    def workspace(self, identity, role, scope):
        return RoleAssignment.objects.get_or_create(identity=identity, role=role, scope=scope)[0]

    def person(self, key, first, last):
        email = f"people-demo-{key}@diginorth.test"
        existing = EmailIdentity.objects.filter(email__iexact=email).first()
        if existing:
            if not existing.development_only:
                raise CommandError(f"Refusing to reuse an existing identity for {email}.")
            return existing
        user = get_user_model().objects.create_user(username=email, email=email, first_name=first, last_name=last)
        return EmailIdentity.objects.create(user=user, email=email, development_only=True)

