"""Bearer-only endpoints. Web cookies are never accepted for these actions."""

import base64
import hashlib
import re
from .contract import READ, WRITE
from config.accounts import recovery
from django.core.files.uploadedfile import SimpleUploadedFile
import json
import secrets
import uuid
from datetime import timedelta

from django.contrib.auth import authenticate
from django.contrib.auth.models import AnonymousUser, update_last_login
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.backends.signed_cookies import SessionStore
from django.core.exceptions import (
    RequestDataTooBig,
    PermissionDenied,
    ValidationError,
    ObjectDoesNotExist,
)
from django.db import transaction, IntegrityError
from django.http import JsonResponse, Http404, QueryDict
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_post_parameters

from config.accounts.access import authorised_workspaces, WORKSPACE_SESSION_KEY
from config.accounts.models import Role, RoleAssignment
from config.accounts.throttle import allow_login_attempt
from config.accounts.backends import EmailBackend
from config.behaviour.features import APP_SUPPORTS, NATIVE_CLIENT, app_switches, feature, supported
from config.learning import services as learn
from config.people import intake, portal, approvals
from config.people.models import ApplicantIntake
from .models import Action, DeviceSession
from .portraits import thumbnail


def patterns(routes):
    # Keep receipt keys limited to documented methods and paths.
    return re.compile(
        "|".join(
            p.replace("{id}", "[1-9][0-9]{0,17}").replace(
                "{step}", "(?:personal|interests|skills|idea|commitment|review)"
            ).replace("{game}", "[a-z][a-z0-9]{1,23}").replace("{level}", "[1-5]").replace("{stage}", "[1-5]").replace(
                "{op}", "(?:save|hint|restart|complete)"
            )
            for p in routes
        )
    )


GET_ROUTES, POST_ROUTES = patterns(READ), patterns(WRITE)


class Problem(Exception):
    def __init__(self, status, message, **data):
        self.status, self.message, self.data = status, message, data


def check(condition, message="This has changed. Refresh and try again.", status=409):
    if not condition:
        raise Problem(status, message)


def reply(data, status=200):
    return JsonResponse(
        {"ok": status < 400, "at": timezone.now(), **data}, status=status
    )


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def schema(form):
    return [
        {
            "name": f.name,
            "label": str(f.label),
            "required": f.field.required,
            "disabled": f.field.disabled,
            "value": f.value(),
            "type": f.field.widget.__class__.__name__,
            "max": getattr(f.field, "max_length", None),
            "choices": list(getattr(f.field, "choices", [])),
        }
        for f in form
    ]


def application(request, resource, write):
    row = intake.owner_intake(request.user)
    if not row:
        raise Http404
    row = ApplicantIntake.objects.select_for_update().get(pk=row.pk)
    steps, count, next_step = approvals.progress(row)
    state = {
        "steps": steps,
        "confirmed": row.confirmed,
        "next": next_step,
        "reference": row.reference,
        "state": intake.application_state(row),
    }
    if row.application_id:
        return {
            **state,
            "status": row.application.status,
            "messages": list(
                row.application.events.exclude(message="").values_list(
                    "message", flat=True
                )
            ),
        }
    version = digest(json.dumps([row.draft, row.confirmed], sort_keys=True))
    step = resource.partition("/")[2] or next_step
    check(step in steps and steps.index(step) <= steps.index(next_step))
    if write:
        check(request.POST.get("version") == version)
        check(
            step != "review" or request.POST.get("confirm") == "yes",
            "Confirm submission.",
            422,
        )
        result = portal.apply(request, step)
        if hasattr(request, "mobile_errors"):
            raise Problem(
                result.status_code, "Check your answers.", fields=request.mobile_errors
            )
        check(getattr(request, "saved_checklist_step", None) == step)
        return {}
    form = portal.application_form(row, step)
    return {
        **state,
        "step": step,
        "version": version,
        "draft": row.draft,
        "fields": schema(form),
        "skipped": portal.idea_later(row.draft),
    }


def handle(request, resource):
    body = {}
    write = request.method == "POST"
    check(write or request.method == "GET", "Use GET or POST.", 405)
    if not (POST_ROUTES if write else GET_ROUTES).fullmatch(resource):
        raise Http404
    check(not write or request.content_type == "application/json", "Send JSON.", 400)
    # Keep adapters for existing web forms independent of browser session state.
    request.user = AnonymousUser()
    request.mobile_api = True
    request.session = SessionStore()
    request._messages = FallbackStorage(request)
    request.COOKIES = {}
    if write and request.content_type == "application/json":
        body = json.loads(request.body)
        check(isinstance(body, dict), "Expected an object.", 400)
        fields = QueryDict(mutable=True)
        for k, value in body.items():
            fields.setlist(
                k, [str(v) for v in (value if isinstance(value, list) else [value])]
            )
        request.POST = fields
        if resource == "application/review" and fields.get("attachment64"):
            request.FILES["attachment"] = SimpleUploadedFile(
                "proposal.pdf",
                base64.b64decode(fields["attachment64"], validate=True),
                content_type="application/pdf",
            )
    d = request.POST
    if resource == "registration":
        if not write:
            return {"fields": schema(intake.StartForm())}
        form = intake.StartForm(d)
        if not form.is_valid():
            raise Problem(422, "Check your contact details.", fields=form.errors)
        response = intake.start(request)
        check(
            response.status_code == 302,
            "Please wait before requesting another link.",
            429,
        )
        return {}
    if resource in ("login", "activate", "link") and write:
        email = d.get("email", "").strip()
        check(
            allow_login_attempt(request, email),
            "Too many attempts. Try again later.",
            429,
        )
    result = process(request, resource, write, body)
    if resource == "live":
        # Release the device row lock before contacting the media service.
        from config.streaming.views import viewer_access
        return viewer_access(*result, request.GET.get("room", ""))
    return result


@transaction.atomic
def process(request, resource, write, body):
    from . import activity, brainbreak, member, safety, studio

    d = request.POST
    if resource in ("login", "activate", "link"):
        email = d.get("email", "").strip()
        if resource == "login":
            user = authenticate(request, email=email, password=d.get("password", ""))
        else:
            check(
                not request.headers.get("Authorization") and d.get("confirm") == "yes",
                "Confirm the account first.",
                409,
            )
            problem = "Check your email address and use the newest link. It may have expired or already been used."
            check(0 < len(d.get("token", "")) <= 2048 and email, problem, 422)
            if resource == "activate":
                intake.activate(request, d["token"])
                if getattr(request, "mobile_errors", None):
                    raise Problem(
                        422, "Check your password.", fields=request.mobile_errors
                    )
                user = getattr(request, "mobile_activated", None)
                check(user, problem, 422)
            else:
                now = timezone.now()
                link = (
                    recovery.SignInLink.objects.select_for_update()
                    .filter(
                        digest=recovery.digest(d["token"]),
                        used=None,
                        expires__gt=now,
                        user__email_identity__email__iexact=email,
                    )
                    .first()
                )
                check(link and recovery.claim_link(link, now), problem, 422)
                user = link.user
            check(EmailBackend().user_can_authenticate(user), problem, 422)
        check(user is not None, "Check your email and password.", 401)
        platform = d.get("platform")
        check(platform in ("android", "ios", "web"), "Unsupported platform.", 400)
        # The website's sign-in does this too. Reports and reminders read it.
        update_last_login(None, user)
        token = secrets.token_urlsafe(48)
        created = DeviceSession.objects.create(
            user=user,
            digest=digest(token),
            platform=platform,
            auth_hash=user.get_session_auth_hash(),
            expires=DeviceSession.expiry(platform, timezone.now()),
        )
        return {"token": token, "expires": created.expires}
    auth = request.headers.get("Authorization", "")
    check(auth.startswith("Bearer "), "Sign in to continue.", 401)
    session = (
        DeviceSession.objects.select_for_update()
        .filter(digest=digest(auth[7:]))
        .first()
    )
    check(
        session
        and session.expires > timezone.now()
        and EmailBackend().user_can_authenticate(session.user)
        and secrets.compare_digest(
            session.auth_hash, session.user.get_session_auth_hash()
        ),
        "Please sign in again.",
        401,
    )
    request.user = session.user
    session.renew(timezone.now())
    if resource == "sessions":
        if not write:
            return {
                "items": [
                    {
                        "id": x.pk,
                        "platform": x.platform,
                        "current": x.pk == session.pk,
                        "expires": x.expires,
                    }
                    for x in DeviceSession.objects.filter(
                        user=request.user, expires__gt=timezone.now()
                    )
                ]
            }
        DeviceSession.objects.filter(user=request.user, pk=int(d["id"])).exclude(
            pk=session.pk
        ).delete()
        return {}
    if resource == "logout" and write:
        session.delete()
        return {}
    if resource == "device" and write:
        token = d.get("token", "")
        check(len(token) <= 4096, "Invalid token.", 422)
        if token:
            DeviceSession.objects.filter(push_token=token).update(
                push_token="", push_enabled=False
            )
        session.push_token, session.push_enabled = token, bool(token)
        session.save()
        return {}
    spaces = authorised_workspaces(request.user).filter(role=Role.MEMBER)
    ws = spaces.first()
    space_id = request.headers.get("X-Workspace")
    if space_id:
        ws = spaces.filter(pk=int(space_id)).first()
        if not ws:
            raise PermissionDenied
    if resource == "live" and not write:
        if not ws or ws.identity.development_only:
            raise PermissionDenied
        return ws, request.user.get_full_name() or "Member"
    if resource == "me" and not write:
        program = ""
        photo = None
        if ws:
            from config.people.models import Membership, Profile

            program = Membership.objects.filter(
                identity_id=ws.identity_id, scope=ws.scope
            ).values_list("program__name", flat=True).first() or ""
            image = Profile.objects.filter(identity_id=ws.identity_id).values_list(
                "photo", flat=True
            ).first()
            if image:
                photo = (
                    base64.b64encode(image).decode("ascii")
                    if len(image) <= 128 * 1024
                    else thumbnail(image)
                )
        return {
            "name": request.user.get_full_name(),
            "firstName": request.user.first_name.strip(),
            "program": program,
            "photo": photo,
            "id": request.user.pk,
            "expires": session.expires,
            "spaces": [{"id": s.pk, "name": s.get_scope_display()} for s in spaces],
            "workspace": ws.pk if ws else None,
            "learning": bool(ws and feature("learning")),
            "mentor": bool(
                ws
                and (
                    learn.MentorProfile.objects.filter(
                        member=ws, status__in=["active", "paused", "invited"]
                    ).exists()
                    or learn.open_mentorship(ws, False)
                )
            ),
            "applicant": bool(intake.owner_intake(request.user)),
            # Newer builds draw the newer screens only when this server says it understood them.
            "supports": sorted(APP_SUPPORTS.get()),
            "features": app_switches() if ws else {},
            # Which phones can get alerts from this server now, so the app never offers what can't arrive.
            "alerts": activity.alerts_ready(),
            # Brain Break, for builds that can draw it and members who can play it now.
            "brainBreak": brainbreak.available(ws),
        }
    if ws:
        if write:
            RoleAssignment.objects.select_for_update().get(pk=ws.pk)
            check(spaces.filter(pk=ws.pk).exists(), "Access changed.", 403)
        request.session[WORKSPACE_SESSION_KEY] = ws.pk
    # Measurements need no receipt: repeating one changes nothing a member can see.
    if resource == "problem" and write:
        activity.problem(ws, request.user, session.platform, d)
        return {}
    if resource == "alerts/ask" and write:
        if not ws:
            raise PermissionDenied
        moment, answer = d.get("moment", ""), d.get("answer", "")
        check(moment in activity.ALERT_MOMENTS and answer in activity.ALERT_ANSWERS, "Unknown answer.", 422)
        activity.alert_ask(ws, session.platform, moment, answer)
        return {}
    if resource.split("/")[0] == "activity" and write:
        if not ws:
            raise PermissionDenied
        pk = resource.partition("/")[2]
        if pk:
            activity.stayed(ws, int(pk), int(d["seconds"]))
        else:
            pk = activity.opened(ws, session, d.get("page", ""), d.get("device", ""))
        return {"id": int(pk) if pk else None, "unread": activity.unread(ws)}
    if write:
        key = uuid.UUID(request.headers.get("Idempotency-Key", ""))
        fingerprint = salted_hmac(
            "mobile.request", json.dumps(body, sort_keys=True), algorithm="sha256"
        ).hexdigest()
        previous = Action.objects.filter(user=request.user, key=key).first()
        if previous:
            check(
                previous.fingerprint == fingerprint
                and previous.kind == resource
                and previous.workspace_id == (ws.pk if ws else None)
            )
            return {"replayed": True, "id": previous.target}
    if resource.split("/")[0] == "application":
        result = application(request, resource, write)
    elif resource == "account/delete":
        result = safety.delete_account(request.user, d, check)
    elif not ws:
        raise PermissionDenied
    elif resource == "report":
        result = safety.report(ws, d, check)
    elif resource == "block":
        result = safety.block(ws, d, check)
    elif resource == "unblock":
        result = safety.unblock(ws, d)
    elif resource == "blocks":
        result = safety.blocks(ws)
    elif resource.split("/")[0] in ("projects", "studio", "reviews", "showcase"):
        result = studio.dispatch(request, ws, resource, write)
    elif resource.split("/")[0] == "brainbreak":
        try:
            result = brainbreak.dispatch(request, ws, resource, write)
        except brainbreak.Unavailable:
            raise Http404
        except brainbreak.Refused as exc:
            raise Problem(exc.status, str(exc), **exc.data)
    else:
        result = member.dispatch(request, ws, resource, write)
    if write:
        check(len(resource) <= 64, "Invalid action.", 400)
        Action.objects.create(
            user=request.user,
            workspace=ws,
            key=key,
            kind=resource,
            fingerprint=fingerprint,
            platform=session.platform,
            target=result.get("id"),
        )
    return result


@csrf_exempt
@never_cache
@sensitive_post_parameters()
def endpoint(request, resource):
    # Only native clients and same-origin requests. No credentialed CORS.
    # The short registration and the hello card are website-only until the app's screens show them (behaviour.features.for_web).
    native = NATIVE_CLIENT.set(True)
    shows = APP_SUPPORTS.set(supported(request.headers.get("X-DN-Supports")))
    try:
        # Keep failed sign-in counts even when the domain transaction rolls back.
        return reply(handle(request, resource))
    except Problem as exc:
        return reply({"error": exc.message, **exc.data}, exc.status)
    except (Http404, ObjectDoesNotExist):
        return reply({"error": "This item is unavailable."}, 404)
    except RequestDataTooBig:
        return reply({"error": "Upload a PDF up to 2 MB."}, 413)
    except PermissionDenied:
        return reply({"error": "You no longer have access."}, 403)
    except (learn.Refused, ValidationError) as exc:
        return reply({"error": str(exc)}, 422)
    except IntegrityError:
        return reply({"error": "Already updated. Refresh before retrying."}, 409)
    except (ValueError, TypeError, KeyError, OverflowError):
        return reply({"error": "Check the supplied fields."}, 400)
    finally:
        APP_SUPPORTS.reset(shows)
        NATIVE_CLIENT.reset(native)
