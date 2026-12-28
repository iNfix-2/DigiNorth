"""Projects together (Easy start): any member can start a project in a minute, and a team can work on it together.

- Start a project: a name, one or two sentences, who you need (taps), a link. The team space works straight away. It
  shows in Projects for others to find only after the DigiNorth team has taken a quick look (Opening.waiting_check), so
  nothing unsuitable, such as forex, is listed for everyone.
- Work together on the project page: a short to-do list (who's on what, what's done), team updates (project posts in
  Community, with their replies), inviting a member by name (they say yes or no), and the project's links.
Switches: project_start and team_space (behaviour.features).
"""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from config.accounts.models import Role, RoleAssignment
from config.dashboard.layout import workspace_context
from config.operations import models as m
from config.operations import services as s

from .community import tell
from .models import JoinRequest, Opening, Post, ProjectTodo

ROLES = ("Coding", "Design", "Electronics", "Research", "Writing", "Data", "Testing", "Business and outreach")
STARTS_PER_DAY = 3
OPEN_TODOS = 30


def feature_on(key):
    from config.behaviour.features import feature
    return feature(key)


def name_of(workspace):
    return (workspace.identity.user.get_full_name() or workspace.identity.email) if workspace else ""


def on_team(workspace, project):
    return workspace.pk in (project.lead_id, project.mentor_id) or project.roster.filter(participant=workspace, ended=None).exists()


def leads(workspace, project):
    from .projects import can_decide
    return can_decide(workspace, project)


def member_context(request):
    context = workspace_context(request)
    if context is None or context["workspace"].role != Role.MEMBER:
        raise PermissionDenied
    return context


# ---- Start a project -----------------------------------------------------------------------------------------------

class StartForm(forms.Form):
    title = forms.CharField(label="Project name", max_length=160, widget=forms.TextInput(attrs={"placeholder": "For example, Smart irrigation for small farms"}))
    about = forms.CharField(label="What's it about?", max_length=1000, help_text="One or two sentences: the problem, and what you'd like to build or find out.",
                            widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Farmers near us water by guess. We want a cheap sensor that says when the soil is dry."}))
    roles = forms.MultipleChoiceField(label="Who would you like on the team?", required=False, choices=[(r, r) for r in ROLES],
                                      widget=forms.CheckboxSelectMultiple, help_text="Tap any. You can change this later.")
    looking_for = forms.CharField(label="Anything else about who you need", required=False, max_length=300,
                                  widget=forms.TextInput(attrs={"placeholder": "For example, someone who has used Arduino"}))
    link = forms.URLField(label="A link", required=False, max_length=500, assume_scheme="https",
                          help_text="GitHub, Google Drive, a website… Leave it empty if you don't have one yet.")


def first_stage(workspace):
    stages = m.ProjectStage.objects.filter(scope=workspace.scope, demo=workspace.identity.development_only)
    return stages.filter(completed=False, incubation=False).order_by("position", "pk").first() or stages.order_by("position", "pk").first()


STARTED = ("Your project is ready. Add a first to-do or invite someone. It shows in Projects for everyone once the "
           "DigiNorth team has taken a quick look, usually soon.")


def start(workspace, form):
    """Start a project from a valid StartForm: the member leads it, its team space works at once, it waits for the
    DigiNorth team's quick look before it's listed, and the team is told. Returns the project, or None with the reason
    on the form. Used by the website and the phone app."""
    today = timezone.now() - timezone.timedelta(hours=24)
    stage = first_stage(workspace)
    if m.Project.objects.filter(created_by=workspace, created__gte=today).count() >= STARTS_PER_DAY:
        form.add_error(None, "You've started a few projects today. Please wait a day before starting another.")
        return None
    if stage is None:
        form.add_error(None, "Projects aren't set up for your part of DigiNorth yet. Please tell the DigiNorth team.")
        return None
    data = form.cleaned_data
    with transaction.atomic():
        project = m.Project.objects.create(scope=workspace.scope, demo=workspace.identity.development_only, created_by=workspace,
                                           title=data["title"].strip(), objectives=data["about"].strip(), stage=stage,
                                           lead=workspace, repository=data["link"] or "")
        Opening.objects.create(project=project, looking_for=data["looking_for"].strip(), roles="\n".join(data["roles"]),
                               opened_by=workspace, closed=timezone.now(), waiting_check=True)
        s.audit(workspace, "project-started", project.pk, {}, {"title": project.title, "roles": data["roles"]})
    from config.behaviour.record import once
    once("project_started", workspace, "project", project.pk, key=f"project_started:{project.pk}")
    from config.learning.services import staff
    for person in staff():
        tell(person, f"engage:project-check:{project.pk}", f"New project to look at: {project.title}"[:160],
             f"{name_of(workspace)} started it. {project.objectives}"[:600], reverse("new-projects"), target=project.pk)
    return project


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def start_project(request):
    context = member_context(request)
    workspace = context["workspace"]
    if not feature_on("project_start"):
        messages.info(request, "Starting a project here is switched off for now. Tell the DigiNorth team about your idea instead.")
        return redirect("open-projects")
    form = StartForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        project = start(workspace, form)
        if project:
            messages.success(request, STARTED)
            return redirect("project-page", pk=project.pk)
    return render(request, "member/pages/project_new.html", {
        **context, "heading": "Start a project", "active_nav": "Projects", "operations_page": True,
        "intro": "It takes about a minute. You can change everything later.", "form": form,
    })


# ---- Working together on the project page --------------------------------------------------------------------------

def invitees(project):
    """Members who could be invited: same part of DigiNorth, active, not already on the team or asked."""
    taken = {project.lead_id, project.mentor_id} | set(project.roster.filter(ended=None).values_list("participant_id", flat=True)) \
        | set(project.join_requests.filter(decided=None).values_list("member_id", flat=True))
    rows = (RoleAssignment.objects.filter(role=Role.MEMBER, scope=project.scope, active=True, identity__development_only=project.demo,
                                          identity__user__is_active=True).exclude(pk__in=taken - {None})
            .select_related("identity__user").order_by("identity__user__first_name", "identity__user__last_name"))
    return list(rows)


def team_space(workspace, project, team):
    """What the project page shows for working together, or None when switched off."""
    if not feature_on("team_space"):
        return None
    mine = on_team(workspace, project)
    todos = list(project.todos.select_related("owner__identity__user", "done_by__identity__user").order_by("done", "created", "pk")[:OPEN_TODOS + 10])
    posts = list(Post.objects.filter(project=project, hidden=None).select_related("author__identity__user").defer("image")
                 .order_by("-created", "-pk")[:5])
    lead = leads(workspace, project)
    invited = list(project.join_requests.filter(decided=None, invited_by__isnull=False).select_related("member__identity__user")) if lead else []
    from .projects import held
    return {"held": held(project), "mine": mine, "lead": lead, "todos": todos, "open": sum(1 for row in todos if not row.done),
            "posts": posts, "team": team, "invitees": invitees(project) if lead else [], "invited": invited,
            "waiting": Opening.objects.filter(project=project, waiting_check=True).exists()}


@never_cache
@login_required
@require_POST
def team_act(request, pk):
    from .projects import visible_project
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    return team_action(request, context["workspace"], visible_project(context["workspace"], pk))


def team_action(request, workspace, project):
    """One thing done in the team space (request.POST op): a to-do, an invitation or its answer, the links. Says how it
    went in a message and returns where the website goes next. Used by the website and the phone app."""
    back = reverse("project-page", args=[project.pk])
    op = request.POST.get("op", "")
    if not feature_on("team_space"):
        raise PermissionDenied
    if op == "invite-answer":
        return answer_invite(request, workspace, project, back)
    if not on_team(workspace, project):
        raise PermissionDenied
    if op == "todo-add":
        title = " ".join(request.POST.get("title", "").split())[:200]
        if not title:
            messages.error(request, "Write what needs doing first.")
            return redirect(back + "#todos")
        if project.todos.filter(done=None).count() >= OPEN_TODOS:
            messages.error(request, "That's a long list. Tick a few things off first.")
            return redirect(back + "#todos")
        owner = None
        if request.POST.get("owner"):
            owner = next((person for person in team_of(project) if str(person.pk) == request.POST["owner"]), None)
        todo = ProjectTodo.objects.create(project=project, title=title, owner=owner, created_by=workspace)
        if owner and owner.pk != workspace.pk:
            tell(owner, f"engage:todo:{todo.pk}", f"{name_of(workspace)} put you down for: {title}"[:160],
                 f"On {project.title}. Tick it off on the project page when it's done.", back + "#todos", target=project.pk)
        messages.success(request, "Added to the team's list.")
        return redirect(back + "#todos")
    if op in ("todo-done", "todo-undo", "todo-delete"):
        todo = get_object_or_404(ProjectTodo, project=project, pk=request.POST.get("todo"))
        if op == "todo-delete":
            if workspace.pk not in (todo.created_by_id, project.lead_id):
                raise PermissionDenied
            todo.delete()
            messages.success(request, "Removed from the list.")
        elif op == "todo-done":
            todo.done, todo.done_by = timezone.now(), workspace
            todo.save(update_fields=["done", "done_by"])
            messages.success(request, "Done. Nice work.")
        else:
            todo.done, todo.done_by = None, None
            todo.save(update_fields=["done", "done_by"])
        return redirect(back + "#todos")
    if op == "invite":
        return invite(request, workspace, project, back)
    if op == "links":
        if workspace.pk != project.lead_id:
            raise PermissionDenied
        field = forms.URLField(required=False, max_length=500, assume_scheme="https")
        try:
            repository, demo = field.clean(request.POST.get("repository", "")), field.clean(request.POST.get("demo_url", ""))
        except forms.ValidationError:
            messages.error(request, "Check the links: each should be a web address.")
            return redirect(back + "#links")
        before = {"repository": project.repository, "demo_url": project.demo_url}
        project.repository, project.demo_url = repository or "", demo or ""
        project.save(update_fields=["repository", "demo_url"])
        s.audit(workspace, "project-links", project.pk, before, {"repository": project.repository, "demo_url": project.demo_url})
        messages.success(request, "Links saved.")
        return redirect(back + "#links")
    raise PermissionDenied


def team_of(project):
    people = [project.lead] + [row.participant for row in project.roster.filter(ended=None).select_related("participant__identity__user")]
    if project.mentor_id:
        people.append(project.mentor)
    seen, unique = set(), []
    for person in people:
        if person.pk not in seen:
            seen.add(person.pk)
            unique.append(person)
    return unique


def invite(request, workspace, project, back):
    if not leads(workspace, project):
        raise PermissionDenied
    person = next((row for row in invitees(project) if str(row.pk) == request.POST.get("member")), None)
    if person is None:
        messages.error(request, "Choose someone from the list.")
        return redirect(back + "#team")
    note = request.POST.get("message", "").strip()[:600]
    with transaction.atomic():
        row = JoinRequest.objects.select_for_update().filter(project=project, member=person).first()
        if row is None:
            try:
                row = JoinRequest.objects.create(project=project, member=person, invited_by=workspace, message=note)
            except IntegrityError:
                messages.info(request, f"{name_of(person)} has already been asked.")
                return redirect(back + "#team")
        else:   # they were turned down or said no before: this is a fresh invitation
            row.invited_by, row.message, row.decided, row.decided_by, row.accepted = workspace, note, None, None, None
            row.save(update_fields=["invited_by", "message", "decided", "decided_by", "accepted"])
    tell(person, f"engage:project-invite:{row.pk}:{int(timezone.now().timestamp())}", f"{name_of(workspace)} invited you to join {project.title}"[:160],
         note or "Open the project to see what it's about, then say yes or no.", reverse("project-page", args=[project.pk]), target=project.pk)
    messages.success(request, f"Invitation sent. {name_of(person)} can say yes or no from the project page.")
    return redirect(back + "#team")


def answer_invite(request, workspace, project, back):
    with transaction.atomic():
        row = get_object_or_404(JoinRequest.objects.select_for_update(), project=project, member=workspace, decided=None, invited_by__isnull=False)
        yes = request.POST.get("answer") == "yes"
        row.decided, row.decided_by, row.accepted = timezone.now(), workspace, yes
        row.save(update_fields=["decided", "decided_by", "accepted"])
        if yes:
            m.ProjectMember.objects.get_or_create(project=project, participant=workspace, ended=None, defaults={"responsibility": "Team member"})
        s.audit(workspace, "project-invite-" + ("accepted" if yes else "declined"), project.pk, {}, {"invited_by": row.invited_by_id})
    if row.invited_by:
        tell(row.invited_by, f"engage:project-invite-answer:{row.pk}:{int(row.decided.timestamp())}",
             (f"{name_of(workspace)} joined {project.title}" if yes else f"{name_of(workspace)} can't join {project.title} right now")[:160],
             "Say hello and agree a first thing to do." if yes else "No reason needed. You can invite someone else.", back + "#team", target=project.pk)
    messages.success(request, f"You're on the {project.title} team." if yes else "Thanks for letting them know.")
    return redirect(back)


# ---- The DigiNorth team's quick look ---------------------------------------------------------------------------------

@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def new_projects(request):
    from .views import manager
    context = manager(request)
    workspace = context["workspace"]
    if request.method == "POST":
        opening = get_object_or_404(Opening.objects.select_related("project__lead"), pk=request.POST.get("opening"), waiting_check=True)
        project = opening.project
        if request.POST.get("op") == "list":
            opening.waiting_check, opening.closed, opening.opened = False, None, timezone.now()
            opening.save(update_fields=["waiting_check", "closed", "opened"])
            s.audit(workspace, "project-listed", project.pk, {}, {})
            tell(project.lead, f"engage:project-listed:{project.pk}", f"{project.title} is now in Projects"[:160],
                 "Members can find it and ask to join. Keep your to-do list and updates going so they can see what's happening.",
                 reverse("project-page", args=[project.pk]), target=project.pk)
            messages.success(request, f"{project.title} is listed. {name_of(project.lead)} has been told.")
        elif request.POST.get("op") == "hold":
            note = request.POST.get("note", "").strip()[:600]
            if not note:
                messages.error(request, "Say why in a sentence: the lead reads it.")
                return redirect("new-projects")
            opening.waiting_check = False
            opening.save(update_fields=["waiting_check"])
            s.audit(workspace, "project-not-listed", project.pk, {}, {}, reason=note)
            tell(project.lead, f"engage:project-held:{project.pk}", f"{project.title} isn't listed in Projects"[:160], note,
                 reverse("project-page", args=[project.pk]), target=project.pk)
            messages.success(request, f"{project.title} stays off the list. {name_of(project.lead)} has your note.")
        return redirect("new-projects")
    rows = list(Opening.objects.filter(waiting_check=True, project__demo=False).select_related("project__lead__identity__user")
                .order_by("project__created"))
    return render(request, "engage/new_projects.html", {
        **context, "heading": "New projects to look at", "active_nav": "Insights", "operations_page": True,
        "intro": "Projects members started. Listing one shows it in Projects for everyone; the team's own space works either way.",
        "rows": [(row, row.roles.splitlines()) for row in rows],
    })


def waiting_count():
    return Opening.objects.filter(waiting_check=True, project__demo=False).count()
