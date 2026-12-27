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


DECEMBER_ADDITIONS = {
    UUID("810d55ba-c8a2-43a7-8d0d-7791c8e0220f"),
    UUID("f8ae3557-006a-428b-a6e2-8c6a5f9f321c"),
    UUID("815355a7-6ae3-4222-b04f-02fd070d22d7"),
}


class Command(BaseCommand):
    help = "Approve and notify the frozen December 2026 registration cohort."

    def add_arguments(self, parser):
        parser.add_argument("manifest")
        parser.add_argument("--december-additions", action="store_true")
        parser.add_argument("--send",action="store_true")

    def handle(self,*args,**opts):
        refs=[UUID(v) for v in Path(opts["manifest"]).read_text().splitlines()]
        rows=ApplicantIntake.objects.filter(reference__in=refs)
        additions = opts["december_additions"]
        expected = len(DECEMBER_ADDITIONS) if additions else 37
        if additions and set(refs) != DECEMBER_ADDITIONS:
            raise CommandError("December additions manifest mismatch")
        if len(refs)!=expected or rows.count()!=expected or len({r.email.casefold() for r in rows})!=expected:
            raise CommandError("Frozen cohort mismatch")
        actor=RoleAssignment.objects.get(identity__email="admin@diginorth.net",scope="ecosystem",role="management",active=True)
        for r in rows:
            identity=EmailIdentity.objects.filter(email__iexact=r.email).first()
            if identity and (identity.development_only or not identity.user.is_active or r.identity_id not in (None,identity.pk)):
                raise CommandError("Identity mismatch")
        self.stdout.write(f"Reconciled {expected} unique recipients")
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
            batch = "20261221" if additions else "20261217"
            result=resend.Emails.send(audit.envelope,{"idempotency_key":f"dn-approval-{batch}-{ref}"})
            from config.engage.sent import keep
            keep(f"approval:{batch}:{ref}",audit.envelope["to"][0],audit.envelope["subject"],audit.envelope.get("html",""),audit.envelope.get("text",""),
                 provider_id=result.get("id","") if isinstance(result,dict) else getattr(result,"id",""),kind="approval")
            RegistrationApproval.objects.filter(pk=audit.pk,provider_id="").update(provider_id=result["id"],delivery="accepted",envelope={})
            time.sleep(.65)
        self.stdout.write("Approved cohort processed")
