import hashlib
from urllib.parse import urlsplit
from uuid import uuid4

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods, require_POST
from django.views.decorators.debug import sensitive_post_parameters

from config.accounts.models import EmailIdentity, Role, RoleAssignment
from config.accounts.access import WORKSPACE_SESSION_KEY
from config.dashboard.layout import workspace_context
from config.invitation_url import is_loopback
from config.operations.wording import plain_form

from . import models as m
from .forms import ActivationForm, InvitationForm
from .invitations import (SUBJECT, prepare_send, provider_message_id, sanitise_mail_error, send_invitation,
                          token_matches, transmission_is_uncertain)
from .services import record


# The invitation lists, most useful first.
INCOMPLETE_LINK = ("This invitation link is invalid. Part of it may be missing, so open it from your email again. "
                   "If it still does not work, ask DigiNorth Management for a new invitation.")
STAGES = {"outstanding": "Waiting for a reply", "draft": "Drafts", "accepted": "Accepted", "expired": "Expired", "revoked": "Cancelled"}


def notify_invitation_managers(invitation, event, title):
    from config.operations.models import Notice
    managers = RoleAssignment.objects.filter(role=Role.MANAGEMENT, active=True, scope=invitation.scope,
        identity__user__is_active=True, identity__development_only=invitation.invited_by.identity.development_only,
        people_grants__capability=m.Capability.INVITE).distinct()
    for manager in managers:
        Notice.objects.get_or_create(workspace=manager, event_key=f"invitation:{invitation.pk}:{event}", defaults={
            "module": "people", "kind": "invitation", "target": invitation.pk, "title": title,
        })


def management_context(request):
    context = workspace_context(request)
    if not context or context["workspace"].role != Role.MANAGEMENT:
        raise PermissionDenied
    workspace = context["workspace"]
    if not workspace.people_grants.filter(capability=m.Capability.INVITE).exists():
        raise PermissionDenied
    context.update(local_invitation_links=is_loopback(urlsplit(settings.PUBLIC_BASE_URL).hostname), active_nav="People",
                   people_page=True, people_demo=workspace.identity.development_only,
                   back=reverse("invitations:history"), back_label="Back to invitations")
    return context


def permitted_invitation_roles(workspace):
    grants = set(workspace.people_grants.values_list("capability", flat=True))
    roles = [Role.MEMBER, Role.AMBASSADOR]
    if m.Capability.APPOINT_MANAGEMENT in grants:
        roles.append(Role.MANAGEMENT)
    return roles


@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def compose(request, pk=None):
    context = management_context(request)
    workspace = context["workspace"]
    item = get_object_or_404(m.Invitation, pk=pk, scope=workspace.scope, invited_by__identity__development_only=workspace.identity.development_only) if pk else None
    if item and item.status != m.Invitation.Status.DRAFT:
        raise Http404
    initial = {"token": uuid4()}
    context.update(
        heading="Finish this invitation" if item else "Invite a member",
        intro=f"They will get an email with a private link to join {workspace.get_scope_display()}.",
        expiry_hours=settings.INVITATION_EXPIRY_HOURS,
    )
    if item:
        initial.update(first_name=item.first_name, last_name=item.last_name, email=item.email, phone=item.phone,
                       message=item.message, role=item.role, responsibility=item.responsibility)
    form = InvitationForm(request.POST or None, initial=initial)
    form.fields["role"].choices = [(role, Role(role).label) for role in permitted_invitation_roles(workspace)]
    action = request.POST.get("submit_action") if request.method == "POST" else ""
    if request.method == "POST" and form.is_valid() and action in ("draft", "preview", "send"):
        data = form.cleaned_data
        if data["role"] not in permitted_invitation_roles(workspace):
            raise PermissionDenied
        if action == "preview":
            return render(request, "people/invitation_preview.html", {
                **context, "heading": "Check the email before you send it", "form": form, "data": data, "subject": SUBJECT,
                "intro": f"This is what {data['first_name']} will receive at {data['email']}.",
            })
        try:
            with transaction.atomic():
                if EmailIdentity.objects.filter(email__iexact=data["email"]).exists():
                    raise ValidationError("An account already uses this email address. Contact the member to arrange secure account linking.")
                if item:
                    locked = m.Invitation.objects.select_for_update().get(pk=item.pk)
                    if m.PortalApplication.objects.filter(invitation=locked).exists() and (
                        data["email"].lower() != locked.email.lower() or data["role"] != Role.MEMBER
                    ):
                        raise ValidationError("A community application invitation must retain its applicant email and member role.")
                    for key in ("first_name", "last_name", "email", "phone", "message", "role", "responsibility"):
                        setattr(locked, key, data[key])
                    locked.save()
                    item = locked
                else:
                    item = m.Invitation.objects.create(scope=workspace.scope, invited_by=workspace, status=m.Invitation.Status.DRAFT,
                                                       **{key: data[key] for key in ("first_name", "last_name", "email", "phone", "message", "role", "responsibility")})
                record(workspace, "invitation_draft_saved" if action == "draft" else "invitation_created", item.pk,
                       current={"status": item.status, "scope": item.scope})
                if action == "send":
                    item = m.Invitation.objects.select_for_update().get(pk=item.pk)
                    if item.email_status == m.Invitation.EmailStatus.SENDING:
                        raise ValidationError("This invitation is already being sent.")
                    raw = prepare_send(item)
                    item.email_status = m.Invitation.EmailStatus.SENDING
                    item.delivery_attempts += 1
                    item.last_attempt_at = timezone.now()
                    item.save(update_fields=("email_status", "delivery_attempts", "last_attempt_at"))
        except (IntegrityError, ValidationError) as error:
            form.add_error(None, error if isinstance(error, ValidationError) else "An active invitation already exists for this email and area.")
        else:
            if action == "send":
                try:
                    result = send_invitation(item, raw)
                except Exception as error:
                    item.email_status = (m.Invitation.EmailStatus.UNCERTAIN if transmission_is_uncertain(error)
                                         else m.Invitation.EmailStatus.FAILED)
                    item.delivery_error = sanitise_mail_error(error)
                    item.save(update_fields=("email_status", "delivery_error"))
                    record(workspace, "invitation_transmission_failed", item.pk, current={"email_status": item.email_status})
                    notify_invitation_managers(item, "failed", "Member invitation email transmission failed")
                    messages.error(request, "The invitation is saved, but the email could not be sent. Choose Try again to resend it.")
                else:
                    provider_id = provider_message_id(result)
                    if not provider_id:
                        item.email_status = m.Invitation.EmailStatus.UNCERTAIN
                        item.delivery_error = "Resend returned no provider message ID. Delivery is uncertain; retry only after checking Resend."
                        item.save(update_fields=("email_status", "delivery_error"))
                        record(workspace, "invitation_transmission_uncertain", item.pk, current={"email_status": item.email_status})
                        messages.error(request, "We could not confirm that the email was sent. Ask them to check their inbox before you send it again.")
                    else:
                        item.email_status = m.Invitation.EmailStatus.SENT
                        item.sent_at = timezone.now()
                        item.provider_email_id = provider_id
                        item.delivery_error = ""
                        item.save(update_fields=("email_status", "sent_at", "delivery_error", "provider_email_id"))
                        record(workspace, "invitation_sent", item.pk, current={"email_status": item.email_status})
                        messages.success(request, "Invitation sent.")
            else:
                messages.success(request, "Invitation draft saved.")
            return redirect("invitations:history")
    # "edit" comes from the preview page and simply opens the form again with everything still filled in.
    if request.method == "POST" and form.is_valid() and action not in ("draft", "preview", "send", "edit"):
        form.add_error(None, "Choose Send invitation, See the email first, or Save as draft.")
    return render(request, "people/invitation_form.html", {**context, "form": plain_form(form), "editing": bool(item)})


@never_cache
def history(request):
    context = management_context(request)
    workspace = context["workspace"]
    m.Invitation.objects.filter(scope=workspace.scope, status=m.Invitation.Status.OUTSTANDING,
        expires_at__lte=timezone.now(), invited_by__identity__development_only=workspace.identity.development_only).update(status=m.Invitation.Status.EXPIRED)
    qs = m.Invitation.objects.filter(scope=workspace.scope, invited_by__identity__development_only=workspace.identity.development_only).select_related("invited_by__identity__user")
    query, status = request.GET.get("q", "")[:120], request.GET.get("status", "")
    if query:
        qs = qs.filter(email__icontains=query) | qs.filter(first_name__icontains=query) | qs.filter(last_name__icontains=query)
    if status in m.Invitation.Status.values:
        qs = qs.filter(status=status)
    counts = dict(m.Invitation.objects.filter(scope=workspace.scope, invited_by__identity__development_only=workspace.identity.development_only)
                  .order_by().values_list("status").annotate(total=Count("pk")))
    keep = request.GET.copy()
    keep.pop("page", None)
    page = Paginator(qs.order_by("-created", "-pk"), 20).get_page(request.GET.get("page"))
    return render(request, "people/invitation_history.html", {
        **context, "heading": "Invitations", "intro": "See who has joined, resend a link or cancel an invitation.",
        "back": reverse("people:index"), "back_label": "Back to People", "invitations": page, "page": page,
        "stages": [("", "Everyone", sum(counts.values()))] + [(key, STAGES[key], counts.get(key, 0)) for key in STAGES],
        "filter": query, "status": status, "query": keep.urlencode(),
    })


@never_cache
@csrf_protect
@require_POST
def lifecycle_action(request, pk, action):
    context = management_context(request)
    actor = context["workspace"]
    item = get_object_or_404(m.Invitation, pk=pk, scope=actor.scope,
        invited_by__identity__development_only=actor.identity.development_only)
    try:
        with transaction.atomic():
            item = m.Invitation.objects.select_for_update().get(pk=item.pk)
            if action == "revoke":
                if item.status != m.Invitation.Status.OUTSTANDING:
                    raise ValidationError("Only invitations that are waiting for a reply can be cancelled.")
                old = item.status
                item.status = m.Invitation.Status.REVOKED
                item.save(update_fields=("status",))
                record(actor, "invitation_revoked", item.pk, previous={"status": old}, current={"status": item.status})
                messages.success(request, "Invitation cancelled. Their link no longer works.")
                return redirect("invitations:history")
            allowed = {
                "send": item.status == m.Invitation.Status.DRAFT,
                "retry": item.status == m.Invitation.Status.OUTSTANDING and item.email_status in (m.Invitation.EmailStatus.FAILED, m.Invitation.EmailStatus.UNCERTAIN),
                "resend": item.status == m.Invitation.Status.OUTSTANDING and item.email_status in (m.Invitation.EmailStatus.SENT, m.Invitation.EmailStatus.DELIVERED),
                "renew": item.status == m.Invitation.Status.EXPIRED,
            }
            if not allowed.get(action):
                raise ValidationError("This invitation has changed. Check its status and try again.")
            raw = prepare_send(item)  # A new explicit operation gets a fresh token and idempotency key.
            item.delivery_attempts += 1
            item.last_attempt_at = timezone.now()
            item.email_status = m.Invitation.EmailStatus.SENDING
            item.save(update_fields=("delivery_attempts", "last_attempt_at", "email_status"))
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("invitations:history")
    try:
        result = send_invitation(item, raw)
    except Exception as error:
        item.email_status = (m.Invitation.EmailStatus.UNCERTAIN if transmission_is_uncertain(error)
                             else m.Invitation.EmailStatus.FAILED)
        item.delivery_error = sanitise_mail_error(error)
        item.save(update_fields=("email_status", "delivery_error"))
        record(actor, "invitation_transmission_failed", item.pk, current={"email_status": item.email_status})
        notify_invitation_managers(item, f"failed:{item.delivery_attempts}", "Member invitation email transmission failed")
        messages.error(request, "The email could not be sent. Choose Try again to resend it.")
    else:
        provider_id = provider_message_id(result)
        if not provider_id:
            item.email_status = m.Invitation.EmailStatus.UNCERTAIN
            item.delivery_error = "Resend returned no provider message ID. Delivery is uncertain; retry only after checking Resend."
            item.save(update_fields=("email_status", "delivery_error"))
            record(actor, "invitation_transmission_uncertain", item.pk, current={"email_status": item.email_status})
            messages.error(request, "We could not confirm that the email was sent. Ask them to check their inbox before you send it again.")
        else:
            item.email_status = m.Invitation.EmailStatus.SENT
            item.sent_at = timezone.now()
            item.provider_email_id = provider_id
            item.delivery_error = ""
            item.save(update_fields=("email_status", "sent_at", "provider_email_id", "delivery_error"))
            record(actor, "invitation_resent" if action in ("retry", "resend", "renew") else "invitation_sent",
                   item.pk, current={"email_status": item.email_status})
            messages.success(request, "Invitation sent.")
    return redirect("invitations:history")


@sensitive_post_parameters("password1", "password2")
@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def accept(request, token=""):
    def unavailable(state, message, status=400, link=None):
        response = render(request, "accounts/invitation_state.html", {"state": state, "message": message, "link": link}, status=status)
        response["Referrer-Policy"] = "no-referrer"
        response["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'"
        return response

    if not token:
        return unavailable("Missing invitation token", "Copy the full activation link from your invitation email and open it in your browser.")
    if len(token) > 100:
        return unavailable("Invalid invitation", INCOMPLETE_LINK)
    digest = hashlib.sha256(token.encode()).hexdigest()
    item = m.Invitation.objects.filter(token_hash=digest).first()
    if not item:
        return unavailable("Invalid invitation", INCOMPLETE_LINK)
    state = None
    if item.status == m.Invitation.Status.ACCEPTED:
        return unavailable("Invitation already accepted", "Your account is ready. Sign in with your invited email address and the password you chose.",
                           link=("Go to sign in", reverse("login")))
    elif item.status == m.Invitation.Status.REVOKED:
        state = "Invitation revoked"
    elif item.status == m.Invitation.Status.EXPIRED or (item.expires_at and item.expires_at <= timezone.now()):
        state = "Invitation expired"
    elif item.status != m.Invitation.Status.OUTSTANDING or not item.expires_at or not token_matches(item, token):
        state = "Invalid invitation"
    if state:
        return unavailable(state, "Please contact DigiNorth Management for a new invitation.")
    User = get_user_model()
    user_stub = User(username=item.email, email=item.email, first_name=item.first_name, last_name=item.last_name)
    form = ActivationForm(request.POST if request.method == "POST" else None, user=user_stub)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                item = m.Invitation.objects.select_for_update().get(pk=item.pk)
                if item.status != m.Invitation.Status.OUTSTANDING or not item.expires_at or item.expires_at <= timezone.now() or not token_matches(item, token):
                    raise ValidationError("This invitation is no longer valid.")
                if EmailIdentity.objects.filter(email__iexact=item.email).exists():
                    raise ValidationError("An account already exists for this invited email address. Your existing password was not changed. Contact DigiNorth Management for help.")
                user = User.objects.create_user(username=item.email, email=item.email, first_name=item.first_name, last_name=item.last_name,
                                                password=form.cleaned_data["password1"])
                identity = EmailIdentity.objects.create(user=user, email=item.email)
                assignment = RoleAssignment.objects.create(identity=identity, role=item.role, scope=item.scope, active=True, is_default=True)
                m.Profile.objects.get_or_create(identity=identity, defaults={"phone": item.phone})
                accepted_at = timezone.now()
                membership = None
                if item.role == Role.MEMBER:
                    membership = m.Membership.objects.get(identity=identity, scope=item.scope)
                    membership.activated_at = accepted_at
                    membership.save(update_fields=["activated_at"])
                item.account, item.person = identity, membership
                item.status = m.Invitation.Status.ACCEPTED
                item.accepted_at = accepted_at
                item.save(update_fields=("account", "person", "status", "accepted_at"))
                from .portal import accepted_invitation
                accepted_invitation(item, membership)
                m.Requirement.objects.get_or_create(scope=item.scope, source=m.Requirement.Source.ACCOUNT,
                    defaults={"title": "Activate account", "description": "Create your DigiNorth account password.", "position": 0})
                record(assignment, "invitation_accepted", item.pk, previous={"status": "outstanding"}, current={"status": "accepted", "account": identity.pk})
                notify_invitation_managers(item, "accepted", "A member accepted an invitation")
        except DatabaseError:
            form.add_error(None, "Account activation could not be completed. Try again or contact DigiNorth Management.")
        except ValidationError as error:
            form.add_error(None, error.messages[0] if error.messages else "This invitation is no longer valid.")
        else:
            if item.role == Role.MEMBER:
                messages.success(request, "Your DigiNorth account is active. Sign in with your invited email address and new password.")
                response = redirect("login")
            else:
                login(request, user)
                request.session[WORKSPACE_SESSION_KEY] = assignment.pk
                messages.success(request, f"Your {item.get_role_display()} workspace is active.")
                response = redirect("dashboard")
            response["Referrer-Policy"] = "no-referrer"
            return response
    response = render(request, "accounts/activate.html", {"invitation": item, "form": form})
    # A native Chrome form POST can send Origin: null under no-referrer.
    # Preserve the origin for CSRF while keeping the invitation path private.
    response["Referrer-Policy"] = "strict-origin"
    response["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; form-action 'self'; frame-ancestors 'none'"
    return response
