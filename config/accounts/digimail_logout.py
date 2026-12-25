import time
from datetime import timedelta
from importlib import import_module
from urllib.parse import urlencode

from authlib.integrations.base_client import OAuthError
from django.conf import settings
from django.db import transaction
from django.http import Http404, HttpResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet
from requests import RequestException

from .digimail import oauth_client
from .models import DigiMailIdentity, DigiMailLogoutReceipt, DigiMailSession


LOGOUT_EVENT = 'http://schemas.openid.net/event/backchannel-logout'


def coordinated_logout_url():
    if not settings.DIGIMAIL_LOGIN_ENABLED or not settings.DIGIMAIL_POST_LOGOUT_CALLBACK:
        return None
    try:
        metadata = oauth_client().load_server_metadata()
    except (OAuthError, RequestException, ValueError):
        return None
    endpoint = settings.DIGIMAIL_ISSUER + '/logout/'
    if metadata.get('issuer') != settings.DIGIMAIL_ISSUER or metadata.get('end_session_endpoint') != endpoint:
        return None
    return endpoint + '?' + urlencode({
        'client_id': settings.DIGIMAIL_CLIENT_ID, 'post_logout_redirect_uri': settings.DIGIMAIL_POST_LOGOUT_CALLBACK,
    })


def valid_claims(claims):
    now = int(time.time())
    aud, subject, event_id = claims.get('aud'), claims.get('sub'), claims.get('jti')
    audience = aud == settings.DIGIMAIL_CLIENT_ID or (
        isinstance(aud, list) and settings.DIGIMAIL_CLIENT_ID in aud
    )
    logout_at = claims.get('logout_at', claims.get('iat'))
    return (claims.get('iss') == settings.DIGIMAIL_ISSUER and audience and 'nonce' not in claims
            and claims.get('events') == {LOGOUT_EVENT: {}}
            and isinstance(subject, str) and subject.isascii() and 1 <= len(subject) <= 255
            and isinstance(event_id, str) and 1 <= len(event_id) <= 128
            and type(claims.get('iat')) is int and now - 150 <= claims['iat'] <= now + 30
            and type(logout_at) is int and 0 < logout_at <= claims['iat']
            and type(claims.get('exp')) is int and now - 30 <= claims['exp'] <= claims['iat'] + 120)


@csrf_exempt
@never_cache
@require_POST
def backchannel_logout(request):
    if not settings.DIGIMAIL_LOGIN_ENABLED:
        raise Http404
    if request.content_type != 'application/x-www-form-urlencoded' or len(request.body) > 16_000:
        return HttpResponse(status=400)
    values = request.POST.getlist('logout_token')
    if len(values) != 1 or not 1 <= len(values[0]) <= 12_000:
        return HttpResponse(status=400)
    try:
        keys = KeySet.import_key_set(oauth_client().fetch_jwk_set())
    except (OAuthError, RequestException, JoseError, ValueError):
        return HttpResponse(status=503)
    try:
        result = jwt.decode(values[0], keys, algorithms=['RS256'])
    except (JoseError, ValueError):
        return HttpResponse(status=400)
    if result.header.get('typ') != 'logout+jwt' or not valid_claims(result.claims):
        return HttpResponse(status=400)
    claims = result.claims
    with transaction.atomic():
        DigiMailLogoutReceipt.objects.filter(received_at__lt=timezone.now() - timedelta(days=1)).delete()
        _, first = DigiMailLogoutReceipt.objects.get_or_create(jwt_id=claims['jti'])
        if first:
            identity = DigiMailIdentity.objects.select_for_update().filter(
                issuer=claims['iss'], subject=claims['sub'],
            ).first()
            if identity:
                cutoff = claims.get('logout_at', claims['iat'])
                identity.last_logout_at = max(identity.last_logout_at or 0, cutoff)
                identity.save(update_fields=['last_logout_at'])
                sessions = list(DigiMailSession.objects.filter(identity=identity, issued_at__lte=cutoff)
                                .values_list('session_id', flat=True))
                store = import_module(settings.SESSION_ENGINE).SessionStore()
                for session_key in sessions:
                    store.delete(session_key)
    return HttpResponse(status=204)
