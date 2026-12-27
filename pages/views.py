from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.views import LoginView
from django.contrib.admin.views.decorators import staff_member_required
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Q, Count
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
import logging
import base64
import hashlib
import hmac
import json
from uuid import uuid4
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from datetime import timedelta
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt

from .forms import (
    BlogPostForm,
    EnquiryForm,
    EventForm,
    EventRegistrationForm,
    GalleryImageForm,
    JoinSubmissionForm,
    LeadershipMemberForm,
    ProjectForm,
    ProjectUpdateForm,
    FestivalRegistrationForm,
    CommunityRegistrationForm,
    HackathonIdeaSubmissionForm,
)
from .models import (
    BlogPost,
    Cohort,
    Discipline,
    Enquiry,
    Event,
    EventRegistration,
    GalleryImage,
    JoinSubmission,
    LeadershipMember,
    Programme,
    Project,
    ProjectUpdate,
    SiteMetric,
    FestivalRegistration,
    HackathonInvitation,
    HackathonIdeaSubmission,
    HackathonReview,
    ActivityLog,
    Announcement,
    CommunityRegistration,
    EmailCampaign,
    EmailCampaignRecipient,
    EmailMessage,
    EmailEvent,
    EmailSuppression,
)
from .nigeria_locations import NIGERIA_LOCATIONS
from .services.email import EmailService



ROLE_SUPER_ADMIN = "Super Admin"
ROLE_EVENT_MANAGER = "Event Manager"
ROLE_JUDGE_REVIEWER = "Judge / Reviewer"
ROLE_COMMUNICATION_MANAGER = "Communication Manager"
ALL_ROLES = [ROLE_SUPER_ADMIN, ROLE_EVENT_MANAGER, ROLE_JUDGE_REVIEWER, ROLE_COMMUNICATION_MANAGER]


def ensure_rbac_groups():
    from django.contrib.auth.models import Group
    for role_name in ALL_ROLES:
        Group.objects.get_or_create(name=role_name)


def generate_unique_admin_id():
    import re
    from django.db import transaction
    from .models import AdminProfile
    with transaction.atomic():
        existing = set(AdminProfile.objects.filter(admin_id__startswith="DN-ADM-").values_list("admin_id", flat=True))
        max_num = 0
        for aid in existing:
            m = re.search(r"DN-ADM-(\d+)", aid)
            if m:
                num = int(m.group(1))
                if num > max_num:
                    max_num = num
        new_num = max_num + 1
        candidate = f"DN-ADM-{new_num:04d}"
        while candidate in existing or AdminProfile.objects.filter(admin_id=candidate).exists():
            new_num += 1
            candidate = f"DN-ADM-{new_num:04d}"
        return candidate


def get_or_create_admin_profile(user):
    from .models import AdminProfile
    if not user or not user.is_authenticated:
        return None
    ensure_rbac_groups()
    profile, created = AdminProfile.objects.get_or_create(user=user)
    if not profile.admin_id:
        profile.admin_id = generate_unique_admin_id()
        profile.save(update_fields=["admin_id"])
    if profile.role_name == "Unassigned":
        if user.is_superuser:
            assign_user_role(user, ROLE_SUPER_ADMIN)
        elif user.is_staff:
            assign_user_role(user, ROLE_EVENT_MANAGER)
    return profile


def assign_user_role(user, role_name):
    from django.contrib.auth.models import Group
    ensure_rbac_groups()
    if role_name not in ALL_ROLES:
        raise ValueError(f"Invalid role: {role_name}")
    role_groups = Group.objects.filter(name__in=ALL_ROLES)
    user.groups.remove(*role_groups)
    g = Group.objects.get(name=role_name)
    user.groups.add(g)
    profile = get_or_create_admin_profile(user)
    return profile


def log_admin_activity(user, action, icon_type="activity"):
    profile = get_or_create_admin_profile(user)
    if profile:
        actor_str = f"{profile.admin_id} — {user.get_full_name() or user.username}"
    elif user and user.is_authenticated:
        actor_str = user.get_full_name() or user.username
    else:
        actor_str = "System"
    ActivityLog.objects.create(actor=actor_str, action=action, icon_type=icon_type)


def get_user_role(user):
    if not user or not user.is_authenticated:
        return None
    profile = get_or_create_admin_profile(user)
    return profile.role_name if profile else "Unassigned"


def role_required(*allowed_roles, perm=None):
    from functools import wraps
    from django.contrib.auth.views import redirect_to_login
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated or not request.user.is_staff:
                return redirect_to_login(request.get_full_path(), login_url="pages:dashboard_login")
            user_role = get_user_role(request.user)
            has_role = (user_role == ROLE_SUPER_ADMIN or user_role in allowed_roles or request.user.is_superuser)
            has_permission = perm and request.user.has_perm(perm)
            if has_role or has_permission:
                return view_func(request, *args, **kwargs)
            return HttpResponse("Permission denied.", status=403)
        return _wrapped
    return decorator


def _base_context(request_or_name, active_tab="overview", **extra):
    from django.http import HttpRequest
    request = None
    page_name = "dashboard"
    if isinstance(request_or_name, HttpRequest):
        request = request_or_name
    elif isinstance(request_or_name, str):
        page_name = request_or_name
        request = extra.pop("request", None)

    profile = None
    role_name = "Unassigned"
    admin_id = ""
    user_full_name = ""
    if request and hasattr(request, "user") and request.user.is_authenticated and request.user.is_staff:
        profile = get_or_create_admin_profile(request.user)
        role_name = profile.role_name if profile else "Unassigned"
        admin_id = profile.admin_id if profile else ""
        user_full_name = request.user.get_full_name() or request.user.username

    return {
        "page_name": page_name,
        "active_tab": active_tab,
        "user_profile": profile,
        "user_role": role_name,
        "admin_id": admin_id,
        "user_full_name": user_full_name,
        **extra
    }


def _public_events():
    return Event.objects.filter(is_published=True, status="published")


def _public_stories():
    return BlogPost.objects.filter(
        is_published=True, status="published", published_at__lte=timezone.now()
    ).select_related("author")


def _public_projects():
    return Project.objects.filter(is_published=True, is_archived=False).select_related(
        "programme", "cohort"
    )


def _public_leaders():
    return LeadershipMember.objects.filter(is_published=True, is_archived=False)


def _rate_limited(request, scope, limit=6, period=600):
    # REMOTE_ADDR is intentionally used instead of an untrusted client-supplied
    # forwarding header. The deployment proxy should preserve the real peer IP.
    address = request.META.get("REMOTE_ADDR", "unknown")
    key = f"form-rate:{scope}:{address}"
    try:
        count = cache.get(key, 0) + 1
        cache.set(key, count, period)
        return count > limit
    except Exception:
        return False


def home(request):
    events = _public_events().filter(Q(start_date__gte=timezone.localdate()) | Q(start_date__isnull=True))[:3]
    return render(
        request,
        "pages/home.html",
        _base_context(
            "home",
            metrics=SiteMetric.objects.filter(is_published=True)[:6],
            featured_projects=_public_projects().filter(is_featured=True)[:3],
            recent_updates=ProjectUpdate.objects.filter(status="published", published_at__lte=timezone.now()).select_related("project")[:3],
            featured_events=events,
            latest_stories=_public_stories()[:3],
            featured_leaders=_public_leaders().filter(is_featured=True)[:5],
        ),
    )


def ecosystem(request):
    return render(request, "pages/ecosystem.html", _base_context("ecosystem", metrics=SiteMetric.objects.filter(is_published=True), programmes=Programme.objects.filter(is_published=True).prefetch_related("cohorts")))


def community(request):
    return render(request, "pages/community.html", _base_context("community", disciplines=Discipline.objects.filter(is_published=True), projects=_public_projects().filter(accepting_contributors=True)[:4], events=_public_events()[:3], community_lead=_public_leaders().filter(role="Community Lead").first()))


def academy(request):
    programmes = Programme.objects.filter(programme_type="academy", is_published=True).prefetch_related("cohorts")
    return render(request, "pages/academy.html", _base_context("academy", programmes=programmes, projects=_public_projects().filter(programme__programme_type="academy")[:4], academy_lead=_public_leaders().filter(role="Academy Lead").first()))


def buildlab(request):
    programmes = Programme.objects.filter(programme_type="buildlab", is_published=True).prefetch_related("cohorts")
    return render(request, "pages/buildlab.html", _base_context("buildlab", programmes=programmes, projects=_public_projects().filter(programme__programme_type="buildlab")[:6], updates=ProjectUpdate.objects.filter(status="published", category="buildlab")[:4]))


def about(request):
    return render(request, "pages/about.html", _base_context("about", digi02_url=settings.PARTNER_URL_DIGI02, nethawk_url=settings.PARTNER_URL_NETHAWK, leaders=_public_leaders()))


def leadership(request):
    return render(request, "pages/leadership.html", _base_context("about", leaders=_public_leaders()))


def projects(request):
    queryset = _public_projects().prefetch_related("milestones")
    query = request.GET.get("q", "").strip()
    stage = request.GET.get("stage", "").strip()
    category = request.GET.get("category", "").strip()
    contribution = request.GET.get("contribution", "")
    if query:
        queryset = queryset.filter(Q(title__icontains=query) | Q(summary__icontains=query) | Q(technologies__icontains=query))
    if stage:
        queryset = queryset.filter(stage=stage)
    if category:
        queryset = queryset.filter(category=category)
    if contribution == "open":
        queryset = queryset.filter(accepting_contributors=True)
    return render(request, "pages/projects.html", _base_context("projects", page_obj=Paginator(queryset, 9).get_page(request.GET.get("page")), stages=Project.STAGE_CHOICES, categories=_public_projects().exclude(category="").values_list("category", flat=True).distinct(), filters={"q": query, "stage": stage, "category": category, "contribution": contribution}))


def project_detail(request, slug):
    project = get_object_or_404(_public_projects().prefetch_related("milestones", "updates"), slug=slug)
    updates = project.updates.filter(status="published", published_at__lte=timezone.now())
    related = _public_projects().filter(category=project.category).exclude(pk=project.pk)[:3]
    return render(request, "pages/project_detail.html", _base_context("projects", project=project, updates=updates, related_projects=related))


def updates(request):
    category = request.GET.get("category", "")
    queryset = ProjectUpdate.objects.filter(status="published", published_at__lte=timezone.now()).select_related("project", "programme", "author")
    if category:
        queryset = queryset.filter(category=category)
    return render(request, "pages/updates.html", _base_context("updates", page_obj=Paginator(queryset, 10).get_page(request.GET.get("page")), categories=ProjectUpdate.CATEGORY_CHOICES, selected_category=category))


@login_required
def submit_update(request):
    if request.method == "POST":
        form = ProjectUpdateForm(request.POST, request.FILES)
        if form.is_valid():
            form.save(author=request.user)
            messages.success(request, "Your update was submitted for staff review.")
            return redirect("pages:updates")
    else:
        form = ProjectUpdateForm()
    return render(request, "pages/update_submit.html", _base_context("updates", form=form))


def events(request):
    queryset = _public_events().order_by("start_date", "title")
    today = timezone.localdate()
    upcoming_events = queryset.filter(Q(start_date__gte=today) | Q(start_date__isnull=True))
    past_events = queryset.filter(start_date__lt=today).order_by("-start_date", "title")
    return render(
        request,
        "pages/events.html",
        _base_context(
            "events",
            event_items=queryset,
            upcoming_events=upcoming_events,
            past_events=past_events,
        ),
    )


def event_detail(request, slug):
    event = get_object_or_404(_public_events().prefetch_related("sections"), slug=slug)
    return render(request, "pages/event_detail.html", _base_context("events", event=event))


def event_register(request, slug):
    event = get_object_or_404(_public_events(), slug=slug)
    if not event.registration_is_open:
        messages.error(request, "Registration is not currently open for this event.")
        return redirect("pages:event_detail", slug=event.slug)
    if request.method == "POST":
        if _rate_limited(request, f"event:{event.pk}"):
            return render(request, "429.html", status=429)
        with transaction.atomic():
            event = get_object_or_404(_public_events().select_for_update(), pk=event.pk)
            if event.capacity and not event.allow_waitlist and event.registrations.filter(status="registered").count() >= event.capacity:
                messages.error(request, "This event has reached capacity and does not have a waitlist.")
                return redirect("pages:event_detail", slug=event.slug)
            form = EventRegistrationForm(request.POST, event=event)
            if form.is_valid():
                registration = form.save()
                request.session["registration_reference"] = registration.reference
                return redirect("pages:event_registration_success", slug=event.slug)
        messages.error(request, "Please correct the highlighted fields.")
    else:
        form = EventRegistrationForm(event=event)
    return render(request, "pages/event_register.html", _base_context("events", event=event, form=form))


def event_register_legacy(request, pk):
    event = get_object_or_404(_public_events(), pk=pk)
    return redirect("pages:event_register", slug=event.slug, permanent=True)


def event_registration_success(request, slug):
    event = get_object_or_404(_public_events(), slug=slug)
    reference = request.session.pop("registration_reference", None)
    if not reference:
        return redirect("pages:event_detail", slug=event.slug)
    return render(request, "pages/event_registration_success.html", _base_context("events", event=event, reference=reference))


def stories(request):
    queryset = _public_stories()
    category = request.GET.get("category", "")
    if category:
        queryset = queryset.filter(category=category)
    return render(request, "pages/stories.html", _base_context("stories", page_obj=Paginator(queryset, 9).get_page(request.GET.get("page")), categories=_public_stories().exclude(category="").values_list("category", flat=True).distinct(), selected_category=category))


def story_detail(request, slug):
    story = get_object_or_404(_public_stories(), slug=slug)
    related = _public_stories().filter(category=story.category).exclude(pk=story.pk)[:3]
    return render(request, "pages/story_detail.html", _base_context("stories", story=story, related_stories=related))


def gallery(request):
    items = GalleryImage.objects.filter(is_published=True).select_related("event")
    return render(request, "pages/gallery.html", _base_context("gallery", page_obj=Paginator(items, 18).get_page(request.GET.get("page"))))


def join(request):
    if request.method == "POST":
        if _rate_limited(request, "community"):
            return render(request, "429.html", status=429)
        form = JoinSubmissionForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Your community application has been received.")
            return redirect("pages:join")
        messages.error(request, "Please correct the highlighted fields.")
    else:
        form = JoinSubmissionForm()
    return render(request, "pages/join.html", _base_context("join", form=form, nigeria_locations=NIGERIA_LOCATIONS))


COMMUNITY_OPTIONS = {
    "user_types": [
        "Student", "Beginner", "Self-taught tech enthusiast", "Professional",
        "Freelancer", "Founder", "Educator or trainer", "Researcher", "Career switcher", "Other"
    ],
    "tech_areas": [
        "Software development", "Web development", "Mobile development", "Data analysis",
        "Data science", "Artificial intelligence or machine learning", "Cybersecurity",
        "Cloud computing", "DevOps", "Networking", "UI/UX design", "Product management",
        "Project management", "Quality assurance and testing", "Technical writing",
        "Blockchain or Web3", "Hardware or IoT", "Digital marketing", "Other"
    ],
    "join_reasons": [
        "Learn new technical skills", "Meet other tech professionals", "Find mentors",
        "Find mentees", "Collaborate on projects", "Find job or freelance opportunities",
        "Share knowledge", "Promote my work", "Attend events and workshops",
        "Build a startup or product", "Participate in open-source projects", "Other"
    ],
    "interested_activities": [
        "Technical workshops", "Coding sessions", "Hackathons", "Study groups",
        "Career discussions", "Networking events", "Mentorship sessions",
        "Project collaborations", "Startup discussions", "Technical talks", "Job opportunities"
    ],
    "learning_formats": [
        "In-person events", "Virtual meetings", "Online courses", "Written tutorials",
        "Live coding sessions", "Group projects", "One-on-one mentorship"
    ],
    "contributions": [
        "Teaching or hosting sessions", "Mentoring others", "Organizing events",
        "Sharing job and learning opportunities", "Writing tutorials", "Building community projects",
        "Providing technical support", "Sponsoring events", "Volunteering",
        "Networking and referrals", "I am not sure yet"
    ],
    "looking_for_options": [
        "A mentor", "A mentee", "Project collaborators", "Employment", "Freelance work",
        "Co-founders", "Investment or funding", "Learning partners", "None at the moment"
    ],
    "frequencies": [
        "Weekly", "Twice a month", "Monthly", "Occasionally", "I am not sure yet"
    ],
    "hackathon_areas": [
        "Software Development", "Artificial Intelligence", "Cybersecurity", "Data Science",
        "UI/UX Design", "Product Development", "Hardware / IoT", "Other"
    ],
}


logger = logging.getLogger(__name__)


def _form_errors(form):
    return {field: [str(error) for error in errors] for field, errors in form.errors.items()}


def _queue_transactional(template, *, message_type, recipient_email, recipient_name, subject, source_type, source_object_id, idempotency_key, context):
    html = render_to_string(f"emails/{template}.html", context)
    text = " ".join(html.replace("<", " <").replace(">", "> ").split())
    transaction.on_commit(lambda: EmailService.queue_transactional(message_type=message_type, recipient_email=recipient_email, recipient_name=recipient_name, subject=subject, html=html, text=text, source_type=source_type, source_object_id=source_object_id, idempotency_key=idempotency_key, context=context))


def _verify_resend_webhook(request):
    secret = settings.RESEND_WEBHOOK_SECRET
    event_id, timestamp, signature = request.headers.get("svix-id"), request.headers.get("svix-timestamp"), request.headers.get("svix-signature", "")
    if not secret or not event_id or not timestamp or not signature:
        return False
    try:
        key = base64.b64decode(secret.removeprefix("whsec_"))
        expected = base64.b64encode(hmac.new(key, f"{event_id}.{timestamp}.".encode() + request.body, hashlib.sha256).digest()).decode()
    except Exception:
        return False
    return any(hmac.compare_digest(part.strip().split(",", 1)[-1], expected) for part in signature.split())


@csrf_exempt
def resend_webhook(request):
    if request.method != "POST" or not _verify_resend_webhook(request):
        return HttpResponse("Invalid webhook", status=400)
    event_id = request.headers["svix-id"]
    try:
        payload = json.loads(request.body)
    except json.JSONDecodeError:
        return HttpResponse("Invalid JSON", status=400)
    event, created = EmailEvent.objects.get_or_create(provider="resend", provider_event_id=event_id, defaults={"provider_message_id": payload.get("data", {}).get("email_id", ""), "event_type": payload.get("type", ""), "recipient_email": payload.get("data", {}).get("to", [""])[0] if isinstance(payload.get("data", {}).get("to"), list) else payload.get("data", {}).get("to", ""), "payload": payload})
    if not created:
        return HttpResponse("OK")
    message_id, event_type = event.provider_message_id, event.event_type
    status_map = {"email.sent": "sent", "email.delivered": "delivered", "email.failed": "failed", "email.bounced": "bounced", "email.complained": "complained"}
    status = status_map.get(event_type)
    if status:
        for model in (EmailMessage, EmailCampaignRecipient):
            updates = {"status": status}
            if status == "delivered": updates["delivered_at"] = timezone.now()
            if status in {"failed", "bounced", "complained"}: updates["failed_at"] = timezone.now()
            model.objects.filter(provider_message_id=message_id).update(**updates)
        if status in {"bounced", "complained"} and event.recipient_email:
            EmailSuppression.objects.get_or_create(email=event.recipient_email.lower(), defaults={"reason": status})
    return HttpResponse("OK")


def community_register(request):
    if request.method == "POST":
        form = CommunityRegistrationForm(request.POST)
        if not form.is_valid():
            return JsonResponse({"success": False, "message": "Please correct the highlighted fields.", "errors": _form_errors(form)}, status=400)
        registration = form.save()
        ActivityLog.objects.create(
            actor=registration.full_name,
            action=f"Joined the DigiNorth community.",
            icon_type="activity"
        )
        _queue_transactional("community_welcome", message_type="community_confirmation", recipient_email=registration.email, recipient_name=registration.full_name, subject="Welcome to DigiNorth", source_type="community", source_object_id=registration.pk, idempotency_key=f"community-confirmation/{registration.pk}", context={"full_name": registration.full_name, "preferred_name": registration.preferred_name})
        
        return JsonResponse({"success": True, "registration_id": registration.pk, "status": registration.status, "created_at": registration.created_at.isoformat()})
    return render(request, "pages/community_register.html", _base_context("join", **COMMUNITY_OPTIONS))


HACKATHON_SUBMISSION_OPTIONS = {
    "roles": [
        "Frontend developer",
        "Backend developer",
        "Mobile developer",
        "Data analyst",
        "Data scientist",
        "AI or machine learning developer",
        "Cybersecurity specialist",
        "UI/UX designer",
        "Product manager",
        "Business or market researcher",
        "Technical writer",
        "Presenter or pitch lead",
        "Other"
    ],
    "experience_levels": [
        "Beginner",
        "Intermediate",
        "Advanced",
        "Professional"
    ],
    "categories": [
        "Education",
        "Healthcare",
        "Finance",
        "Governance or civic technology",
        "Climate or environment",
        "Transportation",
        "Security/defence",
        "Business productivity",
        "Social impact",
        "Artificial intelligence",
        "Other"
    ],
    "material_types": [
        "Wireframes",
        "Design mockups",
        "Prototype",
        "Research document",
        "Dataset",
        "Code repository",
        "Pitch deck",
        "None"
    ],
    "previous_work_stages": [
        "No",
        "Yes, only at the planning stage",
        "Yes, I have a prototype",
        "Yes, I have an existing product"
    ],
    "current_product_stages": [
        "Concept",
        "Early research",
        "Prototype",
        "Working product",
        "Existing product needing improvement"
    ],
}


def hackathon_submit(request, token=None):
    is_standalone_registration = request.resolver_match.url_name == "hackathon_register"
    invitation = None
    if token:
        try:
            invitation = HackathonInvitation.objects.get(token=token, is_active=True)
        except HackathonInvitation.DoesNotExist:
            invitation = None
    
    if request.method == "POST":
        form = HackathonIdeaSubmissionForm(request.POST, request.FILES)
        if not form.is_valid():
            return JsonResponse({"success": False, "message": "Please correct the highlighted fields.", "errors": _form_errors(form)}, status=400)
        try:
            with transaction.atomic():
                if invitation:
                    invitation = HackathonInvitation.objects.select_for_update().get(pk=invitation.pk, is_active=True)
                    if HackathonIdeaSubmission.objects.filter(invitation=invitation).exists():
                        return JsonResponse({"success": False, "message": "This invitation has already been used."}, status=409)
                submission = form.save(commit=False)
                submission.invitation = invitation
                submission.save()
                ActivityLog.objects.create(actor=submission.full_name, action=f"New submission received: '{submission.idea_title}' by {submission.team_name or submission.full_name}", icon_type="submission")
        except IntegrityError:
            return JsonResponse({"success": False, "message": "This invitation has already been used."}, status=409)
        except Exception:
            logger.exception("Hackathon submission could not be saved")
            return JsonResponse({"success": False, "message": "We could not save your submission. Please try again."}, status=500)
        _queue_transactional("hackathon_submission_received", message_type="hackathon_submission_confirmation", recipient_email=submission.email, recipient_name=submission.full_name, subject="We received your DigiNorth Hackathon idea", source_type="submission", source_object_id=submission.pk, idempotency_key=f"hackathon-submission-confirmation/{submission.pk}", context={"full_name": submission.full_name, "idea_title": submission.idea_title, "submission_id": submission.submission_id, "submitted_at": submission.created_at.strftime("%B %d, %Y %H:%M UTC")})
        success_url = reverse("pages:hackathon_registration_success", kwargs={"submission_id": submission.submission_id})
        if request.headers.get("Accept") == "application/json" or request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": True, "submission_id": submission.submission_id, "status": submission.status, "created_at": submission.created_at.isoformat(), "success_url": success_url})
        if is_standalone_registration:
            return redirect(success_url)
        return JsonResponse({"success": True, "submission_id": submission.submission_id, "status": submission.status, "created_at": submission.created_at.isoformat(), "success_url": success_url})

    context = _base_context("events", **HACKATHON_SUBMISSION_OPTIONS)
    context["invitation"] = invitation
    context["token"] = token
    context["is_standalone_registration"] = is_standalone_registration
    return render(request, "pages/hackathon_submit.html", context)


def hackathon_registration_success(request, submission_id):
    submission = get_object_or_404(HackathonIdeaSubmission, submission_id=submission_id)
    return render(
        request,
        "pages/hackathon_registration_success.html",
        _base_context("events", submission=submission),
    )


ENQUIRY_LABELS = dict(Enquiry.TYPE_CHOICES)


def enquiry(request, enquiry_type):
    if enquiry_type not in ENQUIRY_LABELS:
        return render(request, "404.html", status=404)
    if request.method == "POST":
        if _rate_limited(request, f"enquiry:{enquiry_type}"):
            return render(request, "429.html", status=429)
        form = EnquiryForm(request.POST, enquiry_type=enquiry_type)
        if form.is_valid():
            form.save()
            messages.success(request, f"Your {ENQUIRY_LABELS[enquiry_type].lower()} has been received.")
            return redirect("pages:enquiry", enquiry_type=enquiry_type)
    else:
        form = EnquiryForm(enquiry_type=enquiry_type)
    return render(request, "pages/enquiry.html", _base_context(enquiry_type, form=form, enquiry_type=enquiry_type, enquiry_label=ENQUIRY_LABELS[enquiry_type]))


def sponsor(request):
    return redirect("pages:enquiry", enquiry_type="sponsor", permanent=True)


def privacy(request):
    return render(request, "pages/privacy.html", _base_context("privacy"))


class DashboardLoginView(LoginView):
    template_name = "dashboard/login.html"
    redirect_authenticated_user = True

    def get_success_url(self):
        return reverse_lazy("pages:dashboard_home") if self.request.user.is_staff else reverse_lazy("pages:home")


@require_POST
@login_required
def dashboard_logout(request):
    logout(request)
    return redirect("pages:home")


@staff_member_required(login_url="pages:dashboard_login")
def dashboard_home(request):
    can_view_applications = request.user.has_perm("pages.view_joinsubmission")
    return render(request, "dashboard/home.html", _base_context("dashboard", section="home", events_count=Event.objects.filter(status="published").count(), gallery_count=GalleryImage.objects.filter(is_published=True).count(), join_count=JoinSubmission.objects.filter(status="new").count() if can_view_applications else 0, blog_count=BlogPost.objects.filter(status="published").count(), projects_count=Project.objects.filter(is_archived=False).count(), updates_pending=ProjectUpdate.objects.filter(status="submitted").count(), enquiry_count=Enquiry.objects.filter(status="new").count() if request.user.has_perm("pages.view_enquiry") else 0, recent_submissions=JoinSubmission.objects.all()[:8] if can_view_applications else []))


@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.view_event", raise_exception=True)
def dashboard_events(request):
    if request.method == "POST" and not request.user.has_perm("pages.add_event"):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    form = EventForm(request.POST or None, request.FILES or None) if request.user.has_perm("pages.add_event") else None
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Event created successfully.")
        return redirect("pages:dashboard_events")
    return render(request, "dashboard/events.html", _base_context("dashboard", section="events", form=form, items=Event.objects.all()))


@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.change_event", raise_exception=True)
def dashboard_event_edit(request, pk):
    item = get_object_or_404(Event, pk=pk)
    form = EventForm(request.POST or None, request.FILES or None, instance=item)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Event updated.")
        return redirect("pages:dashboard_events")
    return render(request, "dashboard/events.html", _base_context("dashboard", section="events", form=form, items=Event.objects.all(), editing=item))


@require_POST
@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.delete_event", raise_exception=True)
def dashboard_event_delete(request, pk):
    item = get_object_or_404(Event, pk=pk)
    item.status, item.is_published = "archived", False
    item.save(update_fields=["status", "is_published"])
    messages.success(request, f"{item.title} was archived.")
    return redirect("pages:dashboard_events")


@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.view_galleryimage", raise_exception=True)
def dashboard_gallery(request):
    if request.method == "POST" and not request.user.has_perm("pages.add_galleryimage"):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    form = GalleryImageForm(request.POST or None, request.FILES or None) if request.user.has_perm("pages.add_galleryimage") else None
    if request.method == "POST" and form.is_valid():
        form.save(); messages.success(request, "Gallery item created successfully."); return redirect("pages:dashboard_gallery")
    return render(request, "dashboard/gallery.html", _base_context("dashboard", section="gallery", form=form, items=GalleryImage.objects.all()))


@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.change_galleryimage", raise_exception=True)
def dashboard_gallery_edit(request, pk):
    item = get_object_or_404(GalleryImage, pk=pk)
    form = GalleryImageForm(request.POST or None, request.FILES or None, instance=item)
    if request.method == "POST" and form.is_valid():
        form.save(); messages.success(request, "Gallery item updated."); return redirect("pages:dashboard_gallery")
    return render(request, "dashboard/gallery.html", _base_context("dashboard", section="gallery", form=form, items=GalleryImage.objects.all(), editing=item))


@require_POST
@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.delete_galleryimage", raise_exception=True)
def dashboard_gallery_delete(request, pk):
    item = get_object_or_404(GalleryImage, pk=pk); name = item.title; item.delete()
    messages.success(request, f"{name} was deleted.")
    return redirect("pages:dashboard_gallery")


@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.view_blogpost", raise_exception=True)
def dashboard_blog(request):
    if request.method == "POST" and not request.user.has_perm("pages.add_blogpost"):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    form = BlogPostForm(request.POST or None, request.FILES or None) if request.user.has_perm("pages.add_blogpost") else None
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False); item.author = request.user; item.save(); messages.success(request, "Story created successfully."); return redirect("pages:dashboard_blog")
    return render(request, "dashboard/blog.html", _base_context("dashboard", section="blog", form=form, items=BlogPost.objects.all()))


@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.change_blogpost", raise_exception=True)
def dashboard_blog_edit(request, pk):
    item = get_object_or_404(BlogPost, pk=pk); form = BlogPostForm(request.POST or None, request.FILES or None, instance=item)
    if request.method == "POST" and form.is_valid():
        form.save(); messages.success(request, "Story updated."); return redirect("pages:dashboard_blog")
    return render(request, "dashboard/blog.html", _base_context("dashboard", section="blog", form=form, items=BlogPost.objects.all(), editing=item))


@require_POST
@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.delete_blogpost", raise_exception=True)
def dashboard_blog_delete(request, pk):
    item = get_object_or_404(BlogPost, pk=pk); item.status, item.is_published = "archived", False; item.save(update_fields=["status", "is_published"])
    messages.success(request, f"{item.title} was archived.")
    return redirect("pages:dashboard_blog")


@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.view_leadershipmember", raise_exception=True)
def dashboard_leadership(request):
    if request.method == "POST" and not request.user.has_perm("pages.add_leadershipmember"):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    form = LeadershipMemberForm(request.POST or None, request.FILES or None) if request.user.has_perm("pages.add_leadershipmember") else None
    if request.method == "POST" and form and form.is_valid():
        form.save()
        messages.success(request, "Leadership profile created.")
        return redirect("pages:dashboard_leadership")
    return render(request, "dashboard/leadership.html", _base_context("dashboard", section="leadership", form=form, items=LeadershipMember.objects.all()))


@require_POST
@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.change_leadershipmember", raise_exception=True)
def dashboard_leadership_archive(request, pk):
    item = get_object_or_404(LeadershipMember, pk=pk)
    item.is_archived, item.is_published = True, False
    item.save(update_fields=["is_archived", "is_published", "updated_at"])
    messages.success(request, f"{item.full_name}'s profile was archived.")
    return redirect("pages:dashboard_leadership")


@staff_member_required(login_url="pages:dashboard_login")
def dashboard_projects(request):
    if not request.user.has_perm("pages.view_project"):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    form = ProjectForm(request.POST or None, request.FILES or None) if request.user.has_perm("pages.add_project") else None
    if request.method == "POST" and form and form.is_valid():
        form.save(); messages.success(request, "Project created."); return redirect("pages:dashboard_projects")
    return render(request, "dashboard/projects.html", _base_context("dashboard", section="projects", form=form, items=Project.objects.all()))


@require_POST
@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.delete_project", raise_exception=True)
def dashboard_project_archive(request, pk):
    item = get_object_or_404(Project, pk=pk); item.is_archived, item.is_published = True, False; item.save(update_fields=["is_archived", "is_published"])
    messages.success(request, f"{item.title} was archived.")
    return redirect("pages:dashboard_projects")


@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.view_projectupdate", raise_exception=True)
def dashboard_updates(request):
    return render(request, "dashboard/updates.html", _base_context("dashboard", section="updates", items=ProjectUpdate.objects.select_related("project", "author")))


@require_POST
@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.change_projectupdate", raise_exception=True)
def dashboard_update_publish(request, pk):
    item = get_object_or_404(ProjectUpdate, pk=pk); item.status = "published"; item.published_at = timezone.now(); item.reviewer = request.user; item.save(update_fields=["status", "published_at", "reviewer"])
    messages.success(request, f"{item.title} is now public.")
    return redirect("pages:dashboard_updates")


@staff_member_required(login_url="pages:dashboard_login")
@permission_required("pages.view_joinsubmission", raise_exception=True)
def dashboard_submissions(request):
    registrations = EventRegistration.objects.select_related("event") if request.user.has_perm("pages.view_eventregistration") else []
    enquiries = Enquiry.objects.all() if request.user.has_perm("pages.view_enquiry") else []
    return render(request, "dashboard/submissions.html", _base_context("dashboard", section="submissions", items=JoinSubmission.objects.all(), event_registrations=registrations, enquiries=enquiries))


def robots(request):
    sitemap_url = request.build_absolute_uri(reverse("pages:sitemap"))
    return HttpResponse(f"User-agent: *\nAllow: /\nDisallow: /dashboard/\nSitemap: {sitemap_url}\n", content_type="text/plain")


def sitemap(request):
    static_names = ["home", "ecosystem", "community", "academy", "buildlab", "projects", "updates", "events", "stories", "gallery", "about", "join", "privacy"]
    urls = [request.build_absolute_uri(reverse(f"pages:{name}")) for name in static_names]
    urls += [request.build_absolute_uri(reverse("pages:project_detail", kwargs={"slug": item.slug})) for item in _public_projects()]
    urls += [request.build_absolute_uri(reverse("pages:event_detail", kwargs={"slug": item.slug})) for item in _public_events()]
    urls += [request.build_absolute_uri(reverse("pages:story_detail", kwargs={"slug": item.slug})) for item in _public_stories()]
    body = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(f"<url><loc>{url}</loc></url>" for url in urls) + "</urlset>"
    return HttpResponse(body, content_type="application/xml")


def error_400(request, exception=None):
    return render(request, "400.html", status=400)


def error_403(request, exception=None):
    return render(request, "403.html", status=403)


def error_404(request, exception=None):
    return render(request, "404.html", status=404)


def error_500(request):
    return render(request, "500.html", status=500)


def festival_register(request):
    if request.method == "POST":
        if _rate_limited(request, "festival"):
            return render(request, "429.html", status=429)
        form = FestivalRegistrationForm(request.POST)
        if form.is_valid():
            reg = form.save()
            ActivityLog.objects.create(
                actor=reg.full_name,
                action=f"{reg.full_name} registered for DigiNorth Community",
                icon_type="community"
            )
            # If interested in the hackathon, send email to admin
            if reg.interested_in_hackathon == "yes":
                subject = f"[DigiNorth Festival] New Hackathon Registration: {reg.full_name}"
                message = (
                    f"A new applicant has registered for the DigiNorth Festival and expressed interest in the Hackathon.\n\n"
                    f"Details:\n"
                    f"Full Name: {reg.full_name}\n"
                    f"Email: {reg.email}\n"
                    f"Phone: {reg.phone}\n"
                    f"Location: {reg.city}, {reg.state}\n"
                    f"Tech Skill: {reg.tech_skill or 'Not specified'}\n"
                    f"Interested in Hackathon: Yes\n"
                    f"Registered At: {reg.created_at}\n\n"
                    f"Review and approve this registration in the admin dashboard: "
                    f"{request.build_absolute_uri(reverse('pages:dashboard_festival'))}"
                )
                try:
                    send_mail(
                        subject,
                        message,
                        settings.DEFAULT_FROM_EMAIL,
                        [settings.DEFAULT_FROM_EMAIL],
                        fail_silently=True,
                    )
                except Exception:
                    pass
            messages.success(request, "Registration successful! Welcome to the DigiNorth Festival.")
            return redirect("pages:home")
        messages.error(request, "Please correct the highlighted fields.")
    else:
        form = FestivalRegistrationForm()
    return render(
        request,
        "pages/festival_register.html",
        _base_context("festival", form=form, nigeria_locations=NIGERIA_LOCATIONS),
    )


@staff_member_required(login_url="pages:dashboard_login")
def dashboard_festival(request):
    all_registrations = FestivalRegistration.objects.all()
    
    # Calculate counts for dashboard brief cards
    total_count = all_registrations.count()
    hackathon_count = all_registrations.filter(interested_in_hackathon="yes").count()
    approved_count = all_registrations.filter(status="approved").count()
    email_sent_count = all_registrations.filter(email_sent=True).count()
    
    # Apply filters
    items = all_registrations
    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    hackathon_filter = request.GET.get("hackathon", "").strip()

    if q:
        items = items.filter(
            Q(full_name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q)
        )
    if status_filter:
        items = items.filter(status=status_filter)
    if hackathon_filter:
        items = items.filter(interested_in_hackathon=hackathon_filter)

    return render(
        request,
        "dashboard/festival.html",
        _base_context(
            "dashboard",
            section="festival",
            items=items,
            total_count=total_count,
            hackathon_count=hackathon_count,
            approved_count=approved_count,
            email_sent_count=email_sent_count,
            filters={"q": q, "status": status_filter, "hackathon": hackathon_filter},
        ),
    )



@require_POST
@staff_member_required(login_url="pages:dashboard_login")
def dashboard_festival_approve(request, pk):
    reg = get_object_or_404(FestivalRegistration, pk=pk)
    reg.status = "approved"
    
    # Send email selection congrats message
    subject = "Congratulations! You have been selected for the DigiNorth Hackathon!"
    event_url = getattr(settings, "FESTIVAL_HACKATHON_REGISTRATION_URL", "https://diginorth.net/events/diginorth-festival/register/")
    
    message = (
        f"Hello {reg.full_name},\n\n"
        f"Congratulations! We are pleased to inform you that you have been selected to participate "
        f"in the DigiNorth Hackathon at the DigiNorth Festival!\n\n"
        f"To complete your registration for the main hackathon event, please use the following link:\n"
        f"{event_url}\n\n"
        f"We look forward to seeing the amazing ideas and projects you will build!\n\n"
        f"Best regards,\n"
        f"The DigiNorth Team"
    )
    try:
        send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [reg.email],
            fail_silently=False,
        )
        reg.email_sent = True
    except Exception as e:
        messages.error(request, f"Approved, but failed to send email: {e}")
        
    reg.save()
    messages.success(request, f"Registration for {reg.full_name} has been approved.")
    return redirect("pages:dashboard_festival")


@require_POST
@staff_member_required(login_url="pages:dashboard_login")
def dashboard_festival_reject(request, pk):
    reg = get_object_or_404(FestivalRegistration, pk=pk)
    reg.status = "declined"
    reg.save()
    messages.success(request, f"Registration for {reg.full_name} has been declined.")
    return redirect("pages:dashboard_festival")


# ==========================================
# DIGINORTH COMMAND CENTER BACKEND VIEWS
# ==========================================

import csv
from django.http import HttpResponse

@role_required(ROLE_SUPER_ADMIN, ROLE_EVENT_MANAGER, ROLE_JUDGE_REVIEWER, ROLE_COMMUNICATION_MANAGER)
def dashboard_command_overview(request):
    from django.db.models import Count
    from .models import CommunityRegistration, HackathonIdeaSubmission, HackathonReview, ActivityLog
    
    community_qs = CommunityRegistration.objects.all()
    hackathon_subs = HackathonIdeaSubmission.objects.all()

    total_community = community_qs.count()
    total_ideas = hackathon_subs.count()
    pending_reviews = hackathon_subs.filter(status="under_review").count()
    shortlisted_teams = hackathon_subs.filter(status="shortlisted").count()
    finalists_count = hackathon_subs.filter(status="finalist").count()
    winners_count = hackathon_subs.filter(status="winner").count()
    active_judges = HackathonReview.objects.values("judge_name").distinct().count() or 0

    # Pipeline funnel calculations
    pipeline_counts = [
        ("Community Registrations", total_community),
        ("Hackathon Submissions", total_ideas),
        ("Under Review", pending_reviews),
        ("Shortlisted", shortlisted_teams),
        ("Finalists", finalists_count),
        ("Winners", winners_count),
    ]
    pipeline = []
    base_population = total_community if total_community > 0 else (total_ideas if total_ideas > 0 else 1)
    for index, (stage, count) in enumerate(pipeline_counts):
        if index == 0:
            pct = 100.0 if count > 0 else 0.0
        else:
            pct = round((count / base_population) * 100, 1) if base_population else 0.0
        pipeline.append({"stage": stage, "count": count, "pct": pct, "is_start": index == 0})

    # Category breakdown for Innovation Pulse
    categories_raw = hackathon_subs.values("category").annotate(count=Count("id")).order_by("-count")
    total_cat_ideas = total_ideas or 1
    categories = []
    colors = ["#003C78", "#0066CC", "#00A3FF", "#00D2FF", "#00E5FF", "#7C3AED"]
    for idx, c in enumerate(categories_raw):
        cnt = c["count"]
        categories.append({
            "name": c["category"] or "Other",
            "count": cnt,
            "pct": round((cnt / total_cat_ideas) * 100, 1),
            "color": colors[idx % len(colors)]
        })

    # Top Ideas calculated directly from real judging reviews / submission score
    top_ideas = HackathonIdeaSubmission.objects.exclude(score=0.0).order_by("-score")[:5]
    recent_activities = ActivityLog.objects.all()[:8]

    context = _base_context(
        request,
        active_tab="overview",
        total_community=total_community,
        total_ideas=total_ideas,
        pending_reviews=pending_reviews,
        shortlisted_teams=shortlisted_teams,
        finalists_count=finalists_count,
        winners_count=winners_count,
        active_judges=active_judges,
        pipeline=pipeline,
        categories=categories,
        top_ideas=top_ideas,
        recent_activities=recent_activities,
    )
    return render(request, "dashboard/command_overview.html", context)


@role_required(ROLE_SUPER_ADMIN, ROLE_EVENT_MANAGER, ROLE_COMMUNICATION_MANAGER)
def dashboard_command_community(request):
    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    tech_track = request.GET.get("tech_track", "").strip()

    members_qs = CommunityRegistration.objects.all().order_by("-created_at")
    if q:
        members_qs = members_qs.filter(
            Q(full_name__icontains=q) | Q(email__icontains=q) | Q(tech_areas__icontains=q) | Q(location__icontains=q)
        )
    if tech_track:
        members_qs = members_qs.filter(tech_areas__icontains=tech_track)

    submissions_by_email = {
        submission.email.lower(): submission
        for submission in HackathonIdeaSubmission.objects.order_by("-created_at")
    }

    members = list(members_qs)
    for m in members:
        m.hackathon_sub = submissions_by_email.get(m.email.lower())

    if status_filter:
        if status_filter == "not_registered":
            members = [m for m in members if not m.hackathon_sub]
        else:
            members = [m for m in members if m.hackathon_sub and m.hackathon_sub.status == status_filter]

    selected_member_id = request.GET.get("member_id")
    selected_member = None
    if selected_member_id:
        selected_member = next((m for m in members if str(m.pk) == str(selected_member_id)), None)
    if not selected_member and members:
        selected_member = members[0]

    total_members = CommunityRegistration.objects.count()
    hackathon_submitted_count = HackathonIdeaSubmission.objects.count()
    new_this_week = CommunityRegistration.objects.filter(created_at__gte=timezone.now() - timedelta(days=7)).count()

    from django.core.paginator import Paginator
    paginator = Paginator(members, 20)
    page_number = request.GET.get('page')
    items = paginator.get_page(page_number)

    context = _base_context(
        request,
        active_tab="community",
        items=items,
        selected_member=selected_member,
        total_members=total_members,
        hackathon_submitted_count=hackathon_submitted_count,
        new_this_week=new_this_week,
        filters={"q": q, "status": status_filter, "tech_track": tech_track},
    )
    return render(request, "dashboard/command_community.html", context)


@role_required(ROLE_SUPER_ADMIN, ROLE_EVENT_MANAGER, ROLE_JUDGE_REVIEWER, ROLE_COMMUNICATION_MANAGER)
def dashboard_command_hackathon(request):
    status_tab = request.GET.get("status", "all").strip()
    q = request.GET.get("q", "").strip()

    submissions = HackathonIdeaSubmission.objects.all()
    if status_tab != "all":
        submissions = submissions.filter(status=status_tab)
    if q:
        submissions = submissions.filter(
            Q(idea_title__icontains=q) | Q(full_name__icontains=q) | Q(team_name__icontains=q) | Q(submission_id__icontains=q)
        )

    selected_id = request.GET.get("sub_id")
    selected_submission = None
    if selected_id:
        selected_submission = submissions.filter(pk=selected_id).first()
    if not selected_submission and submissions.exists():
        selected_submission = submissions.first()

    all_count = HackathonIdeaSubmission.objects.count()
    under_review_count = HackathonIdeaSubmission.objects.filter(status="under_review").count()
    shortlisted_count = HackathonIdeaSubmission.objects.filter(status="shortlisted").count()
    finalists_count = HackathonIdeaSubmission.objects.filter(status="finalist").count()
    winners_count = HackathonIdeaSubmission.objects.filter(status="winner").count()

    from django.core.paginator import Paginator
    paginator = Paginator(submissions, 20)
    page_number = request.GET.get('page')
    items = paginator.get_page(page_number)

    context = _base_context(
        request,
        active_tab="hackathon",
        items=items,
        selected_submission=selected_submission,
        status_tab=status_tab,
        all_count=all_count,
        under_review_count=under_review_count,
        shortlisted_count=shortlisted_count,
        finalists_count=finalists_count,
        winners_count=winners_count,
        category_count=HackathonIdeaSubmission.objects.exclude(category="").values("category").distinct().count(),
        filters={"q": q, "status": status_tab},
    )
    return render(request, "dashboard/command_hackathon.html", context)


@role_required(ROLE_SUPER_ADMIN, ROLE_EVENT_MANAGER, ROLE_JUDGE_REVIEWER)
def dashboard_command_judging(request):
    from django.db.models import Count
    q = request.GET.get("q", "").strip()
    category_filter = request.GET.get("category", "").strip()
    selected_id = request.GET.get("sub_id")
    selected_submission = None
    if selected_id:
        selected_submission = HackathonIdeaSubmission.objects.filter(pk=selected_id).first()
    if not selected_submission:
        selected_submission = HackathonIdeaSubmission.objects.order_by("-score").first()

    active_judges = HackathonReview.objects.values("judge_name").distinct().count()
    ideas_reviewed = HackathonReview.objects.count()

    all_scores = [r.overall_score for r in HackathonReview.objects.all() if r.overall_score is not None]
    avg_score = round(sum(all_scores) / len(all_scores), 1) if all_scores else 0.0

    reviews_qs = HackathonReview.objects.select_related("submission").all()
    if q:
        reviews_qs = reviews_qs.filter(
            Q(submission__idea_title__icontains=q)
            | Q(submission__full_name__icontains=q)
            | Q(submission__team_name__icontains=q)
        )
    if category_filter:
        reviews_qs = reviews_qs.filter(submission__category=category_filter)
    leaderboard = sorted(reviews_qs, key=lambda r: r.overall_score, reverse=True)[:10]

    top_score = max(all_scores) if all_scores else 0.0
    awaiting_review_count = HackathonIdeaSubmission.objects.filter(status="under_review").count()

    categories_raw = HackathonIdeaSubmission.objects.values("category").annotate(count=Count("id")).order_by("-count")
    total_ideas = HackathonIdeaSubmission.objects.count() or 1
    categories = []
    colors = ["#003C78", "#0066CC", "#00A3FF", "#00D2FF", "#00E5FF"]
    for idx, c in enumerate(categories_raw):
        categories.append({
            "name": c["category"] or "Other",
            "count": c["count"],
            "pct": round((c["count"] / total_ideas) * 100, 1),
            "color": colors[idx % len(colors)]
        })

    announcements = Announcement.objects.all()[:4]

    context = _base_context(
        request,
        active_tab="judging",
        selected_submission=selected_submission,
        leaderboard=leaderboard,
        active_judges=active_judges,
        ideas_reviewed=ideas_reviewed,
        avg_score=avg_score,
        top_score=top_score,
        awaiting_review_count=awaiting_review_count,
        categories=categories,
        announcements=announcements,
        filters={"q": q, "category": category_filter},
    )
    return render(request, "dashboard/command_judging.html", context)


@role_required(ROLE_SUPER_ADMIN, ROLE_COMMUNICATION_MANAGER, perm="pages.send_email_campaign")
def dashboard_command_communication(request):
    prefill = request.session.pop("email_composer_prefill", None)
    if request.method == "POST":
        title, subject, message = request.POST.get("title", "").strip(), request.POST.get("subject", "").strip(), request.POST.get("message", "").strip()
        mode, audience, ordering = request.POST.get("recipient_mode", "audience"), request.POST.get("audience", "community_announcements"), request.POST.get("ordering", "oldest")
        if mode == "everyone": audience = "community_announcements"
        if not title or not subject or not message:
            messages.error(request, "Title, subject, and message are required.")
            return redirect("pages:dashboard_command_communication")
        if request.POST.get("action") == "test":
            email = request.POST.get("test_email", "").strip().lower()
            if not email:
                messages.error(request, "Provide a test recipient email.")
                return redirect("pages:dashboard_command_communication")
            msg_obj, _ = EmailService.queue_transactional(message_type="campaign_test", recipient_email=email, recipient_name="Test recipient", subject=subject, html=message, text=message, source_type="campaign_test", source_object_id=0, idempotency_key=f"campaign-test/{uuid4()}")
            EmailService.process_queue(limit=1)
            msg_obj.refresh_from_db()
            messages.success(request, "Test email sent." if msg_obj.status == "sent" else "Test email failed; check delivery history.")
            return redirect("pages:dashboard_command_communication")
        if mode in {"one", "selected"} and request.POST.getlist("selected_ids"):
            model = CommunityRegistration if request.POST.get("source", "community") == "community" else HackathonIdeaSubmission
            recipients = [type("Recipient", (), {"email": record.email.lower(), "name": record.full_name, "source_type": "community" if model is CommunityRegistration else "submission", "source_object_id": record.pk})() for record in model.objects.filter(pk__in=[value for value in request.POST.getlist("selected_ids") if value.isdigit()]).order_by("created_at")]
        elif mode == "one":
            recipients = []
        else:
            recipients = EmailService.recipients_for(audience, ordering)
        try:
            limit_value = request.POST.get("recipient_limit", "").strip()
            limit = len(recipients) if request.POST.get("send_all") == "1" or not limit_value else int(limit_value)
            campaign = EmailService.create_campaign(creator=request.user, title=title, subject=subject, body_html=message, body_text=message, audience_type=audience, recipients=recipients, recipient_limit=limit, ordering=ordering)
        except (TypeError, ValueError):
            messages.error(request, "Recipient quantity must be between 1 and eligible audience count.")
            return redirect("pages:dashboard_command_communication")
        Announcement.objects.create(title=title, message=message, target=audience)
        log_admin_activity(request.user, f"Queued email campaign '{title}' for {campaign.recipients.count()} recipients.", icon_type="announcement")
        messages.success(request, f"Campaign queued for {campaign.recipients.count()} recipient(s).")
        return redirect("pages:dashboard_command_communication")

    announcements = Announcement.objects.all()
    activity_logs = ActivityLog.objects.all()[:15]
    campaigns = EmailCampaign.objects.prefetch_related("recipients").all()[:8]
    email_counts = {"sent": EmailMessage.objects.filter(status="sent").count() + EmailCampaignRecipient.objects.filter(status="sent").count(), "delivered": EmailMessage.objects.filter(status="delivered").count() + EmailCampaignRecipient.objects.filter(status="delivered").count(), "failed": EmailMessage.objects.filter(status="failed").count() + EmailCampaignRecipient.objects.filter(status="failed").count()}
    usage = {}
    for label, start in (("today", timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)), ("week", timezone.now()-timedelta(days=7)), ("month", timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0))):
        messages_qs = EmailMessage.objects.filter(created_at__gte=start)
        recipients_qs = EmailCampaignRecipient.objects.filter(created_at__gte=start)
        usage[label] = {"attempted": messages_qs.count()+recipients_qs.count(), "sent": messages_qs.filter(status="sent").count()+recipients_qs.filter(status="sent").count(), "delivered": messages_qs.filter(status="delivered").count()+recipients_qs.filter(status="delivered").count(), "failed": messages_qs.filter(status__in=("failed","bounced","complained")).count()+recipients_qs.filter(status__in=("failed","bounced","complained")).count(), "campaigns": EmailCampaign.objects.filter(created_at__gte=start).count()}
    segment_counts = {segment: len(EmailService.recipients_for(segment)) for segment in ("community_all", "community_announcements", "hackathon_interested", "pending_invitation", "invited", "submitters", "under_review", "shortlisted", "finalists", "winners", "rejected")}

    context = _base_context(
        request,
        active_tab="communication",
        announcements=announcements,
        activity_logs=activity_logs,
        campaigns=campaigns,
        email_counts=email_counts,
        provider_configured=(settings.EMAIL_PROVIDER == "console" or bool(settings.RESEND_API_KEY)),
        provider_name=settings.EMAIL_PROVIDER,
        prefill=prefill,
        segment_counts=segment_counts,
        usage=usage,
    )
    return render(request, "dashboard/command_communication.html", context)


@require_POST
@role_required(ROLE_SUPER_ADMIN, ROLE_COMMUNICATION_MANAGER, perm="pages.send_email_campaign")
def dashboard_email_composer_prefill(request):
    source = request.POST.get("source")
    ids = [int(value) for value in request.POST.getlist("selected_ids") if value.isdigit()]
    if source not in {"community", "hackathon"} or not ids:
        messages.error(request, "Select at least one valid recipient.")
        return redirect(request.META.get("HTTP_REFERER", "pages:dashboard_command_communication"))
    model = CommunityRegistration if source == "community" else HackathonIdeaSubmission
    valid_ids = list(model.objects.filter(pk__in=ids).values_list("pk", flat=True))
    request.session["email_composer_prefill"] = {"source": source, "ids": valid_ids, "mode": "one" if len(valid_ids) == 1 else "selected"}
    return redirect("pages:dashboard_command_communication")


@require_POST
@role_required(ROLE_SUPER_ADMIN, ROLE_COMMUNICATION_MANAGER, perm="pages.send_email_campaign")
def dashboard_email_recipient_preview(request):
    mode, source, ordering = request.POST.get("recipient_mode", request.POST.get("mode", "audience")), request.POST.get("source", "community"), request.POST.get("ordering", "oldest")
    if mode in {"one", "selected"}:
        model = CommunityRegistration if source == "community" else HackathonIdeaSubmission
        records = model.objects.filter(pk__in=[value for value in request.POST.getlist("selected_ids") if value.isdigit()]).order_by("created_at")
        suppressed = set(EmailSuppression.objects.values_list("email", flat=True))
        recipients, seen = [], set()
        for record in records:
            email = record.email.lower()
            if email not in suppressed and email not in seen:
                recipients.append({"email": email, "name": record.full_name, "source": source, "id": record.pk}); seen.add(email)
    else:
        audience = "community_announcements" if mode == "everyone" else request.POST.get("audience", "community_announcements")
        recipients = [{"email": item.email, "name": item.name, "source": item.source_type, "id": item.source_object_id} for item in EmailService.recipients_for(audience, ordering)]
    eligible_count = len(recipients)
    quantity = request.POST.get("recipient_limit", "").strip()
    if quantity:
        try: quantity = int(quantity)
        except ValueError: return JsonResponse({"success": False, "message": "Quantity must be a whole number."}, status=400)
        if quantity < 1 or quantity > eligible_count: return JsonResponse({"success": False, "message": "Quantity must be between 1 and eligible recipient count."}, status=400)
        recipients = recipients[:quantity]
    return JsonResponse({"success": True, "eligible": eligible_count, "selected": len(recipients), "ordering": ordering, "recipients": recipients[:20]})


@role_required(ROLE_SUPER_ADMIN, ROLE_COMMUNICATION_MANAGER, perm="pages.send_email_campaign")
def dashboard_email_recipient_search(request):
    query = request.GET.get("q", "").strip()
    if len(query) < 2:
        return JsonResponse({"success": True, "results": []})
    community = CommunityRegistration.objects.filter(Q(full_name__icontains=query) | Q(email__icontains=query)).values("id", "full_name", "email")[:10]
    submissions = HackathonIdeaSubmission.objects.filter(Q(full_name__icontains=query) | Q(email__icontains=query) | Q(team_name__icontains=query) | Q(submission_id__icontains=query)).values("id", "full_name", "email", "team_name", "submission_id")[:10]
    results = ([{"id": row["id"], "source": "community", "name": row["full_name"], "email": row["email"], "label": "Community Member"} for row in community] + [{"id": row["id"], "source": "hackathon", "name": row["team_name"] or row["full_name"], "email": row["email"], "label": f"Hackathon · {row['submission_id']}"} for row in submissions])[:20]
    return JsonResponse({"success": True, "results": results})


@role_required(ROLE_SUPER_ADMIN, ROLE_COMMUNICATION_MANAGER, perm="pages.send_email_campaign")
def dashboard_campaign_detail(request, pk):
    from django.core.paginator import Paginator
    campaign = get_object_or_404(EmailCampaign.objects.prefetch_related("recipients"), pk=pk)
    counts = campaign.counts()
    return render(request, "dashboard/campaign_detail.html", _base_context(request, active_tab="communication", campaign=campaign, counts=counts, page_obj=Paginator(campaign.recipients.all(), 30).get_page(request.GET.get("page"))))


@require_POST
@role_required(ROLE_SUPER_ADMIN, ROLE_COMMUNICATION_MANAGER, perm="pages.manage_email_campaign")
def dashboard_campaign_retry(request, pk, recipient_pk=None):
    campaign = get_object_or_404(EmailCampaign, pk=pk)
    queryset = campaign.recipients.filter(status="failed")
    if recipient_pk:
        queryset = queryset.filter(pk=recipient_pk)
    retryable = queryset.exclude(recipient_email__in=EmailSuppression.objects.values_list("email", flat=True))
    count = retryable.update(status="queued", failed_at=None, failure_reason="", queued_at=timezone.now())
    log_admin_activity(request.user, f"Queued {count} failed email retry attempt(s) for campaign '{campaign.title}'.", icon_type="announcement")
    messages.success(request, f"Queued {count} eligible retry attempt(s).")
    return redirect("pages:dashboard_campaign_detail", pk=campaign.pk)


@role_required(ROLE_SUPER_ADMIN, ROLE_EVENT_MANAGER)
def dashboard_command_analytics(request):
    from django.db.models import Count
    total_community = CommunityRegistration.objects.count()
    total_ideas = HackathonIdeaSubmission.objects.count()
    under_review_count = HackathonIdeaSubmission.objects.filter(status="under_review").count()
    shortlisted_count = HackathonIdeaSubmission.objects.filter(status="shortlisted").count()
    finalists_count = HackathonIdeaSubmission.objects.filter(status="finalist").count()
    winners_count = HackathonIdeaSubmission.objects.filter(status="winner").count()
    
    # Regional reach
    regions_raw = CommunityRegistration.objects.values("location").annotate(count=Count("id")).order_by("-count")[:5]
    regions = []
    colors = ["#003C78", "#0066CC", "#00A3FF", "#00D2FF", "#00E5FF"]
    for idx, r in enumerate(regions_raw):
        regions.append({
            "name": r["location"] or "Unknown",
            "count": r["count"],
            "pct": round((r["count"] / max(total_community, 1)) * 100, 1),
            "color": colors[idx % len(colors)]
        })

    # Categories
    categories_raw = HackathonIdeaSubmission.objects.values("category").annotate(count=Count("id")).order_by("-count")[:5]
    categories = []
    for idx, c in enumerate(categories_raw):
        categories.append({
            "name": c["category"] or "Other",
            "count": c["count"],
            "pct": round((c["count"] / max(total_ideas, 1)) * 100, 1),
            "color": colors[idx % len(colors)]
        })

    # Top Ideas directly calculated from real judging scores
    top_ideas = HackathonIdeaSubmission.objects.exclude(score=0.0).order_by("-score")[:5]
    teams_and_ideas = HackathonIdeaSubmission.objects.all()[:20]

    context = _base_context(
        request,
        active_tab="analytics",
        total_community=total_community,
        total_ideas=total_ideas,
        under_review_count=under_review_count,
        shortlisted_count=shortlisted_count,
        finalists_count=finalists_count,
        winners_count=winners_count,
        regions=regions,
        categories=categories,
        top_ideas=top_ideas,
        teams_and_ideas=teams_and_ideas,
    )
    return render(request, "dashboard/command_analytics.html", context)


@role_required(ROLE_SUPER_ADMIN, ROLE_EVENT_MANAGER, ROLE_JUDGE_REVIEWER, ROLE_COMMUNICATION_MANAGER)
def dashboard_command_settings(request):
    if request.method == "POST":
        messages.info(request, "No changes were saved. System workspace settings are managed via code configuration.")
        return redirect("pages:dashboard_command_settings")
    user_role = get_user_role(request.user)
    from django.contrib.auth.models import User
    
    admin_users = []
    if user_role == ROLE_SUPER_ADMIN:
        for u in User.objects.filter(is_staff=True).select_related("admin_profile").order_by("date_joined"):
            get_or_create_admin_profile(u)
            admin_users.append(u)

    roles_matrix = [
        {"role": ROLE_SUPER_ADMIN, "desc": "Full system management & RBAC administration", "access": "Overview, Community, Hackathon, Judging, Communication, Analytics, Settings, RBAC"},
        {"role": ROLE_EVENT_MANAGER, "desc": "Event operations, community & hackathon pipeline management", "access": "Overview, Community, Hackathon, Judging, Analytics"},
        {"role": ROLE_JUDGE_REVIEWER, "desc": "Submission evaluation & score scoring", "access": "Overview, Hackathon (Review), Judging"},
        {"role": ROLE_COMMUNICATION_MANAGER, "desc": "Audience management & email campaigns", "access": "Overview, Community, Hackathon, Communication"},
    ]

    context = _base_context(
        request,
        active_tab="settings",
        provider_name=settings.EMAIL_PROVIDER,
        provider_configured=(settings.EMAIL_PROVIDER == "console" or bool(settings.RESEND_API_KEY)),
        admin_users=admin_users,
        roles_matrix=roles_matrix,
        all_roles=ALL_ROLES,
    )
    return render(request, "dashboard/command_settings.html", context)


@require_POST
@role_required(ROLE_SUPER_ADMIN)
def dashboard_command_rbac_create_admin(request):
    from django.contrib.auth.models import User
    username = request.POST.get("username", "").strip()
    email = request.POST.get("email", "").strip().lower()
    full_name = request.POST.get("full_name", "").strip()
    password = request.POST.get("password", "").strip()
    role_name = request.POST.get("role_name", "").strip()

    if not username or not email or not password or role_name not in ALL_ROLES:
        messages.error(request, "All fields (Username, Email, Password, Role) are required.")
        return redirect("pages:dashboard_command_settings")

    if User.objects.filter(username=username).exists():
        messages.error(request, f"Username '{username}' is already taken.")
        return redirect("pages:dashboard_command_settings")

    first_name, _, last_name = full_name.partition(" ")
    user = User.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        is_staff=True,
        is_active=True
    )
    profile = assign_user_role(user, role_name)
    log_admin_activity(request.user, f"Created admin account {profile.admin_id} ({full_name or username}) assigned to role '{role_name}'", icon_type="user")

    messages.success(request, f"Admin account {profile.admin_id} ({user.username}) created successfully as {role_name}.")
    return redirect("pages:dashboard_command_settings")


@require_POST
@role_required(ROLE_SUPER_ADMIN)
def dashboard_command_rbac_update_role(request, pk):
    from django.contrib.auth.models import User
    target_user = get_object_or_404(User, pk=pk)
    new_role = request.POST.get("role_name", "").strip()

    if new_role not in ALL_ROLES:
        messages.error(request, "Invalid role selected.")
        return redirect("pages:dashboard_command_settings")

    current_super_admins = User.objects.filter(is_staff=True, is_active=True, groups__name=ROLE_SUPER_ADMIN).count()
    target_profile = get_or_create_admin_profile(target_user)
    if target_profile.role_name == ROLE_SUPER_ADMIN and new_role != ROLE_SUPER_ADMIN and current_super_admins <= 1:
        messages.error(request, "Cannot demote the final active Super Admin account.")
        return redirect("pages:dashboard_command_settings")

    assign_user_role(target_user, new_role)
    log_admin_activity(request.user, f"Updated role for {target_profile.admin_id} ({target_user.username}) to '{new_role}'", icon_type="role")
    messages.success(request, f"Role for {target_profile.admin_id} updated to {new_role}.")
    return redirect("pages:dashboard_command_settings")


@require_POST
@role_required(ROLE_SUPER_ADMIN)
def dashboard_command_rbac_toggle_status(request, pk):
    from django.contrib.auth.models import User
    target_user = get_object_or_404(User, pk=pk)
    target_profile = get_or_create_admin_profile(target_user)

    if target_user.is_active:
        current_super_admins = User.objects.filter(is_staff=True, is_active=True, groups__name=ROLE_SUPER_ADMIN).count()
        if target_profile.role_name == ROLE_SUPER_ADMIN and current_super_admins <= 1:
            messages.error(request, "Cannot deactivate the final active Super Admin account.")
            return redirect("pages:dashboard_command_settings")
        target_user.is_active = False
        target_user.save(update_fields=["is_active"])
        log_admin_activity(request.user, f"Deactivated admin account {target_profile.admin_id} ({target_user.username})", icon_type="status")
        messages.success(request, f"Admin account {target_profile.admin_id} has been deactivated.")
    else:
        target_user.is_active = True
        target_user.save(update_fields=["is_active"])
        log_admin_activity(request.user, f"Activated admin account {target_profile.admin_id} ({target_user.username})", icon_type="status")
        messages.success(request, f"Admin account {target_profile.admin_id} has been activated.")

    return redirect("pages:dashboard_command_settings")


@require_POST
@role_required(ROLE_SUPER_ADMIN, ROLE_EVENT_MANAGER)
def dashboard_command_send_invite(request, pk):
    reg = get_object_or_404(CommunityRegistration, pk=pk)
    if not reg.hackathon_interest:
        messages.error(request, "This member has not opted in to the hackathon.")
        return redirect(f"/dashboard/command/community/?member_id={reg.pk}")
    inv, created = HackathonInvitation.objects.get_or_create(
        email=reg.email,
        defaults={"full_name": reg.full_name, "is_active": True}
    )
    reg.status = "approved"
    reg.save()

    base_url = settings.SITE_URL or request.build_absolute_uri("/").rstrip("/")
    inv_url = f"{base_url}/hackathon/submit/{inv.token}/"
    log_admin_activity(request.user, f"Generated hackathon invitation for {reg.full_name} ({reg.email})", icon_type="invite")

    if created:
        _queue_transactional("hackathon_invitation", message_type="hackathon_invitation", recipient_email=reg.email, recipient_name=reg.full_name, subject="You are invited to the DigiNorth Hackathon", source_type="invitation", source_object_id=inv.pk, idempotency_key=f"hackathon-invitation/{inv.pk}", context={"full_name": reg.full_name, "invitation_url": inv_url})

    messages.success(request, f"Invitation generated for {reg.full_name}! Direct link: {inv_url}")
    return redirect(f"/dashboard/command/community/?member_id={reg.pk}")


@require_POST
@role_required(ROLE_SUPER_ADMIN, ROLE_EVENT_MANAGER)
def dashboard_command_update_submission_status(request, pk):
    submission = get_object_or_404(HackathonIdeaSubmission, pk=pk)
    new_status = request.POST.get("status")
    assigned_judge = request.POST.get("assigned_judge")
    admin_notes = request.POST.get("admin_notes")

    previous_status = submission.status
    if new_status in dict(HackathonIdeaSubmission.STATUS_CHOICES):
        submission.status = new_status
    if assigned_judge is not None:
        submission.assigned_judge = assigned_judge
    if admin_notes is not None:
        submission.admin_notes = admin_notes
    submission.save()

    if submission.status != previous_status and submission.status in {"under_review", "shortlisted", "finalist", "winner", "rejected"}:
        _queue_transactional("status_update", message_type=f"submission_status_{submission.status}", recipient_email=submission.email, recipient_name=submission.full_name, subject="Update on your DigiNorth Hackathon submission", source_type="submission", source_object_id=submission.pk, idempotency_key=f"submission-status/{submission.pk}/{submission.status}", context={"full_name": submission.full_name, "idea_title": submission.idea_title, "status": submission.get_status_display()})

    log_admin_activity(request.user, f"Updated submission '{submission.idea_title}' status to '{submission.get_status_display()}'", icon_type="shortlist" if new_status in ["shortlisted", "winner"] else "submission")

    messages.success(request, f"Submission status for '{submission.idea_title}' updated to {submission.get_status_display()}.")
    return redirect(f"/dashboard/command/hackathon/?sub_id={submission.pk}")


@require_POST
@role_required(ROLE_SUPER_ADMIN, ROLE_EVENT_MANAGER, ROLE_JUDGE_REVIEWER)
def dashboard_command_add_review(request, pk):
    submission = get_object_or_404(HackathonIdeaSubmission, pk=pk)
    
    score_inn = int(request.POST.get("score_innovation", 5))
    score_tech = int(request.POST.get("score_technical", 5))
    score_imp = int(request.POST.get("score_impact", 5))
    score_des = int(request.POST.get("score_design", 5))
    score_pres = int(request.POST.get("score_presentation", 5))
    comments = request.POST.get("comments", "")

    profile = get_or_create_admin_profile(request.user)
    judge_name = f"{profile.admin_id} — {request.user.get_full_name() or request.user.username}" if profile else (request.user.get_full_name() or "Admin Judge")

    review = HackathonReview.objects.create(
        submission=submission,
        judge_name=judge_name,
        score_innovation=score_inn,
        score_technical=score_tech,
        score_impact=score_imp,
        score_design=score_des,
        score_presentation=score_pres,
        comments=comments
    )

    log_admin_activity(request.user, f"Scored '{submission.idea_title}' ({review.overall_score}/100 pts)", icon_type="score")

    messages.success(request, f"Review saved! Overall score: {review.overall_score}/100 points.")
    return redirect(f"/dashboard/command/judging/?sub_id={submission.pk}")


@role_required(ROLE_SUPER_ADMIN, ROLE_EVENT_MANAGER, ROLE_COMMUNICATION_MANAGER)
def dashboard_command_export_csv(request, export_type):
    response = HttpResponse(content_type="text/csv")

    if export_type == "community":
        response["Content-Disposition"] = 'attachment; filename="diginorth_community_members.csv"'
        writer = csv.writer(response)
        writer.writerow(["Full Name", "Email", "Location", "Tech Areas", "Hackathon Status", "Date Registered"])
        submissions_by_email = {s.email.lower(): s for s in HackathonIdeaSubmission.objects.all()}
        for m in CommunityRegistration.objects.all():
            h_sub = submissions_by_email.get(m.email.lower())
            h_status = h_sub.get_status_display() if h_sub else "Not Registered"
            writer.writerow([m.full_name, m.email, m.location, m.tech_areas, h_status, m.created_at.strftime("%Y-%m-%d %H:%M")])

    elif export_type == "hackathon":
        response["Content-Disposition"] = 'attachment; filename="diginorth_hackathon_submissions.csv"'
        writer = csv.writer(response)
        writer.writerow(["Submission ID", "Idea Title", "Full Name", "Email", "Team Name", "Category", "Status", "Score", "Date Submitted"])
        for s in HackathonIdeaSubmission.objects.all():
            writer.writerow([s.submission_id, s.idea_title, s.full_name, s.email, s.team_name, s.category, s.get_status_display(), s.score, s.created_at.strftime("%Y-%m-%d %H:%M")])

    else:
        response["Content-Disposition"] = 'attachment; filename="diginorth_leaderboard.csv"'
        writer = csv.writer(response)
        writer.writerow(["Rank", "Submission ID", "Idea Title", "Team Name", "Category", "Score", "Status"])
        for idx, s in enumerate(HackathonIdeaSubmission.objects.order_by("-score"), start=1):
            writer.writerow([idx, s.submission_id, s.idea_title, s.team_name, s.category, s.score, s.get_status_display()])

    return response
