"""Small, authenticated classroom events. Students never receive the presenter state."""
import json
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from asgiref.sync import async_to_sync
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from config.accounts.access import available_roles
from config.accounts.models import Role
from config.accounts.throttle import _take_attempt
from config.operations import policies, services

from .models import Answer, Lesson, Seat
from .views import SERVICE_ERRORS as MEDIA_ERRORS, api, live_on

PRESENT = timedelta(seconds=35)
OFFER = timedelta(seconds=60)
GRACE = timedelta(seconds=90)


def require(ok, message="Check the supplied details."):
    if not ok:
        raise ValidationError(message)


def field(data, key, limit):
    value = data.get(key)
    require(isinstance(value, str) and 0 < len(value.strip()) <= limit and "\x00" not in value)
    return value.strip()


def start(ws, room, title):
    Lesson.objects.create(owner=ws, room=room, title=title)


def active_rooms(scope, names):
    hosts = available_roles().filter(role=Role.MANAGEMENT, scope=scope, identity__development_only=False)
    live = Lesson.objects.filter(room__in=names, owner__in=hosts, ended=None,
                                 heartbeat__gt=timezone.now() - GRACE)
    return {row.room: f"teacher-{row.owner_id}" for row in live}


def admit(ws, room, identity, name):
    lesson = get_object_or_404(Lesson, room=room, owner__scope=ws.scope, ended=None)
    Seat.objects.create(member=ws, lesson=lesson, identity=identity, name=name[:120])


def drafts(lesson):
    activities = list(lesson.activities.order_by("pk"))
    lines = [lesson.title]
    for item in activities:
        lines.append(f"{item.kind.capitalize()} · {item.question} (responses received · {item.answers.count()})")
    if not activities:
        lines.append("Add the key points from this class before sharing.")
    prompt = next((item.question for item in reversed(activities) if item.kind == "code"), "")
    if not prompt:
        focus = activities[-1].question if activities else lesson.title
        prompt = f"Explain the main idea in your own words and give one worked example.\n\n{focus}"
    return "\n".join(lines)[:5000], prompt[:3000]


def close(lesson):
    lesson.ended = timezone.now()
    lesson.activities.update(closed=True)
    lesson.summary, lesson.exercise = drafts(lesson)
    lesson.artist = lesson.turn = lesson.speaker = ""
    lesson.ink = []
    lesson.until = None
    lesson.save()


@transaction.atomic
def finish(ws, room):
    lesson = Lesson.objects.select_for_update().filter(owner=ws, room=room, ended=None).first()
    if lesson:
        close(lesson)


async def microphone(room, identity, allow):
    from aiohttp import ClientTimeout
    async with api.LiveKitAPI(settings.LIVEKIT_API_URL, settings.LIVEKIT_API_KEY,
                              settings.LIVEKIT_API_SECRET, timeout=ClientTimeout(total=5)) as client:
        permission = api.ParticipantPermission(
            can_subscribe=True, can_publish=allow, can_publish_data=False,
            can_publish_sources=[api.TrackSource.MICROPHONE] if allow else [],
        )
        try:
            await client.room.update_participant(api.UpdateParticipantRequest(
                room=room, identity=identity, permission=permission))
        except api.TwirpError as exc:
            if allow or exc.code != "not_found":
                raise


@transaction.atomic
def enable_speech(pk, seat):
    # A late commit callback must never undo a simultaneous instructor revoke.
    lesson = Lesson.objects.select_for_update().filter(pk=pk, ended=None, speaker=seat).first()
    now = timezone.now()
    if lesson and settings.LIVE_STUDENT_AUDIO and lesson.until > now and lesson.heartbeat >= now - GRACE:
        async_to_sync(microphone)(lesson.room, seat, True)


def stop_speech(lesson):
    if lesson.speaker:
        async_to_sync(microphone)(lesson.room, lesson.speaker, False)
        lesson.speaker = ""
        lesson.until = None
        lesson.save(update_fields=["speaker", "until"])


def clear_board(lesson):
    lesson.artist = lesson.turn = ""
    lesson.ink = []
    lesson.finished = False
    lesson.save(update_fields=["artist", "turn", "ink", "finished"])


def present(lesson, now):
    members = available_roles().filter(scope=lesson.owner.scope, role=Role.MEMBER,
                                        identity__development_only=False)
    return lesson.seats.filter(seen__gt=now - PRESENT, member__in=members)


def reconcile(lesson, now):
    active = present(lesson, now)
    if lesson.speaker and (not settings.LIVE_STUDENT_AUDIO or lesson.until <= now
                           or not active.filter(identity=lesson.speaker).exists()):
        stop_speech(lesson)
    if lesson.artist and not lesson.finished and not active.filter(identity=lesson.artist).exists():
        clear_board(lesson)


@transaction.atomic
def sweep(pk):
    lesson = Lesson.objects.select_for_update().filter(pk=pk, ended=None).first()
    if not lesson:
        return
    now = timezone.now()
    if (not settings.LIVE_CLASSROOM or lesson.heartbeat < now - GRACE
            or not available_roles().filter(pk=lesson.owner_id, role=Role.MANAGEMENT,
                                           identity__development_only=False).exists()):
        stop_speech(lesson)
        close(lesson)
        return
    reconcile(lesson, now)


def launch(lesson, data, now):
    require(not lesson.activities.filter(closed=False, deadline__gt=now).exists(), "Close the current activity first.")
    require(lesson.activities.count() < 40, "This class already has 40 activities.")
    kind = field(data, "kind", 10)
    require(kind in ("quiz", "poll", "code"))
    question = field(data, "question", 500)
    duration = data.get("seconds")
    require(type(duration) is int and 10 <= duration <= 3600)
    options, correct = [], None
    if kind != "code":
        options = data.get("options")
        require(isinstance(options, list) and 2 <= len(options) <= 6
                and all(isinstance(o, str) and 0 < len(o.strip()) <= 120 for o in options))
        options = [o.strip() for o in options]
        require(len(set(options)) == len(options), "Enter distinct choices.")
        if kind == "quiz":
            correct = data.get("correct")
            require(type(correct) is int and 0 <= correct < len(options), "Select the correct answer.")
    lesson.activities.update(closed=True)
    lesson.activities.create(kind=kind, question=question, options=options, correct=correct,
                             deadline=now + timedelta(seconds=duration))


def activity_state(item, ws, host, now):
    if not item:
        return None
    closed = item.closed or now >= item.deadline
    result = dict(id=item.pk, kind=item.kind, question=item.question, options=item.options,
                  deadline=item.deadline, closed=closed, shared=item.shared)
    if not host:
        result["mine"] = item.answers.filter(member=ws).values_list("value", flat=True).first()
    if host or (closed and item.shared):
        answers = list(item.answers.values_list("member_id", "value"))
        result["count"] = len(answers)
        if item.kind != "code":
            result["totals"] = [sum(v == str(i) for _, v in answers) for i in range(len(item.options))]
            if item.kind == "quiz":
                result["correct"] = item.correct
        elif host:
            names = dict(item.lesson.seats.values_list("member_id", "name"))
            result["solutions"] = [{"name": names.get(i, "Member"), "code": v} for i, v in answers]
    return result


def answer(item, ws, data, now):
    require(item and item.pk == data.get("id") and not item.closed and now < item.deadline,
            "This activity has closed.")
    value = field(data, "value", 4000)
    if item.kind != "code":
        require(value in [str(i) for i in range(len(item.options))])
    saved, _ = Answer.objects.get_or_create(activity=item, member=ws, defaults={"value": value})
    require(saved.value == value, "You already submitted a response.")


def review(lesson, ws, action, data):
    eligible = policies.assignees(ws).filter(pk__in=lesson.seats.filter(seen__isnull=False).values("member_id"))
    can_assign = policies.can_manage(ws, "work")
    if action in ("save", "assign"):
        lesson.summary = field(data, "summary", 5000)
        lesson.exercise = field(data, "exercise", 3000)
        lesson.save(update_fields=["summary", "exercise"])
    if action == "assign":
        policies.require_manager(ws, "work")
        require(data.get("confirmed") is True and lesson.ended, "End this lesson and confirm the recipients.")
        ids = data.get("recipients")
        require(isinstance(ids, list) and 1 <= len(ids) <= 100 and all(type(x) is int for x in ids))
        targets = list(eligible.filter(pk__in=ids))
        require(len(targets) == len(set(ids)), "Recheck the eligible members.")
        due = datetime.fromisoformat(field(data, "due", 32))
        require(due.tzinfo is None)
        due = due.replace(tzinfo=ZoneInfo("Africa/Lagos"))
        require(due > timezone.now(), "Choose a future deadline in WAT.")
        for recipient in targets:
            if lesson.assignments.filter(recipient=recipient).exists():
                continue
            task = services.create_task(ws, dict(
                title=f"Practice · {lesson.title}", description=lesson.summary, instructions=lesson.exercise,
                deliverable="Submit your worked example and explain your approach.", due=due, assignee=recipient,
            ))
            lesson.assignments.create(recipient=recipient, task=task)
    sent = dict(lesson.assignments.values_list("recipient_id", "task_id"))
    people = [{"id": m.pk, "name": m.identity.user.get_full_name() or f"Member {m.pk}",
               "task": sent.get(m.pk)} for m in eligible.select_related("identity__user")] if can_assign else []
    return dict(title=lesson.title, summary=lesson.summary, exercise=lesson.exercise, people=people,
                canAssign=can_assign, activities=[activity_state(i, ws, True, timezone.now())
                                                  for i in lesson.activities.order_by("pk")])


def host_action(lesson, ws, data, action, now):
    if action == "launch":
        launch(lesson, data, now)
    elif action in ("close", "share"):
        item = lesson.activities.last()
        require(item and item.pk == data.get("id"), "Refresh the current activity.")
        item.closed = True
        item.shared = action == "share"
        item.save()
    elif action in ("inviteBoard", "inviteMic", "dismiss"):
        target = get_object_or_404(present(lesson, now), identity=field(data, "target", 80))
        if action == "inviteBoard":
            require(not lesson.artist, "End the current board turn first.")
            lesson.seats.update(board_offer=False)
            target.board_offer = True
        if action == "inviteMic":
            require(settings.LIVE_STUDENT_AUDIO and not lesson.speaker, "Audio unavailable or in use.")
            lesson.seats.update(mic_offer=False)
            target.mic_offer = True
        if action == "dismiss":
            target.board_offer = target.mic_offer = False
        target.invited = now if action != "dismiss" else None
        target.raised = None
        target.save()
    elif action == "stopBoard":
        clear_board(lesson)
        lesson.seats.update(board_offer=False)
    elif action == "mute":
        stop_speech(lesson)
        lesson.seats.update(mic_offer=False)
    else:
        require(action == "state")


def member_action(lesson, seat, data, action, now):
    if action in ("raise", "lower"):
        seat.raised = (seat.raised or now) if action == "raise" else None
        seat.save(update_fields=["raised"])
    elif action == "decline":
        seat.board_offer = seat.mic_offer = False
        seat.save(update_fields=["board_offer", "mic_offer"])
    elif action == "acceptBoard":
        require(seat.board_offer and not lesson.artist, "This invitation is no longer active.")
        seat.board_offer = False
        seat.save(update_fields=["board_offer"])
        lesson.artist, lesson.turn, lesson.ink = seat.identity, uuid4().hex, []
        lesson.save(update_fields=["artist", "turn", "ink"])
    elif action in ("stroke", "undo", "finishBoard"):
        if lesson.finished or lesson.artist != seat.identity or lesson.turn != data.get("turn"):
            raise PermissionDenied
        if action == "finishBoard":
            lesson.finished = True
            lesson.save(update_fields=["finished"])
            return
        if action == "stroke":
            points = data.get("points")
            require(isinstance(points, list) and 2 <= len(points) <= 256 and len(lesson.ink) < 100
                    and all(isinstance(p, list) and len(p) == 2 and all(type(v) is int for v in p)
                            and 0 <= p[0] <= 1280 and 0 <= p[1] <= 720 for p in points),
                    "Use a shorter stroke or ask to start another board turn.")
            lesson.ink.append(points)
        elif lesson.ink:
            lesson.ink.pop()
        lesson.save(update_fields=["ink"])
    elif action == "acceptMic":
        require(settings.LIVE_STUDENT_AUDIO and seat.mic_offer and not lesson.speaker,
                "This microphone invitation is no longer active.")
        seat.mic_offer = False
        seat.save(update_fields=["mic_offer"])
        lesson.speaker, lesson.until = seat.identity, now + timedelta(minutes=3)
        lesson.save(update_fields=["speaker", "until"])
        # Persist the revoke target even if the permission RPC times out after delivery.
        transaction.on_commit(lambda: enable_speech(lesson.pk, seat.identity))
    elif action in ("muteSelf", "leave"):
        if lesson.speaker == seat.identity:
            stop_speech(lesson)
        if action == "leave":
            if not lesson.finished and lesson.artist == seat.identity:
                clear_board(lesson)
            seat.raised = None
            seat.board_offer = seat.mic_offer = False
            seat.seen = now - PRESENT
            seat.save()
    elif action == "answer":
        answer(lesson.activities.last(), seat.member, data, now)
    elif action != "state":
        raise PermissionDenied


@transaction.atomic
def dispatch(ws, data):
    if not live_on() or not settings.LIVE_CLASSROOM:
        raise Http404
    host = ws.role == Role.MANAGEMENT
    if ws.identity.development_only or ws.role not in (Role.MEMBER, Role.MANAGEMENT):
        raise PermissionDenied
    action = field(data, "action", 20)
    if host and action == "history":
        return {"lessons": list(Lesson.objects.filter(owner=ws, ended__isnull=False)
                                .order_by("-ended").values("room", "title", "ended")[:20])}
    room = field(data, "room", 128)
    # Lock only the lesson. A join on RoleAssignment here would also lock the host
    # across unrelated classes on databases that lock every table in the query.
    lesson = get_object_or_404(Lesson.objects.select_for_update(), room=room)
    if lesson.owner.scope != ws.scope:
        raise Http404
    now = timezone.now()
    if host and lesson.owner_id != ws.pk:
        raise PermissionDenied
    if host and lesson.ended and action in ("review", "save", "assign"):
        return review(lesson, ws, action, data)
    if lesson.ended or lesson.heartbeat < now - GRACE:
        raise Http404
    if host:
        if lesson.heartbeat < now - timedelta(seconds=8):
            lesson.heartbeat = now
            lesson.save(update_fields=["heartbeat"])
        if lesson.seats.filter(invited__lt=now - OFFER).exists():
            lesson.seats.filter(invited__lt=now - OFFER).update(board_offer=False, mic_offer=False, invited=None)
        reconcile(lesson, now)
        host_action(lesson, ws, data, action, now)
        seats = list(present(lesson, now).order_by("raised", "pk").values(
            "name", "identity", "raised", "board_offer", "mic_offer"))
        result = dict(people=seats, finished=lesson.finished, artist=lesson.artist, speaker=lesson.speaker, turn=lesson.turn,
                      ink=lesson.ink, audio=settings.LIVE_STUDENT_AUDIO)
    else:
        seat = get_object_or_404(lesson.seats, identity=field(data, "seat", 80), member=ws)
        if seat.invited and seat.invited < now - OFFER:
            seat.board_offer = seat.mic_offer = False
            seat.invited = None
            seat.save(update_fields=["board_offer", "mic_offer", "invited"])
        if seat.seen and seat.seen < now - PRESENT:
            seat.board_offer = seat.mic_offer = False
            seat.raised = None
            seat.save(update_fields=["board_offer", "mic_offer", "raised"])
            if not lesson.finished and lesson.artist == seat.identity:
                clear_board(lesson)
            if lesson.speaker == seat.identity:
                stop_speech(lesson)
        if not seat.seen or seat.seen < now - timedelta(seconds=8):
            seat.seen = now
            seat.save(update_fields=["seen"])
        member_action(lesson, seat, data, action, now)
        result = dict(raised=bool(seat.raised), boardOffer=seat.board_offer, micOffer=seat.mic_offer,
                      turn=lesson.turn if not lesson.finished and lesson.artist == seat.identity else "",
                      speaking=lesson.speaker == seat.identity, until=lesson.until)
    result.update(activity=activity_state(lesson.activities.last(), ws, host, now), now=now)
    return result


@login_required
@require_POST
@never_cache
def endpoint(request):
    from .views import current
    if not settings.LIVE_CLASSROOM:
        raise Http404
    if request.content_type != "application/json" or len(request.body) > 20000:
        return JsonResponse({"error": "Send a small JSON request."}, status=400)
    try:
        data = json.loads(request.body)
        require(isinstance(data, dict))
        ws, _ = current(request, data.get("host") is True)
        action = field(data, "action", 20)
        bucket = "state" if action == "state" else "write"
        if action not in ("mute", "muteSelf", "leave", "stopBoard"):
            if not _take_attempt(f"class:{ws.pk}:{bucket}", 2700 if bucket == "state" else 900, timezone.now()):
                return JsonResponse({"error": "Too many requests. Wait a moment."}, status=429)
        return JsonResponse(dispatch(ws, data))
    except ValidationError as exc:
        return JsonResponse({"error": exc.messages[0]}, status=422)
    except (ValueError, TypeError, OverflowError, RecursionError):
        return JsonResponse({"error": "Check the supplied fields."}, status=400)
    except MEDIA_ERRORS:
        return JsonResponse({"error": "Unable to confirm microphone permissions. Retry or end the room."}, status=503)
