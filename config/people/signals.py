from django.db.models.signals import post_save
from django.dispatch import receiver

from config.accounts.models import Role, RoleAssignment

from .models import Membership


@receiver(post_save, sender=RoleAssignment, dispatch_uid="people.ensure_member_record")
def ensure_member_record(sender, instance, raw, using, **kwargs):
    if not raw and instance.role == Role.MEMBER and instance.active:
        Membership.objects.using(using).get_or_create(identity_id=instance.identity_id, scope=instance.scope)



from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.utils import timezone


@receiver(user_logged_in, dispatch_uid="people.session_start")
def timestamp_session(sender, request, **kwargs):
    if request is not None:
        from .activity import record_event
        request.session["signed_in_at"] = timezone.now().timestamp()
        record_event(request, kwargs["user"], "Signed in")


@receiver(user_logged_out, dispatch_uid="people.session_end")
def record_logout(sender, request, user, **kwargs):
    from .activity import record_event
    if request is not None:
        record_event(request, user, "Signed out")


@receiver(post_save, sender="people.ApplicantIntake", dispatch_uid="people.mail_contact_for_registration")
def add_registration_contact(sender, instance, created, raw, using, **kwargs):
    if created and not raw:
        from config.operations.models import MailContact
        email = instance.email.strip().lower()
        MailContact.objects.using(using).get_or_create(email__iexact=email, defaults={
            "email": email, "name": (instance.name or email)[:100],
        })
