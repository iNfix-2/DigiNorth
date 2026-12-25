"""Getting back in without asking an administrator: a password reset, a one-time sign-in link and a fresh setup email.

Every request page answers the same way whether or not the address has an account, so nobody can use it to find out who
is a member. Requests are limited per visitor and per address. Reset links, sign-in links and setup links are separate
secrets: none of them works as another. Opening a link only shows a page with a button, so a mail program or link checker
that opens it cannot use it up or sign anyone in.
"""
import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods

from .access import authorised_workspaces
from .forms import AddressForm
from .member_links import member_destination
from .models import EmailIdentity, SignInLink
from .throttle import _take_attempt, visitor

logger = logging.getLogger(__name__)

LINK_LIFE = timedelta(minutes=20)
REQUESTS_PER_VISITOR = 10      # in 15 minutes, for all three kinds together
REQUESTS_PER_ADDRESS = 3       # in 15 minutes, per kind
BACKEND = "config.accounts.backends.EmailBackend"
HELP = "If nothing arrives in a few minutes, check your spam folder, or reply to any DigiNorth email and we'll help."


def deliver_email(to, subject, html, text, *, idempotency_key):
    from config.people.invitations import deliver_email as send
    return send(to, subject, html, text, idempotency_key=idempotency_key)


def account_email(to, subject, body, action, url, key):
    """Send one account email with the DigiNorth design. Problems are logged, never shown, so the answer stays the same."""
    from config.people.intake import invitation_html
    try:
        deliver_email(to, subject, invitation_html(body, action, url), f"{body}\n\n{action}: {url}\n\n{HELP}", idempotency_key=key)
        return True
    except Exception as error:  # noqa: BLE001 - the person sees the same answer either way
        logger.warning("Account email %s was not sent (%s).", subject, type(error).__name__)
        return False


def allowed(request, kind, email):
    now = timezone.now()
    return (_take_attempt(f"recovery:{visitor(request)}", REQUESTS_PER_VISITOR, now)
            and _take_attempt(f"recovery:{kind}:{email.lower()}", REQUESTS_PER_ADDRESS, now))


def account_for(email):
    identity = (EmailIdentity.objects.filter(email__iexact=email, development_only=False, user__is_active=True)
                .select_related("user").first())
    return identity.user if identity else None


def origin():
    return settings.PUBLIC_BASE_URL.rstrip("/")


def page(request, view, **context):
    return render(request, "accounts/recovery.html", {"view": view, **context}, status=context.pop("status", 200))


# ---- Forgotten password ----------------------------------------------------------------------------------------------

@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def reset_request(request):
    form = AddressForm(request.POST or None, initial={"email": request.GET.get("email", "")[:254]})
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].lower()
        if not allowed(request, "reset", email):
            form.add_error(None, "That's a lot of requests. Wait a few minutes, then try again.")
            return page(request, "reset", form=form, status=429)
        user = account_for(email)
        if user:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            url = origin() + reverse("password-reset-confirm", args=[uid, token])
            account_email(user.email_identity.email, "Choose a new DigiNorth password",
                          "Someone asked to reset the password for your DigiNorth account. If it was you, choose a new password "
                          "with the button below. The link works once, for one hour. If it wasn't you, ignore this email: "
                          "your password stays the same.", "Choose a new password", url,
                          f"reset-{user.pk}-{token}")
        return page(request, "sent", email=email, what="a link to choose a new password")
    return page(request, "reset", form=form)


@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def reset_confirm(request, uid, token):
    try:
        user = get_user_model().objects.get(pk=force_str(urlsafe_base64_decode(uid)), is_active=True)
    except (TypeError, ValueError, OverflowError, get_user_model().DoesNotExist):
        user = None
    if user is None or not default_token_generator.check_token(user, token):
        return page(request, "expired", what="password link", again=reverse("password-reset"), status=400)
    form = SetPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()  # changing the password makes this link and any other reset link stop working
        messages.success(request, "Your new password is saved. Sign in with it now.")
        return redirect("login")
    return page(request, "choose", form=form, email=user.email_identity.email if hasattr(user, "email_identity") else "")


# ---- A one-time sign-in link -----------------------------------------------------------------------------------------

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def link_request(request):
    destination = member_destination(request.POST.get("next") or request.GET.get("next"))
    form = AddressForm(request.POST or None, initial={"email": request.GET.get("email", "")[:254]})
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].lower()
        if not allowed(request, "link", email):
            form.add_error(None, "That's a lot of requests. Wait a few minutes, then try again.")
            return page(request, "link", form=form, next=destination, status=429)
        user = account_for(email)
        if user and authorised_workspaces(user).exists():
            token = secrets.token_urlsafe(32)
            row = SignInLink.objects.create(user=user, digest=digest(token), destination=destination,
                                            expires=timezone.now() + LINK_LIFE)
            account_email(user.email_identity.email, "Your DigiNorth sign-in link",
                          "Here is the sign-in link you asked for. It works once, for 20 minutes, on the device where you open it. "
                          "If you didn't ask for it, ignore this email: nobody can use it without access to your inbox.",
                          "Sign in to DigiNorth", origin() + reverse("sign-in-link", args=[token]), f"sign-in-link-{row.pk}")
        return page(request, "sent", email=email, what="a sign-in link")
    return page(request, "link", form=form, next=destination)


@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def link_use(request, token):
    now = timezone.now()
    row = SignInLink.objects.filter(digest=digest(token), used=None, expires__gt=now).select_related("user").first()
    if row is None or not row.user.is_active:
        return page(request, "expired", what="sign-in link", again=reverse("sign-in-link-request"), status=400)
    if request.method == "GET":
        # Only the button signs in. Mail apps and link checkers open links by themselves.
        return page(request, "use", email=row.user.email_identity.email, token=token)
    if not claim_link(row, now):
        return page(request, "expired", what="sign-in link", again=reverse("sign-in-link-request"), status=400)
    login(request, row.user, backend=BACKEND)
    request.session.set_expiry(14 * 24 * 60 * 60)
    return redirect(member_destination(row.destination) or "dashboard")


@transaction.atomic
def claim_link(row, now):
    claimed = SignInLink.objects.filter(pk=row.pk, used=None, expires__gt=now).update(used=now)
    if claimed:
        SignInLink.objects.filter(user=row.user, used=None).update(used=now)
    return bool(claimed)


# ---- Approved, but the account was never set up ----------------------------------------------------------------------

@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def setup_request(request):
    form = AddressForm(request.POST or None, initial={"email": request.GET.get("email", "")[:254]})
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].lower()
        if not allowed(request, "setup", email):
            form.add_error(None, "That's a lot of requests. Wait a few minutes, then try again.")
            return page(request, "setup", form=form, status=429)
        from config.engage import delivery
        from config.engage.jobs import not_set_up, setup_one
        intake = not_set_up().filter(email__iexact=email).first()
        if intake:
            row = setup_one(intake, now=timezone.now(), wait=timedelta(minutes=10))
            if row:
                delivery.send_now(row.pk)
        return page(request, "sent", email=email, what="a link to set up your account")
    return page(request, "setup", form=form)
