"""From a solved puzzle to real work: the member's actual Week 1 state, suggestions for their answers, and projects.

A puzzle can inform suggestions. It never counts as coursework, never says what a member can do and never publishes an
interest. Every suggestion goes into a box only when the member taps it, and it is theirs to change. Nothing here
creates an assignment, a draft or a request: those happen only when the member chooses them on the usual pages.
"""
import re

from django.db.models import Exists, OuterRef
from django.urls import reverse

from config.engage.drafts import first_unfinished, form_for, latest_feedback, progress, steps_of, written
from config.engage.models import Draft, JoinRequest, Opening
from config.operations import models as m

OFFERS = ("Design", "Coding", "Electronics", "Research", "Talking to people", "I'm still exploring")
EXPLORING = "I'm still exploring"

LEARN = {
    "Power and environment": ("I want to learn how to design a solar charging point.",
                              "I want to learn how solar panels and batteries store power.",
                              "I want to learn how to find out what people really need before building anything."),
    "School and learning": ("I want to learn how to build a simple app that helps students revise.",
                            "I want to learn how to ask students what they struggle with and take good notes.",
                            "I want to learn how to turn a timetable into something people can check on their phones."),
    "Health": ("I want to learn how health apps keep people's information safe.",
               "I want to learn how to design a reminder that people don't ignore.",
               "I want to learn how to find out what patients actually need."),
    "Farming and food": ("I want to learn how a cheap sensor can measure soil or temperature.",
                         "I want to learn how farmers decide when to water and sell.",
                         "I want to learn how to keep a simple record of harvests and prices."),
    "Transport": ("I want to learn how maps and routes work in an app.",
                  "I want to learn how to collect fares and times from people who travel.",
                  "I want to learn how to design a screen people can read in a hurry."),
    "Money and jobs": ("I want to learn how to make a simple sales record on a phone.",
                       "I want to learn how to find out what skills employers are asking for.",
                       "I want to learn how saving groups keep track of money fairly."),
}
GENERAL_LEARN = ("I want to learn how to turn a problem into a small first project.",
                 "I want to learn how to ask people about a problem and take good notes.",
                 "I want to learn how to sketch an idea so others understand it.")

# One practical action for this week, following the topic and what the member chose to offer.
ACTIONS = {
    "campus": {
        EXPLORING: "Ask two students where they charge their phones when the power is off.",
        "Talking to people": "Ask two students where they charge their phones when the power is off.",
        "Design": "Sketch a charging station for one spot on campus.",
        "Coding": "List the charging points on campus and when each one is free.",
        "Electronics": "Find out which parts a small solar phone charger needs.",
        "Research": "Find two places that solved phone charging during power cuts, and note how.",
    },
}
GENERAL_ACTIONS = {
    EXPLORING: "Ask two people who face this problem how they deal with it today.",
    "Talking to people": "Ask two people who face this problem how they deal with it today.",
    "Design": "Sketch one idea that could help. Paper is fine.",
    "Coding": "Write down what information an app for this would need to keep track of.",
    "Electronics": "Find out which parts a simple device for this would need.",
    "Research": "Find two places that have tried to solve this, and note what worked.",
}


def week1_task(workspace):
    """The member's Week 1 assignment, if they have one: a returned one first, then one they can write, then the rest."""
    tasks = [task for task in m.Task.objects.filter(assignee=workspace, demo=workspace.identity.development_only).order_by("due", "pk")
             if form_for(task) == "week1"]
    rank = {m.Task.Status.REVISION: 0, m.Task.Status.ASSIGNED: 1, m.Task.Status.PROGRESS: 1}
    return min(tasks, key=lambda task: rank.get(task.status, 2)) if tasks else None


def draft_url(task, step=None):
    url = reverse("work-draft", args=[task.pk])
    return url + (f"?step={step}" if step is not None else "")


def week1_action(workspace, game=None):
    """The one main action after a game, from the member's real assignment state (the brief's table)."""
    task = week1_task(workspace)
    topic = f"?game={game.id}" if game else ""
    if task is None:
        return {"state": "none", "title": "Explore an open project", "label": "Explore projects",
                "detail": "You don't have a Week 1 task yet. You can still see what teams are working on and ask to join one.",
                "url": reverse("brainbreak:projects") + topic}
    if m.Blocker.objects.filter(task=task, resolved__isnull=True).exists():
        blocker = m.Blocker.objects.filter(task=task, resolved__isnull=True).order_by("pk").first()
        return {"state": "blocked", "title": "Week 1 is waiting on something", "label": "See what's needed",
                "detail": (blocker.title or blocker.description)[:180] + " Your answers are saved.",
                "url": reverse("operations:detail", args=["task", task.pk])}
    if task.status == m.Task.Status.REVISION:
        review = latest_feedback(task)
        said = review.feedback.strip()[:180] if review and review.feedback.strip() else "Your reviewer asked for a change."
        return {"state": "revision", "title": "One change to make in Week 1", "label": "Read the feedback",
                "detail": said + " Everything else you wrote is saved.", "url": draft_url(task) + "#feedback"}
    if task.status in (m.Task.Status.SUBMITTED, m.Task.Status.REVIEW, m.Task.Status.APPROVED):
        team = m.ProjectMember.objects.filter(participant=workspace, ended=None).select_related("project").order_by("-joined").first()
        if team:
            return {"state": "team", "title": f"Continue with {team.project.title}", "label": "Open my team task",
                    "detail": "Your Week 1 is handed in. Your team's first task is waiting.",
                    "url": reverse("project-page", args=[team.project_id]) + "#team"}
        return {"state": "done", "title": "Find a team for your idea", "label": "Explore projects",
                "detail": "Your Week 1 is handed in. Here are teams that fit what you wrote.",
                "url": reverse("brainbreak:projects") + topic}
    if task.status not in (m.Task.Status.ASSIGNED, m.Task.Status.PROGRESS):
        return {"state": "closed", "title": "Explore an open project", "label": "Explore projects",
                "detail": "Week 1 is closed for now. You can still join a team.", "url": reverse("brainbreak:projects") + topic}
    draft = Draft.objects.filter(task=task, author=workspace).first()
    start = reverse("brainbreak:week1") + topic
    if draft is None or not any(written(draft.data or {}, key) for key in ("who", "why", "learn", "skill", "next")):
        detail = (f"For example: “{game.topic['problem']}” Pick it, change it or write your own. It stays private."
                  if game else "Write one sentence about a problem you've noticed. It stays private until you submit.")
        return {"state": "start", "title": "Start Week 1 with this problem" if game else "Start Week 1", "label": "Start Week 1",
                "detail": detail, "url": start + ("&" if topic else "?") + "step=0"}
    done, total = progress(draft)
    if done >= total:
        return {"state": "ready", "title": "Your Week 1 is ready to check", "label": "Review and submit",
                "detail": f"All {total} parts are written. Read it through, then submit it.",
                "url": reverse("work-draft-preview", args=[task.pk])}
    index = first_unfinished(draft)
    name = steps_of(draft)[index]["name"]
    return {"state": "resume", "title": "Carry on with Week 1", "label": f"Resume part {index + 1}",
            "detail": f"Part {index + 1}, {name}, is next. Everything you wrote is still there.",
            "url": start + ("&" if topic else "?") + f"step={index}"}


def learn_for(area):
    return LEARN.get(area, GENERAL_LEARN)


def action_for(game_id, offer):
    return ACTIONS.get(game_id, {}).get(offer) or GENERAL_ACTIONS.get(offer) or GENERAL_ACTIONS[EXPLORING]


def suggestions(draft, step, game):
    """Suggestions for one part of the Week 1 draft, from the game the member played. [] when there are none."""
    data = draft.data or {}
    if step["key"] == "problem":
        return [{"fill": "who", "text": game.topic["problem"], "area": game.topic["area"]}]
    if step["key"] == "bring":
        area = data.get("area") or game.topic["area"]
        return [{"fill": "learn", "text": text} for text in learn_for(area)]
    if step["key"] == "feedback":
        offer = data.get("offer") or (EXPLORING if data.get("exploring") else "")
        chosen = [action_for(game.id, offer)] if offer else []
        others = [action_for(game.id, other) for other in (EXPLORING, "Design", "Coding")]
        texts = list(dict.fromkeys(chosen + others))[:3]
        return [{"fill": "next", "text": text} for text in texts]
    return []


# ---- Projects --------------------------------------------------------------------------------------------------------

WORD = re.compile(r"[a-z]{4,}")
STOP = {"with", "that", "this", "their", "they", "from", "have", "want", "learn", "about", "would", "students", "people",
        "project", "team", "your", "what", "when", "will", "some", "more", "into", "help", "work", "make", "them"}


def words(text):
    return {word for word in WORD.findall((text or "").lower()) if word not in STOP}


def member_words(workspace):
    task = week1_task(workspace)
    draft = Draft.objects.filter(task=task, author=workspace).first() if task else None
    data = draft.data if draft else {}
    return words(" ".join(str(data.get(key) or "") for key in ("area", "who", "why", "learn", "skill", "offer", "next")))


def matches(workspace, game=None, limit=3):
    """Up to three open projects that fit the game's topic and what the member wrote, each with one sentence why.

    Only projects that are open to requests, not full, and that the member isn't already on. Management's own links
    from a game to a project come first."""
    from config.engage.projects import scoped_projects
    from .models import ProjectMatch
    on_team = m.ProjectMember.objects.filter(project=OuterRef("project"), participant=workspace, ended=None)
    openings = (Opening.objects.filter(closed=None, waiting_check=False, project__in=scoped_projects(workspace))
                .exclude(project__lead=workspace).exclude(Exists(on_team)).select_related("project", "project__lead__identity__user"))
    linked = set(ProjectMatch.objects.filter(game=game.id).values_list("project_id", flat=True)) if game else set()
    mine = member_words(workspace)
    topic = set(game.tags) if game else set()
    rows = []
    for opening in openings:
        project = opening.project
        size = project.roster.filter(ended=None).count()
        if opening.capacity and size + 1 >= opening.capacity:
            continue
        text = words(" ".join((project.title, project.objectives, opening.looking_for, opening.roles, opening.first_task)))
        from_game, from_you = sorted(text & topic), sorted(text & mine)
        score = (10 if project.pk in linked else 0) + 3 * len(from_game) + 2 * len(from_you)
        if not score:
            continue
        if project.pk in linked or from_game:
            why = f"It works on {', '.join((from_game or ['the same topic'])[:2])}, like the puzzle you just solved."
        else:
            why = f"It mentions {', '.join(from_you[:2])}, which you wrote about in Week 1."
        rows.append((score, project.pk, {"project": project, "opening": opening, "why": why,
                                          "roles": [line.strip() for line in opening.roles.splitlines() if line.strip()],
                                          "requested": JoinRequest.objects.filter(project=project, member=workspace).first()}))
    rows.sort(key=lambda row: (-row[0], row[1]))
    return [row[2] for row in rows[:limit]]
