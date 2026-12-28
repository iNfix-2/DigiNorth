from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.urls import reverse
from config.people.registration_report import registration_counts
from config.people.intake import owner_intake
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from config.accounts.models import Role
from config.accounts.access import authorised_workspaces
from config.accounts.models import Scope
from config.people.models import Capability
from .layout import workspace_context
from config.guide.journey import checklist, greeting, progress_for

from .live import overview, step
from .member_home import home
from config.behaviour.features import remembering

PERIODS = (("7", "Last 7 days"), ("30", "Last 30 days"), ("90", "Last 90 days"))


@never_cache
@login_required
@require_safe
@remembering
def dashboard(request):
    shared = workspace_context(request)
    intake = owner_intake(request.user)
    if shared is None:
        if intake:
            return redirect("intake-checklist")
        return render(request, "accounts/no_workspace.html", status=403)
    workspace = shared["workspace"]
    role = workspace.role
    name = request.user.first_name.strip() or shared["name"]
    period = request.GET.get("period", "30")
    if period not in dict(PERIODS):
        period = "30"
    registration_workspace = None
    if role == Role.MANAGEMENT:
        registration_workspace = authorised_workspaces(request.user).filter(
            role=Role.MANAGEMENT, scope=Scope.ECOSYSTEM, identity__development_only=False,
            people_grants__capability=Capability.REVIEW,
        ).first()
    data = overview(workspace, period, applications=bool(registration_workspace and registration_workspace.pk == workspace.pk))
    member_home = None
    if role == Role.MEMBER:
        # Approved members get one real action. An unfinished application form is offered lower down, never first.
        member_home = home(workspace, data.get("onboarding"))
        data["next_step"] = member_home["action"]
    elif intake and not intake.application_id:
        data["next_step"] = step("Finish your application", "Your answers so far are saved.", reverse("intake-checklist"), "Continue application")
    journey = checklist(workspace, progress_for(workspace.identity), data.get("onboarding"))
    return render(request, f"dashboards/{role}.html", {
        **shared, **data, "home": member_home, "period": period, "periods": PERIODS, "applicant_intake":intake,
        "today": timezone.localdate(),
        "registration_workspace": registration_workspace,
        "registration_counts": registration_counts() if registration_workspace else None,
        "heading": greeting(request.user.first_name.strip()), "journey": journey,
        "intro": "Review the latest activity in your workspace.",
    })
