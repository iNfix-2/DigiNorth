from datetime import timedelta
from uuid import uuid4

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from config.accounts.models import EmailIdentity
from config.accounts.throttle import APPLY_LIMIT, BUSY, LINKS_PER_EMAIL, _take_attempt, visitor
from .forms import ActivationForm
from .invitations import deliver_email, provider_message_id
from .models import ApplicantIntake, PortalApplication
from .portal_forms import PersonalForm


def short_join():
    from config.behaviour.features import for_web
    return for_web("short_join")


class StartForm(PersonalForm):
    consent = forms.BooleanField(label="I agree to DigiNorth using these details to set up my application and contact me about it.")


def owner_intake(user):
    identity = getattr(user, "email_identity", None)
    if identity and not identity.development_only:
        row = ApplicantIntake.objects.filter(email__iexact=identity.email).first()
        if row and row.identity_id is None:
            ApplicantIntake.objects.filter(pk=row.pk,identity=None).update(identity=identity)
            row.refresh_from_db()
        if row and row.identity_id == identity.pk:
            return row


def application_state(row):
    """Whether this person's application form still matters.
    sent: they sent it. needed: not approved yet, so the form is how they are reviewed.
    settled: approved and an active member, so the rest of the form is optional and nothing is waiting on it.
    account: approved, but no active member workspace yet, so what they need is account setup, not the form."""
    from config.accounts.models import Role, RoleAssignment
    from .models import Membership, MembershipStatus, RegistrationApproval
    if row.application_id:
        return "sent"
    if not RegistrationApproval.objects.filter(intake=row).exists():
        return "needed"
    if row.identity_id and RoleAssignment.objects.filter(identity_id=row.identity_id, role=Role.MEMBER, active=True).exists() \
            and Membership.objects.filter(identity_id=row.identity_id, status=MembershipStatus.ACTIVE).exists():
        return "settled"
    return "account"


def settled_member(row):
    """Release 1 (switch app_settled): an approved, active member whose unsent form should no longer look like a to-do."""
    from config.behaviour.features import feature
    return bool(row) and feature("app_settled") and application_state(row) == "settled"


def queue_intake(email, name, application=None, renew=False, personal=None, outreach_token=None):
    with transaction.atomic():
        defaults = {"name":name, "application":application}
        if personal and not application:
            defaults.update(draft={"personal":personal}, confirmed=["personal"])
        row, created = ApplicantIntake.objects.select_for_update().get_or_create(
            email=email.lower(), defaults=defaults)
        if created and outreach_token:
            from config.operations.models import OutreachRecipient
            OutreachRecipient.objects.filter(token=outreach_token, delivery__email__iexact=email,
                clicked__isnull=False, registration=None).update(registration=row)
        if application and not row.application_id:
            row.application = application
            row.save(update_fields=["application"])
        if not created and renew and row.requested < timezone.now() - timedelta(minutes=15):
            row.invite_version += 1
            row.requested = timezone.now()
            row.provider_id = ""
            row.save(update_fields=["invite_version","requested","provider_id"])
        if created or renew and not row.provider_id:
            short = short_join()   # decided now: the email goes after this request, when the app's mark is gone
            transaction.on_commit(lambda: send_invite(row.pk, short=short))
    return row


def invitation_html(body, action, url):
    origin = settings.PUBLIC_BASE_URL.rstrip("/")
    return render_to_string("portal/invitation_email.html", {
        "body": body, "action": action, "url": url,
        "logo_url": origin + static("images/diginorth-email-logo.png"),
        "photo_url": origin + static("images/community-invitation.jpg"),
    })


def send_invite(pk, short=None):
    row = ApplicantIntake.objects.get(pk=pk)
    short = short_join() if short is None else short
    if row.provider_id:
        return
    existing = EmailIdentity.objects.filter(email__iexact=row.email).exists()
    # Stable across retries. Only the email recipient gets the signed credential.
    token = signing.Signer(salt="applicant-activation").sign_object([str(row.reference),row.invite_version])
    path = reverse("login") if existing else reverse("intake-activate",args=[token])
    url = settings.PUBLIC_BASE_URL.rstrip("/") + path
    action = "Sign in to your dashboard" if existing else "Create your account"
    body = ("Your submitted application is saved." if row.application_id else
            "Your details are saved. Create your account, choose your interests and send: that's all for now." if short else
            "Your details are saved. Open your dashboard to complete your onboarding checklist at your own pace.")
    try:
        result = deliver_email(row.email,"Your DigiNorth application dashboard",
            invitation_html(body, action, url),
            f"{body}\n\n{action}: {url}",idempotency_key=f"applicant-{row.reference}-{row.invite_version}")
        message_id = provider_message_id(result)
        if not message_id:
            raise ValueError("No provider receipt")
    except Exception as error:
        ApplicantIntake.objects.filter(pk=pk,invite_version=row.invite_version).update(mail_error=type(error).__name__)
        return
    ApplicantIntake.objects.filter(pk=pk,invite_version=row.invite_version).update(provider_id=message_id,mail_error="")


@never_cache
@require_http_methods(["GET","POST"])
def start(request):
    if request.user.is_authenticated and owner_intake(request.user):
        return redirect("intake-checklist")
    form = StartForm(request.POST if request.method=="POST" else None)
    if request.method=="POST" and form.is_valid():
        email = form.cleaned_data["email"].lower()
        now = timezone.now()
        busy = "" if _take_attempt("intake:"+visitor(request),APPLY_LIMIT,now) else BUSY
        if not busy and not _take_attempt("intake-email:"+email,LINKS_PER_EMAIL,now):
            busy = "We have already sent several links to this email address. Check your inbox and spam folder, or try again in 15 minutes."
        if busy:
            form.add_error(None,busy)
            return render(request,"portal/apply.html",{"form":form,"step":"personal","step_title":"Your details","public_start":True,"short":short_join()},status=429)
        app = PortalApplication.objects.filter(email__iexact=email).first()
        personal = {key:form.cleaned_data[key] for key in PersonalForm.base_fields}
        personal["email"] = email
        row = queue_intake(email,personal["full_name"],app,renew=True,personal=personal,outreach_token=request.session.pop("outreach_click",None))
        from config.engage.shares import note_registration
        note_registration(request, row)
        return redirect("intake-sent")
    return render(request,"portal/apply.html",{"form":form,"step":"personal","step_title":"Your details","public_start":True,"short":short_join()})


def stale_link(request, message, status):
    """An account link that no longer works, with the way to a new one."""
    return render(request,"accounts/invitation_state.html",{"state":"This link has stopped working","message":message,
        "link":("Get a new link",reverse("portal-home"))},status=status)


@never_cache
@require_http_methods(["GET","POST"])
def activate(request, token):
    try:
        ref, version = signing.Signer(salt="applicant-activation").unsign_object(token)
    except (signing.BadSignature, ValueError, TypeError):
        return stale_link(request,"Part of it may be missing. Open it from your email again, or get a new one.",400)
    with transaction.atomic():
        row = ApplicantIntake.objects.select_for_update().filter(reference=ref,invite_version=version).first()
        if not row:
            return stale_link(request,"A newer link was sent to your email after this one. Use the newest email, or get another link.",404)
        mobile = getattr(request, "mobile_api", False)
        if mobile and request.POST.get("email","").strip().casefold() != row.email.casefold():
            return stale_link(request, "Check your email address and link.", 400)
        approved = hasattr(row,"approval")
        if approved:
            request.session["approval_registration"]=str(row.reference)
        if row.identity_id or EmailIdentity.objects.filter(email__iexact=row.email).exists():
            messages.info(request,"You already have an account. Sign in to continue.")
            return redirect("login")
        if row.requested < timezone.now()-timedelta(days=7):
            return stale_link(request,"Account links work for seven days. Get a new one to continue.",400)
        first, _, last = row.name.partition(" ")
        user = get_user_model()(username=uuid4().hex,email=row.email,first_name=first,last_name=last)
        form = ActivationForm(request.POST if request.method=="POST" else None,user=user)
        if request.method=="POST" and form.is_valid():
            try:
                with transaction.atomic():
                    user.set_password(form.cleaned_data["password1"])
                    user.save()
                    row.identity = EmailIdentity.objects.create(user=user,email=row.email)
                    row.save(update_fields=["identity"])
                    from config.operations.models import OutreachRecipient
                    OutreachRecipient.objects.filter(registration=row,registered=None).update(registered=timezone.now())
            except IntegrityError:
                return redirect("login")
            if mobile:
                request.mobile_activated = user
            else:
                login(request,user,backend="config.accounts.backends.EmailBackend")
            if approved:
                from .approvals import grant
                grant(row)
                return redirect("approval-resume")
            return redirect("dashboard")
        if mobile:
            request.mobile_errors = form.errors
    response = render(request,"portal/account.html",{"heading":"Create your DigiNorth account",
        "form":form,"intro":"Choose a password to access your onboarding checklist.","button":"Create account"})
    response["Referrer-Policy"] = "same-origin"
    return response


@never_cache
@login_required
def checklist(request):
    from .portal import steps
    row = owner_intake(request.user)
    if not row:
        return redirect("dashboard")
    app = row.application
    from .approvals import LABELS as names, progress
    sequence, completed, available = progress(row)
    from .portal import idea_later
    items = [(f"{names[s]} (skipped for now)" if s == "idea" and idea_later(row.draft) else names[s],
              bool(app or s in row.confirmed), reverse("portal-step",args=[s])
              if not app and sequence.index(s)<=sequence.index(available) else "") for s in sequence]
    return render(request,"portal/checklist.html",{"items":items,"app":app,"name":row.name,"settled":settled_member(row),
        "continue_url": reverse("portal-step", args=[available]) if not app else "",
        "continue_label": names[available], "completed":completed,"total":len(items)})
