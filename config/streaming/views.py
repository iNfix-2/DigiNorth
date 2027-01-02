"""Django controls admission. Media travels directly between browsers and LiveKit."""
from datetime import timedelta
from uuid import uuid4
from urllib.parse import urlsplit
from secrets import token_urlsafe

from asgiref.sync import async_to_sync, sync_to_async
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from config.accounts.models import Role
from config.accounts.throttle import _take_attempt
from config.dashboard.layout import workspace_context

# The media library is optional. The site loads these views on every start, so without the library it must still run:
# DigiNorth Live then stays off (no menu entries, its pages answer 404) and everything else works as before.
try:
    from aiohttp import ClientError, ClientTimeout
    from livekit import api
except ImportError:
    api = None
    SERVICE_ERRORS = ()
else:
    SERVICE_ERRORS = (ClientError, TimeoutError, api.TwirpError)


def live_on():
    """DigiNorth Live is on only when its three settings are set and the media library is installed."""
    return bool(settings.LIVE_ENABLED) and api is not None


def current(request, studio):
    if not live_on():
        raise Http404
    context = workspace_context(request)
    ws = context and context["workspace"]
    if not ws or ws.identity.development_only or ws.role != (Role.MANAGEMENT if studio else Role.MEMBER):
        raise PermissionDenied
    return ws, context["name"]


@login_required
@never_cache
def page(request, studio=False):
    ws, name = current(request, studio)
    nonce = token_urlsafe(24)
    response = render(request, "live/room.html", {
        "studio": studio, "name": name, "scope": ws.get_scope_display(), "runner_nonce": nonce,
        "classroom": settings.LIVE_CLASSROOM, "slides": settings.LIVE_SLIDES,
    })
    endpoint = urlsplit(settings.LIVEKIT_URL)
    tls = endpoint.scheme == "wss"
    origin = endpoint.netloc
    response["Content-Security-Policy"] = (
        f"default-src 'self'; script-src 'self' 'nonce-{nonce}'; worker-src 'self' blob:; "
        f"connect-src 'self' {endpoint.scheme}://{origin} {'https' if tls else 'http'}://{origin}; "
        "media-src 'self' blob:; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'self'"
    )
    devices = "(self)" if studio else "()"
    voice = "(self)" if studio or settings.LIVE_STUDENT_AUDIO else "()"
    response["Permissions-Policy"] = f"camera={devices}, microphone={voice}, display-capture={devices}"
    return response


# Requests per workspace in the throttle's 15-minute window. Separate budgets keep End available after refreshes or
# repeated starts. room.js asks "check" at most every 20 seconds, and only while the instructor is missing.
LIMITS = {"list": 180, "join": 60, "check": 60, "start": 12, "end": 60}


def within_limit(ws, action):
    return _take_attempt(f"live:{ws.pk}:{action}", LIMITS[action], timezone.now())


def ticket(ws, name, room, host):
    identity = f"teacher-{ws.pk}" if host else f"viewer-{ws.pk}-{uuid4().hex[:10]}"
    grants = api.VideoGrants(room_join=True, room=room, can_publish=host,
                             can_publish_data=False, can_subscribe=not host or settings.LIVE_STUDENT_AUDIO)
    token = (api.AccessToken(settings.LIVEKIT_API_KEY, settings.LIVEKIT_API_SECRET)
             .with_identity(identity).with_name(name).with_ttl(timedelta(minutes=2))
             .with_grants(grants).to_jwt())
    result = {"url": settings.LIVEKIT_URL, "token": token, "room": room}
    if settings.LIVE_CLASSROOM:
        result["seat"] = identity
    return result


async def control(ws, name, action, room, title):
    from . import classroom
    prefix = f"dn-{ws.scope}-"
    owner = f"{prefix}{ws.pk}-"
    async with api.LiveKitAPI(settings.LIVEKIT_API_URL, settings.LIVEKIT_API_KEY,
                              settings.LIVEKIT_API_SECRET, timeout=ClientTimeout(total=6)) as client:
        if action == "start":
            room = owner + uuid4().hex
            await client.room.create_room(api.CreateRoomRequest(
                name=room, metadata=title, empty_timeout=90, departure_timeout=15))
            if settings.LIVE_CLASSROOM:
                await sync_to_async(classroom.start)(ws, room, title)
            return ticket(ws, name, room, True)
        if action == "end":
            if not room.startswith(owner):
                raise PermissionDenied
            await client.room.delete_room(api.DeleteRoomRequest(room=room))
            if settings.LIVE_CLASSROOM:
                await sync_to_async(classroom.finish)(ws, room)
            return {"ended": True}
        response = await client.room.list_rooms(api.ListRoomsRequest(names=[room] if room else []))
        visible = [{"id": r.name, "title": r.metadata} for r in response.rooms
                   if r.name.startswith(prefix) and r.num_publishers > 0]
        if settings.LIVE_CLASSROOM:
            # An invited microphone alone cannot keep a class discoverable.
            owners = await sync_to_async(classroom.active_rooms)(ws.scope, [s["id"] for s in visible])
            active = []
            for session in visible:
                expected = owners.get(session["id"])
                if not expected:
                    continue
                participants = await client.room.list_participants(api.ListParticipantsRequest(room=session["id"]))
                if any(p.identity == expected and p.is_publisher for p in participants.participants):
                    active.append(session)
            visible = active
        if action == "list":
            return {"sessions": visible}
        if action == "check":
            return {"active": any(item["id"] == room for item in visible)}
        if not any(r["id"] == room for r in visible):
            raise Http404
        result = ticket(ws, name, room, False)
        if settings.LIVE_CLASSROOM:
            await sync_to_async(classroom.admit)(ws, room, result["seat"], name)
        return result


@login_required
@require_POST
@never_cache
def access(request):
    action = request.POST.get("action")
    title = request.POST.get("title", "").strip()
    room = request.POST.get("room", "")
    if action not in ("start", "list", "join", "check", "end") or len(room) > 128 or (
            action == "start" and not 1 <= len(title) <= 100):
        return JsonResponse({"error": "Check the session details."}, status=400)
    ws, name = current(request, action in ("start", "end"))
    if not within_limit(ws, action):
        return JsonResponse({"error": "Too many live requests. Try again later."}, status=429)
    try:
        return JsonResponse(async_to_sync(control)(ws, name, action, room, title))
    except SERVICE_ERRORS:
        return JsonResponse({"error": "Live service unavailable. Please retry."}, status=503)


def viewer_access(ws, name, room):
    from config.mobile.api import Problem
    if not live_on() or len(room) > 128:
        raise Http404
    action = "join" if room else "list"
    if not within_limit(ws, action):
        raise Problem(429, "Too many live requests. Try again later.")
    try:
        return async_to_sync(control)(ws, name, action, room, "")
    except SERVICE_ERRORS as exc:
        raise Problem(503, "Live service unavailable. Please retry.") from exc
