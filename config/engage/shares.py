"""Shared links: one short address staff post in one place, such as a WhatsApp group (diginorth.net/j/whatsapp/).

What is recorded, and nothing more:
- Opening the link: a count, and a random number kept in that browser's own cookie so a second open is the same visitor.
  No IP address, device or network details. Link previews (WhatsApp fetching the page to draw its card) are not counted.
- A person, only when that browser then signs in (their member workspace) or starts registering (their registration).
- Staff and test accounts are marked and left out of the figures, so the team trying the link changes nothing.
Nothing here sends anything or changes a member's record. Recording can never stop someone from signing in or registering.
"""
import logging
import re
import secrets
from datetime import timedelta

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.signals import user_logged_in
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from config.accounts.models import Role, RoleAssignment, Scope
from config.behaviour.populations import staff_identities, test_identity_q
from .models import ShareLink, ShareVisit, Visit

log = logging.getLogger(__name__)
COOKIE = "dn_share"
SESSION = "share_visit"
KEEP_DAYS = 180          # how long a browser keeps its random number
ATTACH_DAYS = 7          # a sign-in counts for the link only within a week of opening it
BROWSER = re.compile(r"[A-Za-z0-9_-]{16,32}")
PREVIEWS = re.compile(r"whatsapp|facebookexternalhit|facebot|twitterbot|telegrambot|slackbot|linkedinbot|discordbot|"
                      r"skypeuripreview|googlebot|bingbot|bot/|crawler|spider|preview", re.I)


def is_preview(request):
    return request.method != "GET" or bool(PREVIEWS.search(request.META.get("HTTP_USER_AGENT", "")))


def is_staff_user(user):
    identity = getattr(user, "email_identity", None)
    if identity is None:
        return False
    return (identity.pk in staff_identities()
            or RoleAssignment.objects.filter(identity=identity).filter(test_identity_q()).exists()
            or identity.development_only)


def member_workspace(user):
    return (RoleAssignment.objects.filter(identity__user=user, role=Role.MEMBER, scope=Scope.ECOSYSTEM, active=True)
            .select_related("identity__user").first())


def attach_person(visit, user, now):
    """Fill in who this browser is, once. Returns the fields that changed."""
    changed = []
    if is_staff_user(user):
        if not visit.staff:
            visit.staff = True
            changed.append("staff")
        return changed
    workspace = member_workspace(user)
    if workspace and visit.workspace_id is None:
        visit.workspace, visit.signed_in = workspace, now
        changed += ["workspace", "signed_in"]
    elif workspace is None and visit.intake_id is None:
        from config.people.intake import owner_intake
        intake = owner_intake(user)
        if intake:
            visit.intake = intake
            changed.append("intake")
    return changed


def record(link, browser, user=None):
    now = timezone.now()
    for _ in range(2):
        try:
            with transaction.atomic():
                visit, created = ShareVisit.objects.select_for_update().get_or_create(link=link, browser=browser)
                fields = []
                if not created:
                    visit.opens += 1
                    visit.last_seen = now
                    fields += ["opens", "last_seen"]
                if user is not None:
                    fields += attach_person(visit, user, now)
                if fields:
                    visit.save(update_fields=fields)
                return visit
        except IntegrityError:      # two opens at the same moment: the second one finds the first
            continue
    return None


def current_visit(request):
    """The shared-link visit of this browser in the last week: from the session, else from the browser's own cookie."""
    since = timezone.now() - timedelta(days=ATTACH_DAYS)
    pk = request.session.get(SESSION) if hasattr(request, "session") else None
    if pk:
        visit = ShareVisit.objects.filter(pk=pk, last_seen__gte=since).first()
        if visit:
            return visit
    browser = request.COOKIES.get(COOKIE, "")
    if BROWSER.fullmatch(browser):
        return ShareVisit.objects.filter(browser=browser, last_seen__gte=since).order_by("-last_seen").first()
    return None


def note_registration(request, intake):
    """Called when someone sends the registration form. Never raises: registering must always work."""
    try:
        visit = current_visit(request)
        if visit and visit.intake_id is None and not visit.staff:
            ShareVisit.objects.filter(pk=visit.pk, intake=None).update(intake=intake, registered=timezone.now())
    except Exception:  # noqa: BLE001
        log.exception("Could not note a registration for a shared link")


def signed_in(sender, request=None, user=None, **kwargs):
    """On every sign-in: if this browser came through a shared link this week, note who it is. Never raises."""
    if request is None or user is None:
        return
    try:
        visit = current_visit(request)
        if visit is None:
            return
        with transaction.atomic():
            visit = ShareVisit.objects.select_for_update().get(pk=visit.pk)
            fields = attach_person(visit, user, timezone.now())
            if fields:
                visit.save(update_fields=fields)
    except Exception:  # noqa: BLE001
        log.exception("Could not note a sign-in for a shared link")


def connect():
    user_logged_in.connect(signed_in, dispatch_uid="engage-shared-link-sign-in")


def site(path):
    return settings.PUBLIC_BASE_URL.rstrip("/") + path


# ---- Switch invite_mate: a member's own link to invite a coursemate to their project ------------------------------------
# The same shared link the team uses, so it is counted the same way and shows in Insights. Its short name is
# p<project>-<random>, which is how the landing page knows the project and who invited. Nothing is ever sent for the
# member: they share it themselves. No rewards for inviting.

INVITE = re.compile(r"p(\d+)-[a-f0-9]{8}")


def invite_of(link):
    """A member's invite link: the project and who made it. None for the team's own links."""
    match = INVITE.fullmatch(link.slug)
    if not match:
        return None
    from config.operations.models import Project
    project = Project.objects.filter(pk=int(match.group(1))).first()
    return {"project": project, "by": link.created_by} if project else None


def member_invite(workspace, project):
    """This member's open invite link for the project, made the first time they ask for one."""
    found = ShareLink.objects.filter(created_by=workspace, slug__startswith=f"p{project.pk}-", closed=None).order_by("pk").first()
    if found:
        return found
    name = workspace.identity.user.get_full_name() or "A member"
    for _attempt in range(5):
        try:
            with transaction.atomic():
                return ShareLink.objects.create(slug=f"p{project.pk}-{secrets.token_hex(4)}", created_by=workspace,
                                                label=f"{name} invites a coursemate · {project.title}"[:120])
        except IntegrityError:
            continue
    raise RuntimeError("Could not make an invite link")


def invite_text(link, project):
    return f"I’m on DigiNorth working on {project.title}. Join me here: {site(reverse('share-link', args=[link.slug]))}"


# ---- The page people open -----------------------------------------------------------------------------------------------

@never_cache
@require_http_methods(["GET", "HEAD"])
def landing(request, slug):
    link = get_object_or_404(ShareLink, slug=slug)
    user = request.user if request.user.is_authenticated else None
    invite = invite_of(link)
    after = reverse("project-page", args=[invite["project"].pk]) if invite else reverse("dashboard")
    if user is not None:
        response = redirect(after)
    else:
        response = render(request, "engage/share_landing.html", {
            "address": site(reverse("share-link", args=[link.slug])),
            "picture": site(static("images/community-invitation.jpg")),
            "sign_in": reverse("login") + "?next=" + after,
            "invite": {"name": invite["by"].identity.user.first_name or "A member", "project": invite["project"].title} if invite else None,
        })
    if link.closed is None and not is_preview(request):
        browser = request.COOKIES.get(COOKIE, "")
        if not BROWSER.fullmatch(browser):
            browser = secrets.token_urlsafe(16)
        visit = record(link, browser, user)
        if visit is not None:
            request.session[SESSION] = visit.pk
        response.set_cookie(COOKIE, browser, max_age=KEEP_DAYS * 86400, secure=settings.SESSION_COOKIE_SECURE,
                            httponly=True, samesite="Lax")
    return response


# ---- Figures ------------------------------------------------------------------------------------------------------------

def people_of(link):
    """Every counted visitor of a link, sorted into what they did. Staff and test accounts are left out."""
    from config.people.models import Membership, RegistrationApproval
    rows = list(link.visits.filter(staff=False).select_related("workspace__identity__user", "intake__application"))
    approved = set(RegistrationApproval.objects.filter(intake__in=[r.intake_id for r in rows if r.intake_id])
                   .values_list("intake_id", flat=True))
    active = set(Membership.objects.filter(status="active").values_list("identity_id", flat=True))
    out = []
    for r in rows:
        new = bool(r.intake_id and r.registered)
        entry = {"visit": r, "opens": r.opens, "first": r.first_seen, "last": r.last_seen}
        if new:
            intake = r.intake
            applied = bool(intake.application_id and intake.application.submitted)
            is_member = bool(intake.identity_id and intake.identity_id in active and RoleAssignment.objects.filter(
                identity_id=intake.identity_id, role=Role.MEMBER, active=True).exists())
            entry.update(kind="new", name=intake.name, applied=applied, approved=intake.pk in approved, member=is_member,
                         step="Member" if is_member else "Approved" if intake.pk in approved else "Applied" if applied else "Started registering")
        elif r.workspace_id:
            seen = Visit.objects.filter(workspace_id=r.workspace_id, started__gte=r.first_seen)
            totals = seen.aggregate(seconds=Sum("seconds"))
            entry.update(kind="member", name=r.workspace.identity.user.get_full_name() or "A member", visits=seen.count(),
                         minutes=(totals["seconds"] or 0) // 60, step="Came back")
        elif r.intake_id:
            entry.update(kind="applicant", name=r.intake.name, step="Registered before; signed in")
        else:
            entry.update(kind="unknown", name="", step="Opened the link")
        out.append(entry)
    return out


def summary(link, rows=None):
    rows = people_of(link) if rows is None else rows
    new = [r for r in rows if r["kind"] == "new"]
    return {
        "opens": sum(r["opens"] for r in rows), "visitors": len(rows),
        "members": sum(1 for r in rows if r["kind"] == "member"), "new": len(new),
        "applied": sum(1 for r in new if r["applied"]), "approved": sum(1 for r in new if r["approved"]),
        "joined": sum(1 for r in new if r["member"]), "applicants": sum(1 for r in rows if r["kind"] == "applicant"),
        "unknown": sum(1 for r in rows if r["kind"] == "unknown"),
        "staff": link.visits.filter(staff=True).count(),
    }


# ---- Staff pages (management, whole ecosystem) --------------------------------------------------------------------------

class LinkForm(forms.Form):
    label = forms.CharField(max_length=120, label="Where you'll share it",
                            help_text="Only the team sees this, for example: WhatsApp group, DigiNorth community.")
    slug = forms.SlugField(max_length=40, label="Short name for the address",
                           help_text="Lowercase letters, numbers and hyphens. The address becomes diginorth.net/j/short-name/.")

    def clean_slug(self):
        slug = self.cleaned_data["slug"].strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,39}", slug):
            raise forms.ValidationError("Use 2 to 40 lowercase letters, numbers or hyphens, starting with a letter or number.")
        if ShareLink.objects.filter(slug=slug).exists():
            raise forms.ValidationError("A link with this short name already exists.")
        return slug


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def links(request):
    from .views import manager
    context = manager(request)
    form = LinkForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        link = ShareLink.objects.create(slug=form.cleaned_data["slug"], label=form.cleaned_data["label"], created_by=context["workspace"])
        messages.success(request, f"Your link is ready: {site(reverse('share-link', args=[link.slug]))}")
        return redirect("share-link-report", pk=link.pk)
    rows = [(link, site(reverse("share-link", args=[link.slug])), summary(link)) for link in ShareLink.objects.all()]
    return render(request, "engage/share_links.html", {**context, "heading": "Shared links", "active_nav": "Insights", "operations_page": True, "rows": rows, "form": form})


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def report(request, pk):
    from .views import manager
    context = manager(request)
    link = get_object_or_404(ShareLink, pk=pk)
    if request.method == "POST":
        op = request.POST.get("op")
        if op == "close" and link.closed is None:
            link.closed = timezone.now()
            link.save(update_fields=["closed"])
            messages.success(request, "The link still opens, but new visits are no longer counted.")
        elif op == "open" and link.closed is not None:
            link.closed = None
            link.save(update_fields=["closed"])
            messages.success(request, "Visits are counted again.")
        return redirect("share-link-report", pk=link.pk)
    rows = people_of(link)
    order = {"new": 0, "member": 1, "applicant": 2, "unknown": 3}
    rows.sort(key=lambda r: (order[r["kind"]], -r["first"].timestamp()))
    return render(request, "engage/share_link.html", {
        **context, "heading": link.label, "active_nav": "Insights", "operations_page": True, "link": link, "address": site(reverse("share-link", args=[link.slug])),
        "figures": summary(link, rows), "people": [r for r in rows if r["kind"] != "unknown"],
    })
