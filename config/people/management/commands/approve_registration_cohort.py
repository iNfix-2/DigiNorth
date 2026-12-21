from datetime import timedelta
import time
from uuid import UUID
from pathlib import Path
import resend
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from config.accounts.models import EmailIdentity, RoleAssignment
from config.people.models import ApplicantIntake, RegistrationApproval
from config.people.approvals import grant,envelope


class Command(BaseCommand):
    help = "Approve and notify the frozen December 2026 registration cohort."

    def add_arguments(self, parser):
        parser.add_argument("manifest")
        parser.add_argument("--send",action="store_true")

    def handle(self,*args,**opts):
        refs=[UUID(v) for v in Path(opts["manifest"]).read_text().splitlines()]
        rows=ApplicantIntake.objects.filter(reference__in=refs)
        if len(refs)!=37 or rows.count()!=37 or len({r.email.casefold() for r in rows})!=37:
            raise CommandError("Frozen cohort mismatch")
        actor=RoleAssignment.objects.get(identity__email="admin@diginorth.net",scope="ecosystem",role="management",active=True)
        for r in rows:
            identity=EmailIdentity.objects.filter(email__iexact=r.email).first()
            if identity and (identity.development_only or not identity.user.is_active or r.identity_id not in (None,identity.pk)):
                raise CommandError("Identity mismatch")
        self.stdout.write("Reconciled 37 unique recipients")
        if not opts["send"]:return
        resend.api_key=settings.RESEND_API_KEY
        for ref in refs:
            with transaction.atomic():
                row=ApplicantIntake.objects.select_for_update().get(reference=ref)
                audit,_=RegistrationApproval.objects.get_or_create(intake=row,defaults={"actor":actor})
                if audit.provider_id:continue
                if audit.envelope and timezone.now() - audit.approved_at >= timedelta(hours=23):
                    raise CommandError("Unconfirmed send outside retry window. Reconcile with provider before retrying.")
                if not audit.envelope:
                    identity=EmailIdentity.objects.filter(email__iexact=row.email).first()
                    if row.identity_id and (not identity or row.identity_id != identity.pk):
                        raise CommandError("Registration identity changed; review before retry")
                    row.identity=identity
                    if not row.identity_id:
                        row.requested=timezone.now()
                        row.invite_version += 1
                    row.save(update_fields=["identity","requested","invite_version"])
                    grant(row)
                    audit.envelope=envelope(row)
                    audit.save(update_fields=["envelope"])
            result=resend.Emails.send(audit.envelope,{"idempotency_key":"dn-approval-20261217-"+str(ref)})
            RegistrationApproval.objects.filter(pk=audit.pk,provider_id="").update(provider_id=result["id"],delivery="accepted",envelope={})
            time.sleep(.65)
        self.stdout.write("Approved cohort processed")
