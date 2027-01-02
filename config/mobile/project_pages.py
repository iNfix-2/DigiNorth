"""Projects in the phone app, the website's way (app capabilities project_start and team_space).

The catalogue's tabs and tiles, Start a project, and a project's own page with the team space (to-dos, team updates,
inviting a member, links), built by the same functions as the website (engage/projects.py, engage/teams.py,
engage/recommend.py) so the two say and do the same. Builds that don't declare them keep the earlier project list.
"""
from django.contrib.messages import constants, get_messages
from django.http import Http404

from config.behaviour.features import app_can, feature
from config.engage import projects, recommend, teams
from config.engage.templatetags.member_shell import since

from .api import Problem, check


def said(request, fallback=""):
    """How the website's code said it went: an error becomes the app's error, anything else its message."""
    words = list(get_messages(request))
    for message in words:
        if message.level >= constants.ERROR:
            raise Problem(422, str(message))
    return next((str(message) for message in words), fallback)


def full_name(workspace):
    return projects.name_of(workspace) if workspace else ""


def first_name(workspace):
    return (workspace.identity.user.first_name or "").strip() if workspace else ""


# ---- The catalogue ----------------------------------------------------------------------------------------------------

def catalogue(request, ws):
    """The website's tabs (All projects, For you, My teams, Saved), its tiles, and the projects this member leads."""
    cards, mine, waiting = projects.project_cards(ws)
    rows = projects.catalogue_rows(ws, cards, request.GET.get("tab", "all"))
    return {
        "tabs": [[key, label, count] for key, label, _on, count in rows["tabs"]],
        "tab": rows["tab"],
        "tiles": [
            {
                "id": tile["project"].pk,
                "title": tile["project"].title,
                "blurb": tile["blurb"],
                "tags": tile["tags"],
                "good": tile["good"],
                "minutes": tile["minutes"],
                "saved": tile["saved"],
                "reason": tile["reason"],
                "cover": tile["project"].pk % projects.COVERS + 1,
            }
            for tile in rows["tiles"]
        ],
        "empty": rows["empty"],
        "lead": [
            {"id": item["project"].pk, "title": item["project"].title, "waiting": len(item["waiting"]), "open": bool(item["opening"])}
            for item in mine
        ],
        "waiting": waiting,
        "canStart": feature("project_start"),
        "roles": list(teams.ROLES),
    }


# ---- Start a project --------------------------------------------------------------------------------------------------

def start(request, ws):
    """The website's Start a project: a name, one or two sentences, who they need, a link."""
    check(app_can("project_start"), "Update the app to start a project here.", 404)
    check(feature("project_start"), "Starting a project here is switched off for now. Tell the DigiNorth team about your idea instead.", 403)
    form = teams.StartForm(request.POST)
    project = teams.start(ws, form) if form.is_valid() else None
    if project is None:
        errors = form.errors.get("__all__") or next(iter(form.errors.values()), ["Check the details."])
        raise Problem(422, str(errors[0]), fields={key: [str(e) for e in value] for key, value in form.errors.items()})
    return {"id": project.pk, "message": teams.STARTED}


# ---- A project's page ----------------------------------------------------------------------------------------------------

def about_line(view):
    """The website's sentence under Join the team: who leads, who they're looking for, who answers newcomers."""
    project, opening, contact = view["project"], view["opening"], view["contact"]
    line = f"{full_name(project.lead) or 'The lead'} leads this project."
    if opening and opening.looking_for:
        line += f" Looking for: {opening.looking_for}"
    if contact and contact.pk != project.lead_id:
        line += f" {full_name(contact)} replies to newcomers" + (" while the lead is away" if view["away"] else "") + "."
    return line


def first_card(view):
    answer, question, opening, project = view["answer"], view["question"], view["opening"], view["project"]
    if answer:
        text = " · ".join(part for part in (answer.choice, answer.text[:160]) if part)
        return {"kind": "answer", "title": "Your contribution", "prompt": answer.question.prompt, "text": text,
                "label": "See what happened", "route": f"question:{answer.question_id}"}
    if question:
        return {"kind": "question", "title": "A first task for you", "text": question.prompt, "minutes": question.minutes,
                "label": "Try this task", "route": f"question:{question.pk}"}
    if opening and opening.first_task:
        return {"kind": "task", "title": "A first task for someone new", "text": opening.first_task}
    return {"kind": "about", "title": "About this project", "text": project.objectives}


def latest_card(view):
    latest, change, project = view["latest"], view["change"], view["project"]
    if latest:
        return {"kind": "post", "author": full_name(latest.author), "lead": latest.author_id == project.lead_id,
                "when": since(latest.created), "body": latest.body[:400], "label": "Discuss this project",
                "route": f"thread:{latest.pk}"}
    if change:
        return {"kind": "change", "body": change.summary, "label": "See the update", "route": f"question:{change.question_id}"}
    return None


def space_data(ws, view):
    space, project = view["space"], view["project"]
    if space is None:
        return None
    return {
        "held": space["held"],
        "mine": space["mine"],
        "lead": space["lead"],
        "open": space["open"],
        "todos": [
            {
                "id": row.pk,
                "title": row.title,
                "done": bool(row.done),
                "note": (f"Done by {first_name(row.done_by) or 'the team'}, {row.done.day} {row.done:%b}" if row.done
                         else full_name(row.owner) if row.owner else "Anyone can pick this up"),
                "canRemove": space["mine"] and ws.pk in (row.created_by_id, project.lead_id),
            }
            for row in space["todos"]
        ],
        "posts": [
            {"id": post.pk, "author": full_name(post.author), "date": f"{post.created.day} {post.created:%b}",
             "body": post.body[:220] + ("…" if len(post.body) > 220 else "")}
            for post in space["posts"]
        ],
        "team": [{"id": person.pk, "name": full_name(person), "me": person.pk == ws.pk} for person in space["team"]],
        "invitees": [{"id": person.pk, "name": full_name(person)} for person in space["invitees"]],
        "invited": [full_name(row.member) for row in space["invited"]],
        "links": {"repository": project.repository, "demo": project.demo_url, "canEdit": project.lead_id == ws.pk},
    }


def page(ws, pk):
    check(app_can("team_space"), "Update the app to open this project here.", 404)
    view = projects.project_view(ws, pk)
    project, request_row = view["project"], view["join_request"]
    studio = getattr(project, "studio", None)
    manage = view["manage"]
    return {
        "id": project.pk,
        "title": project.title,
        "intro": view["intro"],
        "objectives": project.objectives,
        "cover": project.pk % projects.COVERS + 1,
        "roles": view["roles"] or [project.stage.name],
        "kind": studio.kind if studio else "",
        "studio": bool(studio) and view["state"] == "team",
        "state": view["state"],
        "first": first_card(view),
        "latest": latest_card(view),
        "about": about_line(view),
        "contact": first_name(view["contact"]) or "the lead",
        "team": [full_name(person) for person in view["team"]][:4],
        "sent": f"{request_row.created.day} {request_row.created:%b}" if request_row else "",
        "invitedBy": full_name(request_row.invited_by) if request_row and request_row.invited_by_id else "",
        "inviteNote": request_row.message if request_row and request_row.invited_by_id else "",
        "waitingCheck": view["waiting_check"] and view["state"] == "lead",
        "following": view["following"],
        "saved": view["saved"],
        "reason": view["reason"],
        "space": space_data(ws, view),
        "requests": [{"id": row.pk, "name": full_name(row.member), "message": row.message} for row in manage["waiting"]]
        if manage else [],
    }


# ---- Doing things ---------------------------------------------------------------------------------------------------------

def team(request, ws, pk):
    """The team space's actions, through the website's own code (engage.teams.team_action)."""
    check(app_can("team_space"), "Update the app to do this here.", 404)
    project = projects.visible_project(ws, pk)
    teams.team_action(request, ws, project)
    return {"id": pk, "message": said(request)}


def choose(ws, pk, op):
    """Save for later, or Not for me, as the website's bookmark and suggestion buttons."""
    project = projects.scoped_projects(ws).filter(pk=pk).first()
    if project is None:
        raise Http404
    return {"id": pk, "message": recommend.choose_for(ws, project, op)}
