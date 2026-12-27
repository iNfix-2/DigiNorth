from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from pages.models import Event, Programme, ProjectUpdate

from .forms import HubLoginForm
from .models import DailyClockIn


def _hub_timezone():
    return ZoneInfo(getattr(settings, "HUB_TIME_ZONE", "Africa/Lagos"))


def _hub_local_now():
    return timezone.now().astimezone(_hub_timezone())


def _member_identity(user):
    full_name = user.get_full_name().strip()
    member_name = full_name or user.get_username() or user.email or "Member"
    first_name = user.first_name.strip() or member_name.split()[0]
    parts = [part for part in member_name.split() if part]
    initials = "".join(part[0].upper() for part in parts[:2]) or "DN"
    return member_name, first_name, initials


def _greeting_for(hour):
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


def hub_login(request):
    """Dedicated Member Hub login; staff/admin login remains separate."""
    if request.user.is_authenticated:
        return redirect("hub:home")

    next_url = request.POST.get("next") or request.GET.get("next") or ""
    form = HubLoginForm(request=request, data=request.POST or None)

    if request.method == "POST" and form.is_valid():
        login(request, form.get_user())
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect("hub:home")

    return render(
        request,
        "hub/login.html",
        {
            "form": form,
            "next": next_url,
        },
    )


@login_required(login_url="hub:login")
def home(request):
    local_now = _hub_local_now()
    now = timezone.now()
    today = local_now.date()
    member_name, first_name, member_initials = _member_identity(request.user)

    clock_in = DailyClockIn.objects.filter(user=request.user, date=today).first()
    clocked_in_local = (
        clock_in.clocked_in_at.astimezone(_hub_timezone()) if clock_in else None
    )

    current_update = (
        ProjectUpdate.objects.filter(
            author=request.user,
            status="published",
            published_at__lte=now,
            project__isnull=False,
        )
        .select_related("project", "programme", "cohort", "milestone")
        .first()
    )
    current_project = current_update.project if current_update else None

    next_event = (
        Event.objects.filter(
            is_published=True,
            status="published",
            start_date__gte=today,
        )
        .order_by("start_date", "title")
        .first()
    )

    feed_updates = (
        ProjectUpdate.objects.filter(status="published", published_at__lte=now)
        .select_related("project", "programme", "cohort", "milestone", "author")
        .order_by("-published_at", "-created_at")[:8]
    )

    active_space = current_update.programme if current_update and current_update.programme else (
        Programme.objects.filter(
            is_published=True,
            status__in=("active", "open"),
        )
        .order_by("programme_type", "name")
        .first()
    )

    User = get_user_model()
    suggested_people = list(
        User.objects.filter(is_active=True)
        .exclude(pk=request.user.pk)
        .order_by("-last_login", "first_name", "username")[:3]
    )

    return render(
        request,
        "hub/home.html",
        {
            "member_name": member_name,
            "first_name": first_name,
            "member_initials": member_initials,
            "greeting": _greeting_for(local_now.hour),
            "today_label": local_now.strftime("%A, %d %B"),
            "clock_in": clock_in,
            "clock_in_time": clocked_in_local.strftime("%H:%M") if clocked_in_local else "",
            "current_update": current_update,
            "current_project": current_project,
            "next_event": next_event,
            "active_space": active_space,
            "suggested_people": suggested_people,
            "feed_updates": feed_updates,
        },
    )


@login_required(login_url="hub:login")
@require_POST
def clock_in(request):
    local_now = _hub_local_now()
    today = local_now.date()
    now = timezone.now()

    try:
        with transaction.atomic():
            record, created = DailyClockIn.objects.get_or_create(
                user=request.user,
                date=today,
                defaults={"clocked_in_at": now, "source": "web"},
            )
    except IntegrityError:
        # The unique constraint is authoritative if two requests race.
        record = DailyClockIn.objects.get(user=request.user, date=today)
        created = False

    local_clock = record.clocked_in_at.astimezone(_hub_timezone())

    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse(
            {
                "ok": True,
                "created": created,
                "time": local_clock.strftime("%H:%M"),
                "date": local_clock.strftime("%A, %d %B"),
            }
        )

    return redirect("hub:home")


@login_required(login_url="hub:login")
@require_POST
def hub_logout(request):
    logout(request)
    return redirect("hub:login")
