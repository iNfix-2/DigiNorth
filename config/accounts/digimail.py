import re
import secrets
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .backends import EmailBackend
from .throttle import allow_login_attempt
from .access import WORKSPACE_SESSION_KEY, authorised_workspaces
from .models import DigiMailIdentity, DigiMailSession, EmailIdentity, Role, RoleAssignment, Scope


PENDING = 'hub_digimail_pending'
POPUP_RESULT = 'hub_digimail_popup_result'
FLOW_SECONDS = 300
POPUP_ID = re.compile(r'[a-f0-9]{32}')


def allowed_member(user):
    return (user.is_authenticated and not user.is_staff and not user.is_superuser
            and EmailBackend().user_can_authenticate(user)
            and not authorised_workspaces(user).exclude(role=Role.MEMBER).exists())


class DigiMailBackend(EmailBackend):
    def authenticate(self, request, **credentials):
        return None

    def get_user(self, user_id):
        user = super().get_user(user_id)
        if (settings.DIGIMAIL_LOGIN_ENABLED and user and allowed_member(user)
                and DigiMailIdentity.objects.filter(user=user, issuer=settings.DIGIMAIL_ISSUER).exists()):
            return user
        return None


@never_cache
@require_GET
@login_required
def home(request):
    from config.people.intake import owner_intake

    feature_enabled()
    if not allowed_member(request.user):
        return redirect('dashboard')
    from config.people.intake import settled_member
    intake = owner_intake(request.user)
    return render(request, 'accounts/member_hub.html', {
        'has_workspace': authorised_workspaces(request.user).exists(),
        'has_application': bool(intake),
        'application_settled': settled_member(intake),
    })


def oauth_client():
    from authlib.integrations.django_client import OAuth
    oauth = OAuth()
    return oauth.register(
        name='digimail', client_id=settings.DIGIMAIL_CLIENT_ID,
        client_secret=settings.DIGIMAIL_CLIENT_SECRET,
        server_metadata_url=settings.DIGIMAIL_ISSUER + '/.well-known/openid-configuration',
        client_kwargs={'scope': 'openid', 'code_challenge_method': 'S256',
                       'token_endpoint_auth_method': 'client_secret_basic', 'default_timeout': 10},
    )


def feature_enabled():
    if not settings.DIGIMAIL_LOGIN_ENABLED:
        raise Http404


def requested_popup(request):
    value = request.POST.get('popup', '')
    return value if POPUP_ID.fullmatch(value) else ''


from .member_links import member_destination


def finish(request, pending, destination, success=False):
    popup = pending.get('popup')
    if not popup:
        return redirect(destination)
    route = member_destination(destination) or reverse(destination)
    request.session[POPUP_RESULT] = {
        'id': popup, 'success': success, 'destination': route, 'finished': time.time(),
    }
    return render(request, 'accounts/digimail_complete.html', {
        'popup': popup, 'success': success, 'destination': route,
        'connection': destination == 'hub:digimail-settings',
    })


def finish_member_sign_in(request, pending, user):
    if request.session.get("approval_registration"):
        return finish(request,pending,"approval-resume",success=True)
    destination = member_destination(pending.get("next"))
    workspace = authorised_workspaces(user).first()
    if workspace:
        request.session[WORKSPACE_SESSION_KEY] = workspace.pk
        return finish(request, pending, destination or 'dashboard', success=True)
    request.session.pop(WORKSPACE_SESSION_KEY, None)
    return finish(request, pending, destination or 'hub:home', success=True)


@never_cache
@require_GET
def popup_status(request):
    feature_enabled()
    request.digimail_session_readonly = True
    popup = request.GET.get('popup', '')
    result = request.session.get(POPUP_RESULT)
    if (not POPUP_ID.fullmatch(popup) or not result or result['id'] != popup
            or time.time() - result['finished'] > FLOW_SECONDS):
        return JsonResponse({'status': 'pending'})
    if result['success'] and request.user.is_authenticated:
        return JsonResponse({'status': 'success', 'destination': result['destination']})
    return JsonResponse({'status': 'failed', 'destination': result['destination']})


def begin(request, link_user=None, create_account=False):
    from authlib.integrations.base_client import OAuthError
    from requests import RequestException

    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    pending = {'state': state, 'started': time.time(), 'link_user': link_user, 'popup': requested_popup(request)}
    pending["next"] = member_destination(request.POST.get("next")) if not link_user else ""
    try:
        scope = 'openid' if link_user else 'openid email profile'
        options = {} if link_user else {'approval_prompt': 'auto'}
        if create_account:
            options['digimail_screen'] = 'register'
        response = oauth_client().authorize_redirect(
            request, settings.DIGIMAIL_CALLBACK, state=state, nonce=nonce, scope=scope, **options)
    except (OAuthError, RequestException, RuntimeError, ValueError):
        messages.error(request, 'DigiMail sign-in is temporarily unavailable.')
        return finish(request, pending, 'hub:digimail-settings' if link_user else 'login')
    request.session.pop(POPUP_RESULT, None)
    request.session[PENDING] = pending
    return response


@never_cache
@require_POST
def sign_in(request):
    feature_enabled()
    if request.user.is_authenticated:
        return finish_member_sign_in(request, {'popup': requested_popup(request)}, request.user)
    create_account = request.POST.get('action') == 'create'
    if not allow_login_attempt(request):
        messages.error(request, 'Too many attempts. Try again in a few minutes.')
        return finish(request, {'popup': requested_popup(request)}, 'login')
    return begin(request, create_account=create_account)


@never_cache
@require_GET
@login_required
def connections(request):
    feature_enabled()
    if not allowed_member(request.user):
        return HttpResponseForbidden('DigiMail sign-in is available for Member Hub accounts.')
    return render(request, 'accounts/digimail.html', {
        'linked': DigiMailIdentity.objects.filter(user=request.user).exists(),
    })


@never_cache
@require_POST
@login_required
def link(request):
    feature_enabled()
    if not allowed_member(request.user):
        return HttpResponseForbidden('DigiMail sign-in is available for Member Hub accounts.')
    password = request.POST.get('password', '')
    if (not allow_login_attempt(request, request.user.get_username())
            or not 1 <= len(password) <= 128 or not request.user.check_password(password)):
        messages.error(request, 'Confirm your DigiNorth password to change your DigiMail connection.')
        return finish(request, {'popup': requested_popup(request)}, 'hub:digimail-settings')
    if request.POST.get('action') == 'unlink':
        request.session.pop(PENDING, None)
        DigiMailIdentity.objects.filter(user=request.user).delete()
        messages.success(request, 'DigiMail disconnected.')
        return redirect('hub:digimail-settings')
    if DigiMailIdentity.objects.filter(user=request.user).exists():
        return finish(request, {'popup': requested_popup(request)}, 'hub:digimail-settings', success=True)
    return begin(request, link_user=str(request.user.pk), create_account=request.POST.get("action")=="create")


def resolve_member(identity, issuer, subject):
    email = identity.get('email')
    if (identity.get('email_verified') is not True or not isinstance(email, str) or len(email) > 254
            or email.rpartition('@')[2].lower() != settings.DIGIMAIL_EMAIL_DOMAIN):
        return None
    email = email.lower()
    try:
        validate_email(email)
    except ValidationError:
        return None
    users = get_user_model()
    try:
        with transaction.atomic():
            existing = EmailIdentity.objects.select_related('user').filter(email__iexact=email).first()
            if existing:
                member = existing.user
                mailbox_created = identity.get('digimail_mailbox_created')
                # A newly claimed public mailbox must not grant access to an older DigiNorth account.
                if (type(mailbox_created) is not int or not 0 < mailbox_created < int(member.date_joined.timestamp())
                        or not allowed_member(member)):
                    return None
            else:
                if users.objects.filter(email__iexact=email).exists():
                    return None
                member = users.objects.create_user(username='digimail-' + secrets.token_hex(16), email=email)
                email_identity = EmailIdentity.objects.create(user=member, email=email)
                RoleAssignment.objects.create(
                    identity=email_identity, role=Role.MEMBER, scope=Scope.ECOSYSTEM, is_default=True,
                )
                email_identity.memberships.filter(scope=Scope.ECOSYSTEM).update(activated_at=timezone.now())
            return DigiMailIdentity.objects.create(user=member, issuer=issuer, subject=subject)
    except IntegrityError:
        return DigiMailIdentity.objects.select_related('user').filter(issuer=issuer, subject=subject).first()


def fill_profile_name(user, name):
    if user.get_full_name() or not isinstance(name, str):
        return
    first, _, last = ' '.join(name.split()).partition(' ')
    if not first:
        return
    get_user_model().objects.filter(
        pk=user.pk, first_name=user.first_name, last_name=user.last_name,
    ).update(first_name=first[:150], last_name=last[:150])


@never_cache
@require_GET
def callback(request):
    feature_enabled()
    from authlib.integrations.base_client import OAuthError
    from joserfc.errors import JoseError
    from requests import RequestException

    pending = request.session.get(PENDING)
    state = request.GET.get('state', '')
    if not pending or len(state) > 128 or not secrets.compare_digest(state, pending['state']):
        messages.error(request, 'Start a new DigiMail sign-in to continue.')
        return redirect('login')
    request.session.pop(PENDING)
    link_user = pending['link_user']
    fallback = 'hub:digimail-settings' if link_user else 'login'
    if time.time() - pending['started'] > FLOW_SECONDS or (
            link_user and (not allowed_member(request.user) or str(request.user.pk) != link_user)
    ) or (not link_user and request.user.is_authenticated):
        return finish(request, pending, fallback)
    try:
        token = oauth_client().authorize_access_token(
            request, leeway=30, timeout=10,
            claims_options={'iss': {'essential': True, 'values': [settings.DIGIMAIL_ISSUER]}},
        )
        identity = token.get('userinfo') or {}
        issuer, subject = identity.get('iss'), identity.get('sub')
        if (issuer != settings.DIGIMAIL_ISSUER or not isinstance(subject, str)
                or not subject.isascii() or not 1 <= len(subject) <= 255):
            raise ValueError('Missing DigiMail identity')
    except (OAuthError, JoseError, RequestException, RuntimeError, ValueError):
        messages.error(request, 'DigiMail sign-in could not be verified. Start again to continue.')
        return finish(request, pending, fallback)

    if link_user:
        try:
            with transaction.atomic():
                DigiMailIdentity.objects.create(user=request.user, issuer=issuer, subject=subject)
        except IntegrityError:
            # A slow phone browser can give up on this page and load it again while the first try is still finishing:
            # the first try connects the account, and the repeat then finds it connected. That is a success, not a clash.
            if DigiMailIdentity.objects.filter(user=request.user, issuer=issuer, subject=subject).exists():
                messages.success(request, 'DigiMail connected.')
                return finish(request, pending, "approval-resume" if request.session.get("approval_registration") else fallback, success=True)
            from config.people.models import RegistrationApproval
            RegistrationApproval.objects.filter(intake__identity__user=request.user).update(issue='DigiMail link conflict — review with applicant')
            messages.error(request, 'That DigiMail identity is already linked.')
            return finish(request, pending, fallback)
        else:
            messages.success(request, 'DigiMail connected.')
        return finish(request, pending, "approval-resume" if request.session.get("approval_registration") else fallback, success=True)
    linked = DigiMailIdentity.objects.select_related('user').filter(issuer=issuer, subject=subject).first()
    if linked is None and not request.session.get("approval_registration"):
        linked = resolve_member(identity, issuer, subject)
    if linked is None or not allowed_member(linked.user):
        if linked is None:
            messages.error(request, 'Sign in with your DigiNorth registration email and password to connect this DigiMail account. If you have not set a password yet, open the activation link in your registration email.')
        else:
            messages.error(request, 'This account requires DigiNorth workspace sign-in. Use your workspace email and DigiNorth password.')
        return finish(request, pending, 'login')
    fill_profile_name(linked.user, identity.get('name'))
    issued_at = identity.get('iat', int(time.time()))
    with transaction.atomic():
        locked = DigiMailIdentity.objects.select_for_update().filter(pk=linked.pk).first()
        if (locked is None or type(issued_at) is not int or issued_at < 0
                or (locked.last_logout_at is not None and issued_at <= locked.last_logout_at)):
            messages.error(request, 'This DigiMail sign-in has ended. Start again to continue.')
            return finish(request, pending, 'login')
        login(request, linked.user, backend='config.accounts.digimail.DigiMailBackend')
        request.session.set_expiry(0)
        DigiMailSession.objects.update_or_create(
            session_id=request.session.session_key, defaults={'identity': locked, 'issued_at': issued_at},
        )
    return finish_member_sign_in(request, pending, linked.user)
