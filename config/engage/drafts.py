"""Private drafts for assigned work: write in short steps, save as you go, preview, then hand it in.

A draft belongs to its author and nobody else sees it. It becomes a formal Submission (the record reviewers use) only
when the author presses Submit. Asking for feedback shares one extract the author chose, with one person, never the
whole draft.
"""
import json
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.http import Http404, JsonResponse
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
from config.operations.mail_fields import due_text

from . import participation
from .models import Draft, FeedbackRequest, Post

# Each step: its name, and its fields as (key, label, hint, longest). Flags are tick boxes that let a step count as done.
WEEK1 = (
    {"key": "problem", "name": "Problem", "title": "Identify a problem", "lead": "Start with two sentences. You can change them later.",
     "fields": (("who", "Who faces the problem?", "For example, students looking for a room", 800),
                ("why", "Why does it matter?", "Write a sentence in your own words…", 800))},
    {"key": "bring", "name": "What I bring", "title": "Skills & learning goals", "lead": "Beginners are welcome: tick “I'm exploring” if you're not sure yet.",
     "fields": (("skill", "What can you offer?", "Write a sentence in your own words…", 300),
                ("learn", "What do you want to learn?", "Write a sentence in your own words…", 300),
                ("question", "What would you like to ask?", "Write a sentence in your own words…", 300)),
     "flag": ("exploring", "I'm exploring: I don't have a skill to offer yet")},
    {"key": "feedback", "name": "Feedback", "title": "Feedback & next step", "lead": "Request input here or write a summary of a conversation you had in person.",
     "fields": (("peer", "Peer feedback", "Summarise the feedback you received…", 800),
                ("facilitator", "Facilitator feedback", "Summarise the feedback you received…", 800),
                ("next", "What will you try next?", "Choose one small, specific action…", 400)),
     "flag": ("self_reported", "Some of this feedback is my own summary of a conversation in person"),
     "link": True},
)
GENERAL = (
    {"key": "work", "name": "Your work", "title": "Your work", "lead": "Write it here. It saves as you go, and only you can see it until you submit.",
     "fields": (("notes", "Your work", "What you did, what you found and what you'd do next.", 5000),
                ("comments", "Anything the reviewer should know", "Optional.", 2000)),
     "link": True},
)
FORMS = {"week1": WEEK1, "general": GENERAL}

# Easy start (switch week1_light): part 1 starts with a tap and needs one sentence, part 2 doesn't need a question,
# part 3 needs only the next step (feedback can be added when someone replies). Same field keys, so saved answers stay.
AREAS = ("School and learning", "Health", "Farming and food", "Transport", "Money and jobs", "Power and environment", "Something else")
WEEK1_LIGHT = (
    {**WEEK1[0], "light": True, "lead": "Tap an area, then write one sentence. That's enough for now: you can add more later.",
     "chips": ("area", "Which area is it in?", AREAS)},
    {**WEEK1[1], "light": True, "lead": "A few words each is fine. Tick “I'm exploring” if you're not sure what you can offer yet."},
    {**WEEK1[2], "light": True, "lead": "Write your next step now. Add feedback here when someone replies, or summarise a chat you had in person."},
)
# The plan's fix 2 (switch week1_next, website): part 3 is "Your next step". One sentence hands it in; feedback is folded
# under "Add feedback you've had (optional)", with the requests to ask for it. Same keys, so nothing saved changes.
WEEK1_NEXT = (
    WEEK1_LIGHT[0],
    WEEK1_LIGHT[1],
    {**WEEK1_LIGHT[2], "name": "Next step", "title": "Your next step", "next_first": True,
     "lead": "One sentence is enough to hand in. You can add feedback later, when someone replies.",
     "fields": (("next", "What will you try this week?", "Choose one small, specific action…", 400),
                *(field for field in WEEK1[2]["fields"] if field[0] != "next")),
     "fold": ("peer", "facilitator")},
)


# Week 1 help (switch week1_starters): taps under a box that put the first words of a sentence in it, for the member to
# finish in their own words. A box holding only these words doesn't count as written, so nobody is told a part is done
# when it isn't. The starts for "Who faces the problem?" follow the area tapped above it.
STARTERS = {
    "who": ("Students who ", "People in my area who ", "Small business owners who "),
    "why": ("It matters because ", "It costs them ", "Without a fix, "),
    "skill": ("I can ", "I'm good at ", "I've already "),
    "learn": ("I want to learn ", "I'd like to get better at "),
    "question": ("How do I ", "Who can help me with "),
    "next": ("This week I'll ask ", "I'll find out ", "I'll try "),
}
AREA_WHO = {
    "School and learning": ("Students who ", "Teachers who ", "Parents who "),
    "Health": ("Patients who ", "Students who ", "Families who "),
    "Farming and food": ("Farmers who ", "Traders who ", "Families who "),
    "Transport": ("Students who ", "Drivers who ", "Commuters who "),
    "Money and jobs": ("Graduates who ", "Traders who ", "Young people who "),
    "Power and environment": ("Households that ", "Students in hostels who ", "Shop owners who "),
}
BARE = {text.strip() for texts in (*STARTERS.values(), *AREA_WHO.values()) for text in texts}

# Brain Break (switch bb_suggest, website): part 2 asks what the member can offer as taps, with "I'm still exploring" for
# beginners, and the learning goal comes first. Same keys as before plus "offer", so nothing saved changes.
OFFERS = ("Design", "Coding", "Electronics", "Research", "Talking to people", "I'm still exploring")
WEEK1_OFFER = {**WEEK1[1], "light": True, "offer": ("offer", "What can you offer?", OFFERS),
               "lead": "Pick what you'd like to learn, then what you can offer. Beginners are welcome.",
               "fields": (("learn", "What would you like to learn?", "Tap a suggestion or write your own…", 300),
                          ("skill", "Anything you can already do? (optional)", "For example: I can draw, or I've used Excel…", 300))}
WEEK1_OFFER.pop("flag", None)


def offers_on():
    from config.behaviour.features import for_web
    return for_web("bb_suggest")


# One name for each part (switch week1_names, website): the writing page's tabs already say Problem, What I bring and
# Next step, so its heading, Home and My work use those names too, with one count: parts written.
def one_name():
    from config.behaviour.features import for_web
    return for_web("week1_names")


def pinned():
    """Switch week1_pin (website, phone-size screens): the Week 1 page's main button stays in view, in place of the bottom bar."""
    from config.behaviour.features import for_web
    return for_web("week1_pin")


def part_title(step, form):
    """What a Week 1 part is called on a page: its short name with week1_names on, else its longer heading."""
    if form == "week1" and one_name():
        return step["name"]
    return step.get("title", step["name"])

# Week 1 examples (switch first_pick, website): members leave the first step when they have to think of a problem from
# nothing, and answer questions they can tap. So, once an area is tapped, three example problems appear. One tap puts a
# whole sentence in "Who faces the problem?" for the member to keep or change. Picking the problem they recognise is their
# answer, so an example counts as written (a sentence start never does). They're shown as examples, never as members' words.
EXAMPLES = {
    "School and learning": ("Students who can't find past questions to revise with",
                            "Students who miss lectures because the timetable changes at the last minute",
                            "Lecturers who spend a long time taking attendance by hand"),
    "Health": ("Students who can't see a doctor quickly when they fall ill on campus",
               "Families who don't know which nearby pharmacy has a medicine in stock",
               "Patients who forget to take their medicine on time"),
    "Farming and food": ("Farmers who can't tell early when an animal is getting sick",
                         "Farmers who water their crops by guesswork",
                         "Traders whose tomatoes spoil before they can sell them"),
    "Transport": ("Students who wait a long time for a bus or keke to campus",
                  "Commuters who don't know what a fair fare is for their trip",
                  "Drivers who lose hours in traffic that could be avoided"),
    "Money and jobs": ("Graduates who can't find work that matches their skills",
                       "Small traders who don't keep a record of what they sell",
                       "Young people who want to save money but find it hard"),
    "Power and environment": ("Households that lose food when the power is off for days",
                              "Students in hostels who can't charge their phones and laptops",
                              "Streets where rubbish piles up because nobody collects it"),
}


def examples_on(draft=None):
    from config.behaviour.features import for_web
    return (draft is None or draft.form == "week1") and for_web("first_pick")


def example_groups(data=None):
    """The example problems, one group per area; only the tapped area's group is shown."""
    chosen = str((data or {}).get("area") or "")
    return [{"area": area, "taps": [{"text": text} for text in texts], "shown": area == chosen} for area, texts in EXAMPLES.items()]


def hand_in_here():
    """Switch hand_in_here (website): the last part hands the work in, once the other parts are done."""
    from config.behaviour.features import for_web
    return for_web("hand_in_here")


def from_application_on():
    from config.behaviour.features import for_web
    return for_web("from_application")


APPLICATION_SHORTEST = 40   # fewer characters than this (e.g. one word) isn't enough to start part 1 from


def application_words(workspace):
    """Switch from_application: what this member wrote about a problem when they applied, in their own words, as
    {"who": ..., "why": ..., "date": ...}; None when they wrote too little (most joined on the short form), or the
    switch is off. Read only: the application never changes."""
    if not from_application_on() or workspace.role != Role.MEMBER:
        return None
    from config.people.models import PortalApplication, PortalIdea
    application = (PortalApplication.objects.filter(member__identity_id=workspace.identity_id).order_by("-pk").first()
                   or PortalApplication.objects.filter(email__iexact=workspace.identity.email).order_by("-pk").first())
    idea = PortalIdea.objects.filter(application=application).first() if application else None
    if idea is None:
        return None
    parts = [text.strip() for text in (idea.problem, idea.audience) if text and text.strip()]
    who = "\n\n".join(dict.fromkeys(parts))
    if len(who) < APPLICATION_SHORTEST:
        return None
    return {"who": who[:800], "why": (idea.importance or "").strip()[:800], "date": application.submitted}


def part_one_empty(draft):
    data = draft.data or {}
    return not (written(data, "who") or written(data, "why"))


def light_week1():
    from config.behaviour.features import feature
    return feature("week1_light")


def starters_on(draft):
    from config.behaviour.features import feature
    return draft.form == "week1" and feature("week1_starters")


def starter_groups(key, data):
    """The starter rows under one box: for 'who', one row per area (the tapped area's row shown, the general row when none
    is tapped); for the other boxes, one row. [] for a box with no starters."""
    if key not in STARTERS:
        return []
    def taps(texts):
        return [{"text": text, "label": text.strip() + "\u2026"} for text in texts]
    if key != "who":
        return [{"area": "", "taps": taps(STARTERS[key]), "shown": True}]
    chosen = str(data.get("area") or "")
    rows = [{"area": "", "taps": taps(STARTERS["who"]), "shown": chosen not in AREA_WHO}]
    rows += [{"area": area, "taps": taps(texts), "shown": area == chosen} for area, texts in AREA_WHO.items()]
    return rows
WRITABLE = (m.Task.Status.ASSIGNED, m.Task.Status.PROGRESS, m.Task.Status.REVISION)


def form_for(task):
    return "week1" if task.title.lower().startswith("week 1") else "general"


def kind_review():
    """Switch kind_review: returned work reads as 'One change to make' to the member. Reviewers are asked the same things."""
    from config.behaviour.features import feature
    return feature("kind_review")


def next_first():
    """Part 3 as "Your next step" is for the website: the phone app keeps the lighter part 3 it knows."""
    from config.behaviour.features import for_web
    return for_web("week1_next")


def steps_of(draft):
    if draft.form == "week1" and light_week1():
        steps = WEEK1_NEXT if next_first() else WEEK1_LIGHT
        return (steps[0], WEEK1_OFFER, steps[2]) if offers_on() else steps
    return FORMS.get(draft.form, GENERAL)


def keys_of(steps):
    found = []
    for step in steps:
        found += [key for key, *_ in step["fields"]]
        if step.get("chips"):
            found.append(step["chips"][0])
        if step.get("offer"):
            found.append(step["offer"][0])
        if step.get("flag"):
            found.append(step["flag"][0])
        if step.get("link"):
            found.append("link")
    return found


def filled(data, key):
    return bool(str(data.get(key) or "").strip())


def written(data, key):
    """Filled with the member's own words: a box holding only a sentence starter is not written yet."""
    return filled(data, key) and str(data.get(key)).strip() not in BARE


def step_done(step, data):
    key = step["key"]
    if step.get("light"):
        if key == "problem":
            return written(data, "why") or written(data, "who")
        if key == "bring":
            offered = bool(step.get("offer")) and filled(data, "offer")
            return written(data, "learn") and (written(data, "skill") or bool(data.get("exploring")) or offered)
        if key == "feedback":
            return written(data, "next")
    if key == "problem":
        return written(data, "who") and written(data, "why")
    if key == "bring":
        return written(data, "learn") and written(data, "question") and (written(data, "skill") or bool(data.get("exploring")))
    if key == "feedback":
        return written(data, "next") and (written(data, "peer") or written(data, "facilitator"))
    return filled(data, "notes")


def progress(draft):
    """(sections done, sections in all) for 'two of three sections drafted'."""
    steps = steps_of(draft)
    return sum(1 for step in steps if step_done(step, draft.data or {})), len(steps)


def first_unfinished(draft):
    steps = steps_of(draft)
    return next((index for index, step in enumerate(steps) if not step_done(step, draft.data or {})), len(steps) - 1)


def as_submission(draft):
    """The draft as the plain text reviewers read: each section under its name, in order."""
    data, parts = draft.data or {}, []
    for step in steps_of(draft):
        lines = [f"{label}\n{str(data.get(key)).strip()}" for key, label, _hint, _top in step["fields"] if filled(data, key)]
        if step.get("chips") and filled(data, step["chips"][0]):
            lines.insert(0, f"{step['chips'][1]}\n{str(data.get(step['chips'][0])).strip()}")
        if step.get("offer") and filled(data, step["offer"][0]):
            lines.append(f"{step['offer'][1]}\n{str(data.get(step['offer'][0])).strip()}")
        if step.get("flag") and data.get(step["flag"][0]):
            lines.append(step["flag"][1] + ".")
        if lines and len(steps_of(draft)) > 1:
            parts.append(step["name"].upper() + "\n\n" + "\n\n".join(lines))
        elif lines:
            parts.append("\n\n".join(lines))
    notes = "\n\n\n".join(parts)
    comments = ""
    if draft.form == "general":
        comments = str(data.get("comments") or "").strip()
        notes = str(data.get("notes") or "").strip()
    if data.get("self_reported"):
        comments = (comments + "\n\n" if comments else "") + "Some feedback is the member's own summary of a conversation in person."
    return {"notes": notes[:5000], "comments": comments[:5000], "link": str(data.get("link") or "").strip()[:500]}


def introduction(workspace):
    """The member's own introduction from the community, if they wrote one: an entry to an introduction challenge first,
    otherwise their longest post. Reusing it copies the words; the post itself never changes."""
    mine = Post.objects.filter(author=workspace, hidden=None).defer("image")
    entry = mine.filter(challenge__title__icontains="introduc").order_by("-created").first()
    if entry:
        return entry
    longest = sorted(mine.exclude(kind=Post.Kind.PROJECT)[:20], key=lambda post: len(post.body), reverse=True)
    return longest[0] if longest and len(longest[0].body) >= 40 else None


def latest_feedback(task):
    review = (m.WorkReview.objects.filter(submission__task=task).select_related("reviewer__identity__user", "submission")
              .order_by("-created", "-pk").first())
    return review


def my_task(workspace, pk):
    task = get_object_or_404(p.records(workspace, "task").select_related("reviewer__identity__user", "cohort"), pk=pk)
    if task.assignee_id != workspace.pk:
        raise PermissionDenied
    return task


def member_task_link(workspace, task):
    """Where a member's own task opens from a notice or an email (switch work_links): their writing page, at the feedback
    when the work was sent back. The page itself shows the hand-in once work is submitted. None when the switch is off,
    for staff and anyone else's task, and for an activity report (which has its own form)."""
    from config.behaviour.features import feature
    if not feature("work_links") or workspace.role != Role.MEMBER or task.assignee_id != workspace.pk or task.report:
        return None
    url = reverse("work-draft", args=[task.pk])
    return url + "#feedback" if task.status == m.Task.Status.REVISION else url


def open_draft(workspace, task):
    """The member's draft for this task. A revision starts from what they last handed in, so nothing is typed twice."""
    draft = Draft.objects.filter(task=task, author=workspace).first()
    if draft:
        return draft
    data = {}
    last = task.submissions.filter(author=workspace).order_by("-version").first()
    form = form_for(task)
    if last:
        data = {"notes": last.notes, "comments": last.comments, "link": last.link} if form == "general" else unpack(last)
    try:
        with transaction.atomic():
            return Draft.objects.create(task=task, author=workspace, form=form, data=data,
                                        handed_in=last.version if last else None)
    except IntegrityError:
        return Draft.objects.get(task=task, author=workspace)


def unpack(submission):
    """Week 1 answers handed in before drafts existed come back as one block, in the first box, so nothing is lost."""
    text = submission.notes.strip()
    return {"who": text[:800], "link": submission.link} if text else {}


def name_of(workspace):
    return (workspace.identity.user.get_full_name() or workspace.identity.email) if workspace else ""


def clean(draft, posted):
    """Only this form's own fields, trimmed to their limits. Anything else in the request is ignored."""
    data = dict(draft.data or {})
    limits = {}
    for step in steps_of(draft):
        for key, _label, _hint, top in step["fields"]:
            limits[key] = top
        if step.get("chips"):
            limits[step["chips"][0]] = step["chips"][2]
        if step.get("offer"):
            limits[step["offer"][0]] = step["offer"][2]
        if step.get("flag"):
            limits[step["flag"][0]] = None
        if step.get("link"):
            limits["link"] = 500
    for key, top in limits.items():
        if key not in posted:
            continue
        value = posted.get(key)
        if top is None:
            data[key] = value in (True, "1", "on", "true")
        elif isinstance(top, tuple):
            data[key] = value if value in top else ""
        else:
            data[key] = str(value or "")[:top]
    if "link" in data and data["link"] and not str(data["link"]).startswith(("https://", "http://")):
        data["link"] = "https://" + str(data["link"]).lstrip("/")
    return data


def save(draft, data, version, step=None):
    """Save if nobody saved in between. Returns (saved, the draft as stored now)."""
    with transaction.atomic():
        row = Draft.objects.select_for_update().get(pk=draft.pk)
        if version != row.version:
            return False, row
        changed = data != row.data
        row.data = data
        if step is not None:
            row.step = max(0, min(step, len(steps_of(row)) - 1))
        if changed:
            row.version += 1
        row.save()
    if changed and any(written(data, key) for key in keys_of(steps_of(row)) if key not in ("link", "exploring", "self_reported")):
        # One 'started a draft' milestone per task, however many times it saves.
        participation.record(row.author, "draft", "task", row.task_id, key=f"draft:{row.task_id}:{row.author_id}")
    return True, row


def saved_at(row):
    return timezone.localtime(row.updated).strftime("%I:%M %p").lstrip("0").lower()


def state_of(task):
    if task.status in WRITABLE:
        return "write"
    if task.status in (m.Task.Status.SUBMITTED, m.Task.Status.REVIEW):
        return "waiting"
    if task.status == m.Task.Status.APPROVED:
        return "approved"
    return "closed"


def page_context(request, context, task, draft, index):
    steps = steps_of(draft)
    index = max(0, min(index, len(steps) - 1))
    step = steps[index]
    data = draft.data or {}
    review = latest_feedback(task) if task.status == m.Task.Status.REVISION else None
    intro = introduction(context["workspace"]) if draft.form == "week1" and step["key"] == "problem" else None
    asks = list(draft.feedback_requests.exclude(state=FeedbackRequest.State.WITHDRAWN).select_related("recipient__identity__user"))
    done, total = progress(draft)
    return {
        **context, "heading": task.title, "active_nav": "Work", "operations_page": True, "intro": "",
        "task": task, "draft": draft, "steps": [{"name": item["name"], "done": step_done(item, data), "current": n == index, "n": n}
                                                for n, item in enumerate(steps)],
        "step": step, "index": index, "last": index == len(steps) - 1, "data": data,
        "fields": [{"key": key, "label": label, "hint": hint, "top": top, "value": data.get(key, ""),
                    "starters": starter_groups(key, data) if starters_on(draft) else []} for key, label, hint, top in step["fields"]],
        "flag": step.get("flag"), "flag_on": bool(data.get(step["flag"][0])) if step.get("flag") else False,
        "chips": {"key": step["chips"][0], "label": step["chips"][1], "value": data.get(step["chips"][0], ""),
                  "options": step["chips"][2]} if step.get("chips") else None,
        "examples": example_groups(data) if step.get("chips") and examples_on(draft) else [],
        "offer": {"key": step["offer"][0], "label": step["offer"][1], "value": data.get(step["offer"][0], ""),
                  "options": step["offer"][2]} if step.get("offer") else None,
        "suggest": game_suggestions(request, context, draft, step),
        "show_link": step.get("link"), "review": review, "introduction": intro, "asks": asks, "kind_review": kind_review(),
        "folded_open": bool(step.get("fold")) and (any(written(data, key) for key in step["fold"]) or bool(asks)
                                                   or bool(step.get("flag") and data.get(step["flag"][0]))),
        "done": done, "total": total, "state": state_of(task), "due": due_text(task.due),
        "saved": saved_at(draft) if draft.version > 1 or draft.data else "",
        **hand_in_context(task, draft, steps, index),
        "application": (application_words(context["workspace"]) if draft.form == "week1" and step["key"] == "problem"
                        and part_one_empty(draft) else None),
    }


def hand_in_context(task, draft, steps, index):
    """Switch hand_in_here: on the last part, a Hand in button once every other part is done (this part is checked when
    it's pressed). The token makes a second tap do nothing."""
    data = draft.data or {}
    ready = (hand_in_here() and index == len(steps) - 1
             and all(step_done(step, data) for n, step in enumerate(steps) if n != index))
    if not ready:
        return {"hand_in": ""}
    again = task.submissions.exists()
    label = "Hand in again" if again else ("Hand in Week 1" if draft.form == "week1" else "Hand in my work")
    return {"hand_in": label, "token": uuid.uuid4()}


def game_suggestions(request, context, draft, step):
    """Brain Break (switch bb_suggest): suggestions from the game the member last played, for this part. Each goes into
    its box only when tapped. {} when there's nothing to suggest."""
    if draft.form != "week1" or not offers_on():
        return {}
    from config.brainbreak import bridge, catalogue, engine
    workspace = context["workspace"]
    if not engine.can_play(workspace):
        return {}
    game = catalogue.game(request.session.get("bb_game", "")) or engine.last_game(workspace)
    if game is None:
        return {}
    rows = bridge.suggestions(draft, step, game)
    return {"game": game, "rows": rows, "question": game.topic["question"]} if rows else {}


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def editor(request, pk):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    task = my_task(workspace, pk)
    if task.report:
        return redirect("operations:action", kind="task", op="submit", pk=task.pk)
    draft = open_draft(workspace, task)
    try:
        index = int(request.GET.get("step", draft.step if draft.version > 1 else first_unfinished(draft)))
    except ValueError:
        index = 0
    if request.method == "POST":
        return post(request, context, task, draft)
    if state_of(task) != "write":
        return redirect("work-draft-preview", pk=task.pk)
    page = page_context(request, context, task, draft, index)
    if page["examples"] and page["step"].get("lead"):
        # Week 1 examples (switch first_pick): the lead says the examples are there.
        page["step"] = {**page["step"], "lead": "Tap an area, then pick the closest example or write one sentence. That's "
                                                "enough for now: you can add more later."}
    if workspace.role == Role.MEMBER:
        page.update(member_extras(task, draft, workspace, page))
        return render(request, "member/pages/draft.html", page)
    return render(request, "engage/draft.html", page)


def due_long(moment):
    """'Due 15 January 2027 at 5 pm WAT', as the member design writes a deadline under the page title."""
    if not moment:
        return ""
    local = timezone.localtime(moment)
    hour = f"{local.hour % 12 or 12}" + (f":{local:%M}" if local.minute else "") + (" am" if local.hour < 12 else " pm")
    return f"Due {local.day} {local:%B %Y} at {hour} {local.tzname()}"


def member_extras(task, draft, workspace, page):
    """The member design's feedback step: one row for a peer and one for a facilitator, each with its latest request."""
    data = draft.data or {}
    found = {"peers": [], "facilitators": [], "extract": "", "peer_ask": None, "facilitator_ask": None,
             "instructions": (task.instructions or task.description or "").strip(), "step_title": part_title(page["step"], draft.form),
             "work_url": reverse("operations:index", args=["work"]), "due_long": due_long(task.due),
             "one_name": draft.form == "week1" and one_name(), "pin": draft.form == "week1" and pinned()}
    if page["step"]["key"] in ("feedback", "work"):
        found["peers"], found["facilitators"] = peers(task, workspace), facilitators(task, workspace)
        found["ask_choices"] = [("peer", found["peers"]), ("facilitator", found["facilitators"])]
        found["extract"] = "\n\n".join(str(data.get(key)).strip() for key in ("why", "who", "notes") if filled(data, key))[:1500]
        for ask in page["asks"]:          # newest first
            to_peer = ask.recipient_id and ask.recipient.role == Role.MEMBER
            key = "peer_ask" if to_peer else "facilitator_ask"
            if found[key] is None:
                found[key] = ask
    return found


def post(request, context, task, draft):
    wants_json = request.headers.get("X-Draft-Autosave") == "1"
    if state_of(task) != "write":
        if wants_json:
            return JsonResponse({"ok": False, "error": "This task is no longer open for changes."}, status=409)
        messages.info(request, "This work is with the reviewer, so it can't be changed right now.")
        return redirect("work-draft-preview", pk=task.pk)
    try:
        version = int(request.POST.get("version", "0"))
        index = int(request.POST.get("step", "0"))
    except ValueError:
        version, index = -1, 0
    go = request.POST.get("go", "save")
    posted = request.POST.copy()
    if go == "intro":
        posted = intro_merge(draft, request.POST.get("excerpt", ""))
    if go == "application":
        if draft.form != "week1" or application_words(context["workspace"]) is None:
            raise PermissionDenied
        posted = application_merge(draft, request.POST.get("who", ""), request.POST.get("why", ""))
    data = clean(draft, posted)
    ok, row = save(draft, data, version, step=index)
    if wants_json:
        if not ok:
            return JsonResponse({"ok": False, "conflict": True, "version": row.version, "saved": saved_at(row),
                                 "server": {key: row.data.get(key, "") for key in keys_of(steps_of(row))}}, status=409)
        done, total = progress(row)
        return JsonResponse({"ok": True, "version": row.version, "saved": saved_at(row), "done": done, "total": total})
    if not ok:
        return render(request, "engage/draft_conflict.html", {
            **context, "heading": "Two versions of your draft", "active_nav": "Work", "operations_page": True, "intro": "",
            "task": task, "draft": row, "mine_json": json.dumps(data), "rows": compare(row, data), "step": index})
    if go == "intro":
        messages.success(request, "Added from your introduction. Your community post hasn't changed.")
        return redirect(f"{reverse('work-draft', args=[task.pk])}?step=0")
    if go == "application":
        messages.success(request, "Added from your application. Change anything you like: your application hasn't changed.")
        return redirect(f"{reverse('work-draft', args=[task.pk])}?step=0")
    if go == "handin" and hand_in_here():
        done, total = progress(row)
        if done < total:
            missing = first_unfinished(row)
            messages.error(request, f"Part {missing + 1}, {steps_of(row)[missing]['name']}, still needs a few words. "
                                    "Everything you wrote is saved.")
            return redirect(f"{reverse('work-draft', args=[task.pk])}?step={missing}")
        return submit(request, context["workspace"], task, row)
    if go == "exit":
        messages.success(request, f"Saved at {saved_at(row)}. Only you can see this draft.")
        if context["workspace"].role == Role.MEMBER:
            return redirect("operations:index", module="work")
        return redirect("operations:detail", kind="task", pk=task.pk)
    if go == "preview":
        return redirect("work-draft-preview", pk=task.pk)
    target = index + 1 if go == "next" else index - 1 if go == "back" else index
    if go == "next" and index >= len(steps_of(row)) - 1:
        return redirect("work-draft-preview", pk=task.pk)
    return redirect(f"{reverse('work-draft', args=[task.pk])}?step={max(0, target)}")


def intro_merge(draft, excerpt):
    """Add the chosen lines from the member's introduction to 'Who faces the problem?'. Existing words are kept."""
    excerpt = excerpt.strip()[:800]
    current = str((draft.data or {}).get("who") or "").strip()
    if not excerpt or excerpt in current:
        return {}
    joined = f"{current}\n\n{excerpt}" if current else excerpt
    return {"who": joined[:800]}


def application_merge(draft, who, why):
    """Add what the member kept from their application: to "Who faces the problem?", after anything already there, and
    to "Why does it matter?" only if that box is still empty. Their own words are never replaced."""
    data = draft.data or {}
    merged = {}
    who = who.strip()[:800]
    current = str(data.get("who") or "").strip()
    if who and who not in current:
        merged["who"] = (f"{current}\n\n{who}" if current and current not in BARE else who)[:800]
    why = why.strip()[:800]
    if why and not written(data, "why"):
        merged["why"] = why
    return merged


def compare(row, mine):
    rows = []
    for step in steps_of(row):
        for key, label, _hint, _top in step["fields"]:
            a, b = str(mine.get(key) or ""), str((row.data or {}).get(key) or "")
            if a != b:
                rows.append({"label": label, "mine": a, "theirs": b})
    return rows


@login_required
@require_POST
def resolve(request, pk):
    """Pick one of two versions after a clash: keep the one on this device, or the one saved elsewhere."""
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    task = my_task(context["workspace"], pk)
    draft = open_draft(context["workspace"], task)
    if request.POST.get("keep") == "mine" and state_of(task) == "write":
        try:
            mine = json.loads(request.POST.get("mine", "{}"))
        except ValueError:
            mine = {}
        if isinstance(mine, dict):
            save(draft, clean(draft, mine), draft.version)
            messages.success(request, "Kept the version from this device.")
    else:
        messages.success(request, "Kept the version saved on your other device.")
    return redirect(f"{reverse('work-draft', args=[task.pk])}?step={request.POST.get('step', '0')}")


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def preview(request, pk):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    task = my_task(workspace, pk)
    draft = open_draft(workspace, task)
    state = state_of(task)
    if request.method == "POST":
        return submit(request, workspace, task, draft)
    data = draft.data or {}
    sections = []
    for n, step in enumerate(steps_of(draft)):
        sections.append({"n": n, "name": step["name"], "done": step_done(step, data),
                         "rows": [(label, data.get(key, "")) for key, label, _hint, _top in step["fields"]],
                         "items": [{"key": key, "label": label, "value": data.get(key, "")} for key, label, _hint, _top in step["fields"]]
                                  + ([{"key": step["offer"][0], "label": step["offer"][1], "value": data.get(step["offer"][0], "")}]
                                     if step.get("offer") else []),
                         "title": step.get("title", step["name"]),
                         "flag": step["flag"][1] if step.get("flag") and data.get(step["flag"][0]) else ""})
    done, total = progress(draft)
    latest = task.submissions.order_by("-version").first()
    submissions = list(task.submissions.order_by("-version").select_related("author"))
    return render(request, "member/pages/draft_preview.html" if workspace.role == Role.MEMBER else "engage/draft_preview.html", {
        "submissions": submissions, "in_portfolio": workspace.portfolio.filter(source="work", source_id=task.pk).exists(),
        "replies": {("peer" if ask.recipient_id and ask.recipient.role == Role.MEMBER else "facilitator")
                    for ask in draft.feedback_requests.filter(state=FeedbackRequest.State.REPLIED, added__isnull=False).select_related("recipient")},
        **context, "heading": task.title, "active_nav": "Work", "operations_page": True, "intro": "",
        "task": task, "draft": draft, "sections": sections, "link": data.get("link", ""), "done": done, "total": total,
        "ready": done == total, "state": state, "latest": latest, "token": uuid.uuid4(), "due": due_text(task.due),
        "label": "Submit Week 1" if draft.form == "week1" else "Submit my work",
        "reviewer": name_of(task.reviewer), "review": latest_feedback(task),
    })


def submit(request, workspace, task, draft):
    """Turn the draft into the formal submission, once. A second tap with the same form does nothing."""
    if state_of(task) != "write":
        messages.info(request, "This work has already been handed in.")
        return redirect("work-draft-preview", pk=task.pk)
    done, total = progress(draft)
    if done < total:
        messages.error(request, "A section still needs a few words. Use Edit beside it, then submit.")
        return redirect("work-draft-preview", pk=task.pk)
    try:
        token = uuid.UUID(request.POST.get("token", ""))
    except ValueError:
        raise PermissionDenied
    values = {**as_submission(draft), "evidence": []}
    try:
        s.transact(workspace, token, "task_submit", lambda actor: s.submit(actor, task.pk, values))
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return redirect("work-draft-preview", pk=task.pk)
    latest = task.submissions.order_by("-version").first()
    if latest:
        Draft.objects.filter(pk=draft.pk).update(handed_in=latest.version)
    reviewer = name_of(task.reviewer)
    if draft.form == "week1" and next_first() and not task.submissions.filter(version__lt=latest.version if latest else 0).exists():
        # The end of a member's first piece of work is what they remember of it, so it says what they did.
        messages.success(request, "Handed in. That's your first piece of work on DigiNorth. "
                                  f"{reviewer + ' will read it' if reviewer else 'The team will read it'}, and you'll get a notice when they do.")
        return redirect("work-draft-preview", pk=task.pk)
    messages.success(request, f"Submitted. {reviewer + ' will review it' if reviewer else 'The team will review it'}, "
                              "and you'll get a notice when they do. Next: say hello to someone new in Community.")
    return redirect("work-draft-preview", pk=task.pk)


# ---- Asking for feedback ----------------------------------------------------------------------------------------------

def facilitators(task, workspace):
    """Who 'Find someone for me' goes to: the task's reviewer, otherwise the team who manage work."""
    if task.reviewer_id and task.reviewer.active:
        return [task.reviewer]
    from config.engage.points import people
    return [row for row in people(workspace).filter(role=Role.MANAGEMENT) if p.can_manage(row, "work")][:3]


def peers(task, workspace):
    """Members on the same cohort who stay listed in the directory. Nobody who left the directory is suggested."""
    from config.engage.community import left_directory
    from config.engage.points import people
    hidden = left_directory()
    rows = people(workspace).filter(role=Role.MEMBER).exclude(pk=workspace.pk).exclude(identity_id__in=hidden)
    if task.cohort_id:
        rows = rows.filter(operational_tasks__cohort_id=task.cohort_id).distinct()
    return list(rows.select_related("identity__user").order_by("identity__user__first_name")[:60])


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def ask(request, pk):
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    task = my_task(workspace, pk)
    draft = open_draft(workspace, task)
    if request.method == "POST":
        if request.POST.get("withdraw"):
            row = get_object_or_404(draft.feedback_requests, pk=request.POST.get("withdraw"))
            if row.state in (FeedbackRequest.State.REQUESTED, FeedbackRequest.State.HELP):
                row.state = FeedbackRequest.State.WITHDRAWN
                row.save(update_fields=["state"])
                messages.success(request, "Request withdrawn. They can no longer see your extract.")
            return redirect(f"{reverse('work-draft', args=[task.pk])}?step={len(steps_of(draft)) - 1}")
        extract = request.POST.get("extract", "").strip()[:1500]
        question = request.POST.get("question", "").strip()[:300]
        choice = request.POST.get("recipient", "")
        if not extract or not question:
            messages.error(request, "Add the part you want feedback on and your question.")
            return redirect("work-draft-ask", pk=task.pk)
        recipient = None
        if choice.isdigit():
            recipient = next((row for row in peers(task, workspace) + facilitators(task, workspace) if row.pk == int(choice)), None)
            if recipient is None:
                raise PermissionDenied
        if draft.feedback_requests.filter(state=FeedbackRequest.State.REQUESTED, recipient=recipient, question=question).exists():
            messages.info(request, "You've already asked that. They'll reply on DigiNorth.")
            return redirect(f"{reverse('work-draft', args=[task.pk])}?step={len(steps_of(draft)) - 1}")
        row = FeedbackRequest.objects.create(draft=draft, extract=extract, question=question, recipient=recipient,
                                             history=[{"to": recipient.pk if recipient else None, "at": timezone.now().isoformat()}])
        notify_request(row, task, workspace)
        who = name_of(recipient) if recipient else "a facilitator, who will find someone"
        messages.success(request, f"Asked {who}. Only the extract you chose is shared. You'll get a notice when they reply.")
        return redirect(f"{reverse('work-draft', args=[task.pk])}?step={len(steps_of(draft)) - 1}")
    data = draft.data or {}
    suggested = "\n\n".join(str(data.get(key)).strip() for key in ("who", "why", "notes") if filled(data, key))[:1500]
    return render(request, "member/pages/draft_ask.html" if workspace.role == Role.MEMBER else "engage/draft_ask.html", {
        "to": request.GET.get("to", ""),
        **context, "heading": "Ask for feedback", "active_nav": "Work", "operations_page": True, "intro": "",
        "task": task, "draft": draft, "extract": suggested, "peers": peers(task, workspace), "facilitators": facilitators(task, workspace),
    })


def notify_request(row, task, author):
    """Tell the person asked, or the facilitators when the author asked us to find someone."""
    from .community import tell
    link = reverse("feedback-reply", args=[row.pk])
    who = name_of(author)
    # Once the person asked says they can't help, it goes to the facilitators, not back to the same person.
    asked = row.recipient if row.recipient and row.state == FeedbackRequest.State.REQUESTED else None
    targets = [asked] if asked else facilitators(task, author)
    for person in targets:
        title = f"{who} asked for your feedback" if asked else f"{who} would like feedback: who could help?"
        tell(person, f"engage:feedback:{row.pk}:{person.pk}:{len(row.history)}", title, row.question, link, target=row.pk)


def can_answer(workspace, row):
    if row.state == FeedbackRequest.State.WITHDRAWN:
        return False
    if row.recipient_id == workspace.pk:
        return True
    return row.recipient_id is None or row.state == FeedbackRequest.State.HELP and workspace in facilitators(row.draft.task, row.draft.author)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def reply(request, pk):
    """The person asked sees only the extract and the question, and can reply, pass it on or say they can't help."""
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    row = get_object_or_404(FeedbackRequest.objects.select_related("draft__task", "draft__author__identity__user", "recipient"), pk=pk)
    is_facilitator = workspace in facilitators(row.draft.task, row.draft.author)
    if row.draft.author_id == workspace.pk:
        return redirect(f"{reverse('work-draft', args=[row.draft.task_id])}?step={len(steps_of(row.draft)) - 1}")
    if not (row.recipient_id == workspace.pk or is_facilitator) or row.state == FeedbackRequest.State.WITHDRAWN:
        raise Http404
    if request.method == "POST":
        op = request.POST.get("op", "reply")
        if op == "reply" and row.state != FeedbackRequest.State.REPLIED:
            text = request.POST.get("reply", "").strip()[:1500]
            if not text:
                messages.error(request, "Write a sentence or two first.")
                return redirect("feedback-reply", pk=row.pk)
            row.reply, row.replied, row.state = text, timezone.now(), FeedbackRequest.State.REPLIED
            if row.recipient_id is None:
                row.recipient = workspace
            row.save(update_fields=["reply", "replied", "state", "recipient"])
            from .community import tell
            tell(row.draft.author, f"engage:feedback-reply:{row.pk}", f"{name_of(workspace)} replied to your feedback request",
                 text[:300], f"{reverse('work-draft', args=[row.draft.task_id])}?step={len(steps_of(row.draft)) - 1}#ask-{row.pk}", target=row.pk)
            participation.record(workspace, "feedback-given", "feedback", row.pk, key=f"feedback-given:{row.pk}")
            messages.success(request, "Thanks. Your reply is with them now.")
        elif op == "help" and row.state == FeedbackRequest.State.REQUESTED:
            row.state = FeedbackRequest.State.HELP
            row.history = [*row.history, {"to": None, "at": timezone.now().isoformat(), "by": workspace.pk, "why": "can't help"}]
            row.save(update_fields=["state", "history"])
            notify_request(row, row.draft.task, row.draft.author)
            messages.success(request, "No problem. A facilitator will find someone else.")
        elif op == "pass" and is_facilitator and row.state != FeedbackRequest.State.REPLIED:
            target = next((person for person in peers(row.draft.task, row.draft.author) if str(person.pk) == request.POST.get("to")), None)
            if target:
                row.recipient, row.state = target, FeedbackRequest.State.REQUESTED
                row.history = [*row.history, {"to": target.pk, "at": timezone.now().isoformat(), "by": workspace.pk}]
                row.save(update_fields=["recipient", "state", "history"])
                notify_request(row, row.draft.task, row.draft.author)
                messages.success(request, f"Passed to {name_of(target)}.")
        return redirect("feedback-reply", pk=row.pk)
    return render(request, "engage/feedback_reply.html", {
        **context, "heading": "Feedback request", "active_nav": "Work", "operations_page": True, "intro": "",
        "row": row, "author": name_of(row.draft.author), "is_facilitator": is_facilitator,
        "peers": peers(row.draft.task, row.draft.author) if is_facilitator else [],
    })


@login_required
@require_POST
def add_reply(request, pk):
    """Copy a reply into the draft's feedback section, under the right heading. The reply itself stays as it was."""
    context = workspace_context(request)
    if context is None:
        raise PermissionDenied
    workspace = context["workspace"]
    row = get_object_or_404(FeedbackRequest, pk=pk, draft__author=workspace, state=FeedbackRequest.State.REPLIED)
    draft, task = row.draft, row.draft.task
    if state_of(task) == "write":
        key = "facilitator" if row.recipient and row.recipient.role != Role.MEMBER else "peer"
        if draft.form == "general":
            key = "comments"
        current = str((draft.data or {}).get(key) or "").strip()
        quote = f"{name_of(row.recipient)}: “{row.reply.strip()}”"
        if quote not in current:
            data = {**(draft.data or {}), key: (f"{current}\n\n{quote}" if current else quote)[:800 if key != "comments" else 2000]}
            save(draft, data, draft.version)
        row.added = timezone.now()
        row.save(update_fields=["added"])
        messages.success(request, "Added to your draft.")
    return redirect(f"{reverse('work-draft', args=[task.pk])}?step={len(steps_of(draft)) - 1}")
