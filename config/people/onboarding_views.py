from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from config.accounts.access import available_roles
from config.accounts.models import Role, RoleAssignment
from config.operations.templatetags.ui import said
from config.operations.wording import plain_form

from .access import assignments, require, visible_members
from .forms import CompletionForm, RequirementConfigForm
from .models import Capability, Membership, Profile, Requirement, RequirementCompletion
from .onboarding import STATUSES, filter_status, is_available
from .rows import member_row
from .selectors import member_progress, progress_records
from .services import record
from .views import people_view


@people_view
@require_safe
def monitor(request, context):
    workspace = context["workspace"]
    if workspace.role not in (Role.MANAGEMENT, Role.AMBASSADOR):
        raise PermissionDenied
    scope = request.GET.get("scope", workspace.scope)
    status = request.GET.get("status", "")
    records = progress_records(visible_members(workspace)).annotate(has_photo=Exists(Profile.objects.filter(
        identity_id=OuterRef("identity_id"), photo__isnull=False,
    ))).order_by("identity__user__last_name", "pk")
    requirements = list(Requirement.objects.filter(scope=workspace.scope, role=Role.MEMBER))
    records = filter_status(records, requirements, scope, status) if scope == workspace.scope else records.none()
    page = Paginator(records, 15).get_page(request.GET.get("page"))
    page.object_list = [(member, member_progress(member, scope, requirements)) for member in page]
    rows = [member_row(member, progress["state"], member.has_photo, progress, [
        ("list-todo", f"Next: {progress['upcoming']['title']}" if progress["upcoming"] else ""),
        ("clock", progress["upcoming"]["label"] if progress["upcoming"] else said(progress["updated"], "Last update") if progress["updated"] else ""),
    ]) for member, progress in page]
    query = request.GET.copy()
    query.pop("page", None)
    return render(request, "people/onboarding_monitor.html", {
        **context, "heading": "Member onboarding", "page": page, "rows": rows,
        "intro": "See how far each member has got and what they are waiting for.",
        "status": status, "statuses": STATUSES[1:] if requirements else STATUSES,
        "query": query.urlencode(),
        "can_configure": workspace.role == Role.MANAGEMENT and workspace.people_grants.filter(capability=Capability.MEMBERS).exists(),
    })


@people_view
@require_http_methods(["GET", "POST"])
def configure(request, context, pk=None):
    workspace = context["workspace"]
    require(workspace, Role.MANAGEMENT, Capability.MEMBERS)
    scoped = Requirement.objects.filter(scope=workspace.scope, role=Role.MEMBER)
    if request.method == "GET" and pk is None:
        return render(request, "people/onboarding_config.html", {
            **context, "heading": "Onboarding steps", "requirements": scoped,
            "intro": "What every new member is asked to do, in order.",
            "rows": [{"title": item.title, "url": reverse("people:onboarding_edit", args=[item.pk]), "progress": None,
                      "icon": "circle-check" if item.required else "circle", "description": item.description,
                      "facts": [("", "Required" if item.required else "Optional"), ("user-round", item.get_method_display() if item.method else "Completes by itself")],
                      "status": "" if is_available(item) else "Not open yet"} for item in scoped],
        })
    with transaction.atomic():
        if request.method == "POST":
            workspace = get_object_or_404(RoleAssignment.objects.select_for_update(), pk=workspace.pk, active=True,
                                         identity__user__is_active=True)
            require(workspace, Role.MANAGEMENT, Capability.MEMBERS)
        if request.method == "POST":
            scoped = scoped.select_for_update()
        item = get_object_or_404(scoped, pk=pk) if pk else Requirement(scope=workspace.scope)
        source, old_method, old_material = item.source, item.method, item.material
        previous = {"source": source, "method": old_method, "required": item.required, "version": item.version}
        form = RequirementConfigForm(request.POST if request.method == "POST" else None, instance=item)
        if request.method == "POST" and form.is_valid():
            if not pk and scoped.filter(source=item.source).exists():
                form.add_error("source", "This requirement already exists in your operational area.")
            else:
                if pk and (item.method, item.material) != (old_method, old_material):
                    item.version += 1
                try:
                    with transaction.atomic():
                        item.save()
                except IntegrityError:
                    form.add_error(None, "The requirement could not be saved. Reload the list and try again.")
                else:
                    record(workspace, "onboarding_config", item.pk, previous=previous if pk else None,
                           current={"source": item.source, "method": item.method, "required": item.required,
                                    "version": item.version})
                    messages.success(request, "Onboarding requirement saved.")
                    return redirect("people:onboarding_config")
    return render(request, "people/form.html", {
        **context, "heading": "Edit this step" if pk else "Add a step", "form": plain_form(form), "fields": form.visible_fields(),
        "button": "Save step", "back": reverse("people:onboarding_config"), "back_label": "Back to onboarding steps",
    })


@people_view
@require_POST
@transaction.atomic
def complete(request, context, member_pk, requirement_pk):
    workspace = get_object_or_404(RoleAssignment.objects.select_for_update(), pk=context["workspace"].pk,
                                 active=True, identity__user__is_active=True)
    member = get_object_or_404(visible_members(workspace), pk=member_pk)
    Membership.objects.select_for_update().get(pk=member.pk)
    if not available_roles().filter(pk=workspace.pk).exists():
        raise PermissionDenied
    if workspace.role == Role.MANAGEMENT:
        require(workspace, Role.MANAGEMENT, Capability.MEMBERS)
    elif workspace.role == Role.AMBASSADOR:
        get_object_or_404(assignments(workspace).select_related(None).select_for_update(), member=member)
    item = get_object_or_404(Requirement.objects.select_for_update(), pk=requirement_pk,
                             scope=member.scope, role=Role.MEMBER)
    if (item.source not in (Requirement.Source.GUIDELINES, Requirement.Source.ORIENTATION)
            or item.method != workspace.role or not is_available(item)):
        raise PermissionDenied
    target = reverse("people:index") if workspace.role == Role.MEMBER else reverse("people:member", args=[member.pk])
    form = CompletionForm(request.POST)
    if not form.is_valid() or form.cleaned_data["version"] != item.version:
        messages.error(request, "The requirement changed. Review the current information and try again.")
        return redirect(target)
    completion, created = RequirementCompletion.objects.get_or_create(
        member=member, requirement=item, defaults={"actor": workspace, "version": item.version},
    )
    if not created and completion.version != item.version:
        completion.actor = workspace
        completion.version = item.version
        completion.completed_at = timezone.now()
        completion.save(update_fields=["actor", "version", "completed_at"])
    elif not created:
        return redirect(target)
    record(workspace, "onboarding_completed", member.pk, current={"requirement": item.pk, "version": item.version})
    messages.success(request, "Onboarding activity completed.")
    return redirect(target)
