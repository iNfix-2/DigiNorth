"""Projects that are looking for people: members ask to join, and the project lead or management says yes or no."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from config.accounts.models import Role
from config.dashboard.layout import workspace_context
from config.operations import models as m
from config.operations import policies as p
from config.operations import services as s

from .models import JoinRequest, Opening, Post
from .teams import team_space


def scoped_projects(workspace):
    return m.Project.objects.filter(scope=workspace.scope, demo=workspace.identity.development_only)


def can_decide(workspace, project):
    """The lead, the backup the lead named, or management can say yes or no to a request."""
    backup = Opening.objects.filter(project=project).values_list("backup_id", flat=True).first()
    return project.lead_id == workspace.pk or (backup and backup == workspace.pk) or p.can_manage(workspace, "innovation")


def contacts(project):
    """People who may be named as the contact or backup for a project: its lead, mentor, team and the DigiNorth team."""
    ids = {project.lead_id, project.mentor_id} | set(project.roster.filter(ended=None).values_list("participant_id", flat=True))
    from .points import people
    team = people(project.lead).filter(Q(pk__in=ids - {None}) | Q(role=Role.MANAGEMENT)).select_related("identity__user")
    return list(team.order_by("role", "identity__user__first_name"))


def contact_for(opening, project, recent=None):
    """Who answers newcomers now: the named contact, or the backup when the lead hasn't been around for two weeks.

    recent is contact_visits() for a list of openings, so the list asks the database once."""
    from .questions import active_recently
    first = (opening.responder if opening and opening.responder_id else None) or project.lead
    if active_recently(first, recent=recent) or not (opening and opening.backup_id):
        return first, False
    return opening.backup, True


def contact_visits(openings, now=None):
    """recent_visitors() for everyone who might answer these openings: the named contacts and the leads."""
    from .questions import recent_visitors
    people = [(opening.responder if opening.responder_id else None) or opening.project.lead for opening in openings]
    return recent_visitors(people, now)


def team_sizes(project_ids):
    """How many people are on each team now, not counting the lead, in one query."""
    rows = (m.ProjectMember.objects.filter(project_id__in=set(project_ids), ended=None).order_by()
            .values("project_id").annotate(people=Count("pk")).values_list("project_id", "people"))
    return dict(rows)


def managed(workspace):
    projects = scoped_projects(workspace)
    if not p.can_manage(workspace, "innovation"):
        projects = projects.filter(lead=workspace)
    return projects.select_related("stage", "lead__identity__user").order_by("title")


def name_of(workspace):
    return workspace.identity.user.get_full_name() or workspace.identity.email


def held(project):
    """Waiting for the DigiNorth team's look, or the team chose not to list it (Easy start: member-started projects)."""
    from config.people.models import AuditEvent
    return Opening.objects.filter(project=project, waiting_check=True).exists() or \
        AuditEvent.objects.filter(action="project-not-listed", target=project.pk).exists()


def lines_of(text):
    return [line.strip(" -•*\t") for line in (text or "").splitlines() if line.strip(" -•*\t")][:8]


def latest_updates(project_ids):
    """The newest visible update for each project, from the community feed."""
    found = {}
    for post in (Post.objects.filter(project_id__in=project_ids, hidden=None).select_related("author__identity__user")
                 .defer("image").order_by("-created")):
        found.setdefault(post.project_id, post)
    return found


def needs(request, project=None):
    found = {"looking_for": request.POST.get("looking_for", "").strip()[:300],
             "roles": "\n".join(lines_of(request.POST.get("roles", "")))[:600],
             "first_task": request.POST.get("first_task", "").strip()[:600]}
    if project is not None:
        allowed = {row.pk: row for row in contacts(project)}
        for key in ("responder", "backup"):
            value = request.POST.get(key, "")
            found[key] = allowed.get(int(value)) if value.isdigit() else None
        capacity = request.POST.get("capacity", "").strip()
        found["capacity"] = int(capacity) if capacity.isdigit() and 0 < int(capacity) <= 200 else None
    return found


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def open_projects(request):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    if request.method == "POST":
        return act(request, workspace)
    cards, mine, waiting_total = project_cards(workspace)
    if workspace.role == Role.MEMBER:
        return catalogue(request, context, workspace, cards, mine, waiting_total)
    return render(request, "engage/open_projects.html", {
        **context, "heading": "Projects to join", "active_nav": "Projects" if workspace.role == Role.MEMBER else p.MODULES["innovation"], "operations_page": True,
        "intro": "Projects whose teams are looking for people. Ask to join one that fits your skills and interests.",
        "cards": cards, "mine": mine, "waiting_total": waiting_total, "is_member": workspace.role == Role.MEMBER,
        "suggested": __import__("config.engage.recommend", fromlist=["recommend"]).recommend(workspace) if workspace.role == Role.MEMBER else [],
    })


def project_cards(workspace):
    """Every project on Projects to join with this person's state (lead, team, asked, open, full…), and the projects they
    manage with the requests waiting. Used by the website and the phone app."""
    openings = (Opening.objects.filter(closed=None, project__in=scoped_projects(workspace))
                .select_related("project__stage", "project__lead__identity__user", "responder__identity__user", "backup__identity__user")
                .order_by("-opened"))
    teams = set(m.ProjectMember.objects.filter(participant=workspace, ended=None).values_list("project_id", flat=True))
    asked = {row.project_id: row for row in workspace.join_requests.all()}
    cards = []
    openings = list(openings)
    from .dashboard_links import project_extras
    questions, changes, following = project_extras(workspace)
    # Projects with an open question are listed too, even when the team isn't taking new members.
    listed = {opening.project_id for opening in openings}
    for project_id in questions:
        if project_id not in listed:
            project = scoped_projects(workspace).select_related("stage", "lead__identity__user").filter(pk=project_id).first()
            if project:
                openings.append(Opening(project=project, opened_by=project.lead, closed=timezone.now()))
                listed.add(project_id)
    updates = latest_updates([opening.project_id for opening in openings])
    sizes = team_sizes([opening.project_id for opening in openings])
    recent = contact_visits(openings)
    for opening in openings:
        project = opening.project
        if project.lead_id == workspace.pk or project.mentor_id == workspace.pk:
            state = "lead"
        elif workspace.role == Role.MANAGEMENT:
            state = "manage"
        elif project.pk in teams:
            state = "team"
        elif project.pk in asked:
            request_row = asked[project.pk]
            state = "asked" if request_row.accepted is None else ("team" if request_row.accepted else "declined")
        else:
            state = "open"
        team = sizes.get(project.pk, 0) + 1
        if state == "open" and opening.closed:
            state = "watch"           # an open question, but the team isn't taking members
        elif state == "open" and opening.capacity and team >= opening.capacity:
            state = "full"
        who, away = contact_for(opening if opening.pk else None, project, recent)
        cards.append({"opening": opening, "project": project, "state": state, "request": asked.get(project.pk),
                      "team": team, "roles": lines_of(opening.roles), "question": questions.get(project.pk),
                      "change": changes.get(project.pk), "following": project.pk in following, "contact": who, "away": away,
                      "latest": updates.get(project.pk), "can_post": state in ("lead", "team", "manage")})
    mine = []
    for project in managed(workspace):
        opening = Opening.objects.filter(project=project).first()
        waiting = list(project.join_requests.filter(decided=None, invited_by=None).select_related("member__identity__user").order_by("created"))
        mine.append({"project": project, "opening": opening if opening and not opening.closed else None, "waiting": waiting,
                     "last": opening, "contacts": contacts(project), "incomplete": bool(opening and not opening.closed and not (opening.roles and opening.first_task))})
    waiting_total = sum(len(item["waiting"]) for item in mine)
    return cards, mine, waiting_total


def act(request, workspace):
    op = request.POST.get("op", "")
    back = reverse("open-projects")
    target = request.POST.get("next", "")
    if target.startswith("/") and not target.startswith("//"):
        back = target
    if op == "ask":
        opening = get_object_or_404(Opening, closed=None, project__in=scoped_projects(workspace), project_id=request.POST.get("project"))
        project = opening.project
        if project.lead_id == workspace.pk or m.ProjectMember.objects.filter(project=project, participant=workspace, ended=None).exists():
            messages.info(request, f"You're already on the {project.title} team.")
            return redirect(back)
        if opening.capacity and project.roster.filter(ended=None).count() + 1 >= opening.capacity:
            messages.info(request, f"The {project.title} team is full for now. You can still try its question or follow its updates.")
            return redirect(back)
        try:
            with transaction.atomic():
                # A role is kept only when it's one the team listed (Brain Break's join page offers them).
                roles = [line.strip() for line in opening.roles.splitlines() if line.strip()]
                role = request.POST.get("role", "").strip()
                row = JoinRequest.objects.create(project=project, member=workspace, message=request.POST.get("message", "").strip()[:600],
                                                 role=role[:80] if role in roles else "")
        except IntegrityError:
            messages.info(request, f"You've already asked to join {project.title}.")
            return redirect(back)
        who, away = contact_for(opening, project)
        title = f"{name_of(workspace)} asked to join {project.title}"[:160]
        body = ((f"Role: {row.role}. " if row.role else "") + (row.message or "Open Projects to join to say yes or no."))[:2000]
        answer = reverse("project-page", args=[project.pk]) + "#requests"   # where the lead says yes, whichever page the member asked from
        s.inform(project.lead, "project", project.pk, f"join-request:{row.pk}", title, body=body, link=answer)
        if who.pk != project.lead_id:
            # The lead hasn't been around, or named someone else: the backup or contact gets it too, so nobody waits.
            s.inform(who, "project", project.pk, f"join-request:{row.pk}:contact", title, body=body, link=answer)
        messages.success(request, f"Request sent. {name_of(who)} will reply here, and you'll get a notice when they do."
                         + (" The lead is away, so their backup has it." if away else ""))
        return redirect(back)

    if op == "withdraw":
        row = get_object_or_404(JoinRequest, member=workspace, decided=None, project_id=request.POST.get("project"))
        title = row.project.title
        row.delete()
        messages.success(request, f"Request to join {title} withdrawn. You can ask again later.")
        return redirect(back)

    if op in ("open", "edit", "close"):
        project = get_object_or_404(managed(workspace), pk=request.POST.get("project"))
        if op in ("open", "edit"):
            wanted = needs(request, project)
            opening, created = Opening.objects.get_or_create(project=project, defaults={"opened_by": workspace, **wanted})
            if not created and op == "open" and opening.closed and not p.can_manage(workspace, "innovation") and held(project):
                messages.info(request, f"{project.title} is waiting for the DigiNorth team to take a quick look before it's listed."
                              if opening.waiting_check else f"The DigiNorth team asked to keep {project.title} off the list. Reply to "
                              "their note if you'd like to talk about it.")
                return redirect(back + "#manage")
            before = {} if created else {"looking_for": opening.looking_for, "roles": opening.roles, "first_task": opening.first_task,
                                         "responder": opening.responder_id, "backup": opening.backup_id, "capacity": opening.capacity}
            if not created:
                if opening.closed and op == "open":
                    opening.opened, opening.opened_by, opening.closed = timezone.now(), workspace, None
                for key, value in wanted.items():
                    setattr(opening, key, value)
                opening.save()
            recorded = {key: (value.pk if hasattr(value, "pk") else value) for key, value in wanted.items()}
            s.audit(workspace, "project-opened" if op == "open" else "project-needs-edited", project.pk, before, recorded)
            if op == "open":
                messages.success(request, f"{project.title} is open. Members can see it on Projects to join and ask to join.")
            else:
                messages.success(request, f"Saved. Members now see what {project.title} needs on Projects to join.")
        else:
            Opening.objects.filter(project=project, closed=None).update(closed=timezone.now())
            s.audit(workspace, "project-closed", project.pk)
            messages.success(request, f"{project.title} is closed to new requests. Requests already sent are still waiting for you.")
        return redirect(back + "#manage")

    if op in ("accept", "decline"):
        with transaction.atomic():
            row = get_object_or_404(JoinRequest.objects.select_for_update().select_related("project", "member__identity__user"),
                                    pk=request.POST.get("request"), decided=None, invited_by=None)
            project = row.project
            if project.scope != workspace.scope or not can_decide(workspace, project):
                raise PermissionDenied
            opening = Opening.objects.filter(project=project).first()
            if op == "accept" and opening and opening.capacity and project.roster.filter(ended=None).count() + 1 > opening.capacity:
                # Checked again now: the team may have filled up since the request was sent.
                messages.info(request, f"{project.title} is full, so {name_of(row.member)} can't join yet. Raise the team size "
                              "or decline the request.")
                return redirect(back + "#requests")
            row.decided, row.decided_by, row.accepted = timezone.now(), workspace, op == "accept"
            row.save(update_fields=["decided", "decided_by", "accepted"])
            s.audit(workspace, "project-join-" + ("accepted" if row.accepted else "declined"), project.pk, {}, {"member": row.member_id})
            if row.accepted:
                member, _ = m.ProjectMember.objects.get_or_create(project=project, participant=row.member, ended=None,
                                                                  defaults={"responsibility": row.role or "Team member"})
                who, _away = contact_for(opening, project)
                from config.brainbreak.team import on_accept
                first_task_url = on_accept(row, workspace, opening)  # switch team_first; "" when off
                first = (opening.first_task.strip() if opening else "") or "Say hello to the team and ask what to do first."
                s.inform(row.member, "project", project.pk, f"project-member:{member.pk}", f"You're on the {project.title} team"[:160],
                         body=f"{name_of(workspace)} said yes. Your contact is {name_of(who)}. Your first task: {first}"[:2000],
                         link=first_task_url or reverse("operations:detail", args=["project", project.pk]))
        if row.accepted:
            messages.success(request, f"{name_of(row.member)} is on the {project.title} team and has been told.")
        else:
            from .community import tell
            tell(row.member, f"engage:join-decision:{row.pk}", f"{project.title} can't take you on right now"[:160],
                 "You can still try a project question, follow its updates or ask another team.", back, target=project.pk)
            messages.success(request, f"Request from {name_of(row.member)} declined. They'll see it on Projects to join.")
        return redirect(back + "#requests")
    raise PermissionDenied


# ---- The member design: the catalogue with tabs, and one page per project --------------------------------------------

TABS = (("all", "All projects"), ("for-you", "For you"), ("teams", "My teams"), ("saved", "Saved"))
COVERS = 4


def cover_name(project):
    return f"{project.pk % COVERS + 1}.svg"   # the same cover as on Home


def first_line(text, limit=120):
    text = " ".join((text or "").split())
    end = text.find(". ")
    text = text[:end + 1] if 0 < end < limit else text
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def tile(project, card=None, saved=False, reason=""):
    roles = card["roles"] if card else []
    question = card["question"] if card else None
    state = card["state"] if card else "team"
    label = {"team": "Your team", "lead": "Your project", "asked": "Request pending"}.get(state)
    tags = [label] if label else (roles[:2] or [project.stage.name])
    return {"project": project, "cover_name": cover_name(project), "blurb": first_line(project.objectives), "tags": tags,
            "good": state in ("team", "lead"), "minutes": question.minutes if question else None, "saved": saved, "reason": reason}


def catalogue(request, context, workspace, cards, mine, waiting_total):
    return render(request, "member/pages/projects.html", {
        **context, "heading": "Projects", "active_nav": "Projects", "operations_page": True,
        "intro": "Find a team or try a starter task.", **catalogue_rows(workspace, cards, request.GET.get("tab", "all")),
        "mine": mine, "waiting_total": waiting_total,
        "can_start": __import__("config.behaviour.features", fromlist=["feature"]).feature("project_start"),
    })


def catalogue_rows(workspace, cards, tab):
    """One tab of the member catalogue: the tabs with their counts, the tiles and the words for an empty tab.
    Used by the website and the phone app."""
    from .models import Dismissal
    from .recommend import recommend
    tab = tab if tab in dict(TABS) else "all"
    saved = set(Dismissal.objects.filter(member=workspace, kind="saved").values_list("target", flat=True))
    by_project = {card["project"].pk: card for card in cards}
    teams = list(scoped_projects(workspace).filter(Q(lead=workspace) | Q(mentor=workspace) | Q(roster__participant=workspace, roster__ended=None))
                 .select_related("stage").distinct().order_by("title"))
    suggested = recommend(workspace, limit=12)
    reasons = {row["project"].pk: row["reason"] for row in suggested}
    if tab == "for-you":
        projects = [row["project"] for row in suggested]
    elif tab == "teams":
        projects = teams
    elif tab == "saved":
        projects = [card["project"] for card in cards if card["project"].pk in saved]
        missing = saved - {project.pk for project in projects}
        projects += list(scoped_projects(workspace).filter(pk__in=missing).select_related("stage").order_by("title"))
    else:
        projects = [card["project"] for card in cards]
        projects += [project for project in teams if project.pk not in by_project]
    tiles = [tile(project, by_project.get(project.pk), project.pk in saved, reasons.get(project.pk, "")) for project in projects]
    counts = {"for-you": len(suggested), "teams": len(teams), "saved": len(saved & ({c["project"].pk for c in cards} | {t.pk for t in teams})) or len(saved)}
    empty = {
        "all": "No project is looking for people right now. When one opens, it appears here and in your weekly email.",
        "for-you": "Nothing matches your interests yet. Add a few interests so we can suggest projects, or look through All projects.",
        "teams": "You're not on a project team yet. Open a project and ask to join, or start your own with Start a project.",
        "saved": "Nothing saved yet. Press the bookmark on a project to keep it here for later.",
    }[tab]
    return {"tabs": [(key, label, key == tab, counts.get(key)) for key, label in TABS], "tab": tab, "tiles": tiles, "empty": empty}


def visible_project(workspace, pk):
    """A project a member may open: it is looking for people, has a question for members, or they're on it."""
    from .dashboard_links import project_extras
    project = get_object_or_404(scoped_projects(workspace).select_related("stage", "lead__identity__user", "mentor__identity__user"), pk=pk)
    mine = workspace.pk in (project.lead_id, project.mentor_id) or project.roster.filter(participant=workspace, ended=None).exists()
    if mine or p.can_manage(workspace, "innovation") or Opening.objects.filter(project=project, waiting_check=False).exists() \
            or project.pk in project_extras(workspace)[0] or project.questions.filter(answers__member=workspace).exists() \
            or project.join_requests.filter(member=workspace, invited_by__isnull=False, decided=None).exists():
        return project
    raise Http404


@never_cache
@login_required
@require_http_methods(["GET"])
def project_page(request, pk):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    view = project_view(workspace, pk)
    return render(request, "member/pages/project.html", {
        **context, "heading": view["project"].title, "active_nav": "Projects", "operations_page": True, **view,
        "here": request.get_full_path(), **invite_context(request, workspace, view["project"], view["state"]),
    })


def project_view(workspace, pk):
    """What a project's page shows this person: their state, the first task, the latest update, the team, the team space
    and, for whoever answers requests, what is waiting. Used by the website and the phone app."""
    from .dashboard_links import project_extras
    from .models import Answer, Dismissal
    from .recommend import recommend
    project = visible_project(workspace, pk)
    opening = Opening.objects.filter(project=project).first()
    questions, changes, following = project_extras(workspace)
    question = questions.get(project.pk)
    answer = Answer.objects.filter(member=workspace, question__project=project).select_related("question").order_by("-updated").first()
    team = [row.participant for row in project.roster.filter(ended=None).select_related("participant__identity__user")]
    request_row = workspace.join_requests.filter(project=project).first()
    if workspace.pk in (project.lead_id, project.mentor_id):
        state = "lead"
    elif any(person.pk == workspace.pk for person in team):
        state = "team"
    elif request_row and request_row.invited_by_id and request_row.decided is None:
        state = "invited"
    elif request_row and not (request_row.invited_by_id and request_row.accepted is False):
        state = "asked" if request_row.accepted is None else ("team" if request_row.accepted else "declined")
    elif not opening or opening.closed:
        state = "watch"
    elif opening.capacity and len(team) + 1 >= opening.capacity:
        state = "full"
    else:
        state = "open"
    contact, away = contact_for(opening, project)
    reason = next((row["reason"] for row in recommend(workspace, limit=12) if row["project"].pk == project.pk), "")
    manage = None
    if can_decide(workspace, project):
        manage = {"waiting": list(project.join_requests.filter(decided=None, invited_by=None).select_related("member__identity__user").order_by("created")),
                  "questions": list(project.questions.exclude(status="closed").order_by("-opens")[:3]),
                  "contacts": contacts(project), "opening": opening if opening and not opening.closed else None, "last": opening}
        # A member-started project waiting for the team's look (or not listed): no Community updates, and only staff can open it.
        manage["held"] = held(project)
        manage["can_open"] = not manage["held"] or p.can_manage(workspace, "innovation")
    return {
        "intro": first_line(project.objectives, 160), "project": project, "opening": opening, "cover_name": cover_name(project),
        "roles": lines_of(opening.roles) if opening else [], "question": question, "answer": answer, "change": changes.get(project.pk),
        "latest": latest_updates([project.pk]).get(project.pk), "team": [project.lead] + [person for person in team if person.pk != project.lead_id],
        "state": state, "join_request": request_row, "contact": contact, "away": away, "following": project.pk in following,
        "saved": Dismissal.objects.filter(member=workspace, kind="saved", target=project.pk).exists(), "reason": reason,
        "manage": manage,
        "space": team_space(workspace, project, [project.lead] + [person for person in team if person.pk != project.lead_id]),
        "waiting_check": bool(opening and opening.waiting_check),
    }


def can_invite(workspace, project, state):
    """Switch invite_mate: people on the team may invite a coursemate once the project is listed for everyone."""
    from config.behaviour.features import for_web
    return for_web("invite_mate") and state in ("lead", "team") and not held(project)


def invite_context(request, workspace, project, state):
    from .models import ShareLink
    from .shares import invite_text
    if not can_invite(workspace, project, state):
        return {}
    link = ShareLink.objects.filter(created_by=workspace, slug__startswith=f"p{project.pk}-", closed=None).order_by("pk").first()
    return {"invite": {"text": invite_text(link, project) if link else "", "open": bool(link and request.GET.get("invite"))}}


@login_required
@require_POST
def invite(request, pk):
    """Make (or find) this member's invite link for the project, then show it with words they can change and share."""
    from .shares import member_invite
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    project = visible_project(workspace, pk)
    team = project.roster.filter(ended=None, participant=workspace).exists()
    state = "lead" if workspace.pk in (project.lead_id, project.mentor_id) else "team" if team else ""
    if not can_invite(workspace, project, state):
        raise PermissionDenied
    member_invite(workspace, project)
    return redirect(reverse("project-page", args=[project.pk]) + "?invite=1#invite")
