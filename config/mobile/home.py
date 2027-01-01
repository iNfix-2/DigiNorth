"""Home for a phone app build that draws the website's Home (capability home_blocks).

The blocks come from the same code as the website's Home (dashboard.member_home.home), in the order a phone shows them,
so the app and the website never disagree about what a member should do next. Each link is turned into an app route
(route_for). Nothing here writes anything except what the website's Home itself records (the first-step card being shown).
"""
from urllib.parse import parse_qs, urlsplit

from django.urls import Resolver404, resolve

from config.dashboard import member_home as mh

# The phone order of the website's Home (member.css puts the blocks in this order on a narrow screen).
ORDER = ("next", "brainBreak", "waiting", "about", "learning", "activity", "progress", "meeting", "projects", "people")


def route_for(url, workspace=None):
    """The app route for a website link on Home, e.g. '/dashboard/community/post/7/' -> 'thread:7'. '' when the app has
    no screen for it, so the app can leave the button out rather than open the wrong place."""
    if not url:
        return ""
    parts = urlsplit(url)
    try:
        found = resolve(parts.path)
    except Resolver404:
        return ""
    name, pk = found.view_name, found.kwargs.get("pk")
    step = (parse_qs(parts.query).get("step") or [""])[0]
    if name == "work-draft":
        return f"draft:{pk}:{step}" if step.isdecimal() else f"workitem:{pk}"
    if name == "notice-open" and workspace is not None:
        notice = workspace.operations_notices.filter(pk=pk).values_list("link", flat=True).first()
        return (route_for(notice, None) if notice and "/notice/" not in notice else "") or "alerts"
    if name == "operations:detail":
        return {"meeting": f"event:{pk}", "task": f"workitem:{pk}"}.get(found.kwargs.get("kind"), "")
    simple = {
        "dashboard": "home", "community-feed": "community", "open-projects": "projects", "learn": "learn",
        "learn-plan": "plan", "learn-ask": "connect", "learn-mentor": "learn", "portfolio": "portfolio", "notice-open": "alerts",
        "people:index": "onboard", "challenge": "community",
    }
    with_id = {
        "work-draft-preview": "preview", "community-post": "thread", "question": "question", "project-page": "project",
        "learn-step": "lesson", "learn-mentorship": "space", "feedback-reply": "feedback",
    }
    if name.startswith("brainbreak:"):
        from .brainbreak import available
        if workspace is not None and not available(workspace):
            return ""
        kwargs = found.kwargs
        return {"brainbreak:library": "brainbreak", "brainbreak:daily": "brainbreak:today",
                "brainbreak:game": f"bbgame:{kwargs.get('game_id', '')}",
                "brainbreak:play": f"bbplay:{kwargs.get('game_id', '')}:{kwargs.get('level', '')}-{kwargs.get('stage', '')}",
                }.get(name, "")
    if name in with_id and pk:
        return "feedback" if name == "feedback-reply" else f"{with_id[name]}:{pk}"
    return simple.get(name, "")


def notice_id(url):
    """The notice a Home link opens, so the app can mark it read when it is tapped."""
    try:
        found = resolve(urlsplit(url or "").path)
    except Resolver404:
        return None
    return found.kwargs.get("pk") if found.view_name == "notice-open" else None


def next_block(workspace, act):
    if not act:
        return None
    row = {key: act.get(key, "") for key in ("title", "detail", "label", "minutes", "why", "editable")}
    row["step"] = act["kind"]
    row["route"] = route_for(act["url"], workspace) if act["kind"] not in ("first-light", "first-saved", "hello") else ""
    row["notice"] = notice_id(act["url"])
    if act.get("text"):
        row["text"] = act["text"]
    if act["kind"] == "first-light":
        row["areas"] = list(act.get("areas") or ())
        row["starters"] = [{"area": group["area"], "taps": [tap["text"] for tap in group["taps"]]} for group in act.get("starters") or ()]
        # Week 1 examples (switch first_pick): sent only to a build that says it can show them (the card's words then say so).
        row["examples"] = [{"area": group["area"], "taps": [tap["text"] for tap in group["taps"]]} for group in act.get("examples") or ()]
    if act["kind"] == "first-share":
        from config.engage.first_step import can_offer
        first = can_offer(workspace)
        if first:
            row["firstTask"] = first.pk
            row["route"] = f"draft:{first.pk}:0"
    return {"kind": "next", **row}     # step is the website's action kind: first-light, hello, draft, notice…


def waiting_block(rows):
    if not rows:
        return None
    return {"kind": "waiting", "rows": [{"who": row["who"], "what": row["what"], "when": row["when"], "route": route_for(row["url"])}
                                        for row in rows],
            "note": "If nobody answers within 4 days, the DigiNorth team picks it up. You don’t need to chase anyone."}


def about_block(about):
    if not about:
        return None
    return {"kind": "about", "key": about["key"], "prompt": about["prompt"], "options": list(about["options"]),
            "many": about["many"], "who": about["who"], "number": about["number"], "total": about["total"]}


def learning_block(learn):
    if not learn:
        return None
    plan, step, mentorship = learn["plan"], learn["next"], learn["mentorship"]
    profile = learn.get("profile")
    return {
        "kind": "learning",
        "title": "Keep learning" if plan else "Learn with DigiNorth",
        "track": plan.track.name if plan else "",
        "next": {"id": step.pk, "title": step.title, "minutes": getattr(step, "minutes", None)} if plan and step else None,
        "finished": learn["finished"], "total": len(learn["steps"]), "percent": learn["percent"],
        "allDone": bool(plan and not step and learn["steps"]), "preparing": bool(plan and not learn["steps"]),
        "mentor": {"name": learn["mentor_name"], "route": f"space:{mentorship.pk}"} if mentorship else None,
        "waiting": bool(learn["waiting"]),
        "asks": [{"name": ask["name"], "route": f"space:{ask['match'].pk}"} for ask in learn["asks"]],
        "offer": bool(profile and profile.status == "invited"),
        "canAsk": not (mentorship or learn["waiting"] or learn["pending"]),
    }


def activity_block(feed):
    rows = [{
        "name": row["name"], "verb": row["verb"], "subject": row["subject"], "tail": row["tail"], "headline": row["headline"],
        "excerpt": row["excerpt"], "ago": row["ago"], "when": row["when"], "icon": row["icon"], "tone": row["tone"],
        "unread": row["unread"], "initials": row["initials"], "route": route_for(row["url"]), "notice": notice_id(row["url"]),
    } for row in feed["rows"]]
    return {"kind": "activity", "title": feed["title"], "first": feed["first"], "rows": rows}


def progress_block(work, firsts):
    out = {"kind": "progress", "work": None, "firsts": firsts}
    if work:
        out["work"] = {
            "id": work["task"].pk, "week": work["week"], "title": work["title"], "status": work["status"],
            "percent": work["percent"], "finished": work["finished"], "deadline": work["deadline"], "route": route_for(work["url"]),
            "sections": [{"title": row["title"], "complete": row["complete"], "current": row["current"], "route": route_for(row["url"])}
                         for row in work["sections"]],
        }
    return out


def meeting_block(meeting):
    if not meeting:
        return {"kind": "meeting", "meeting": None}
    return {"kind": "meeting", "meeting": {
        "id": meeting["meeting"].pk, "month": meeting["month"], "day": meeting["day"], "name": meeting["name"],
        "time": meeting["time"], "location": meeting["location"], "going": meeting["going"], "answered": meeting["answered"],
        "response": meeting["response"], "route": f"event:{meeting['meeting'].pk}"}}


def projects_block(cards):
    return {"kind": "projects", "cards": [{
        "id": card["project"].pk, "name": card["name"], "summary": card["summary"], "tag": card["tag"], "minutes": card["minutes"],
        "reason": card["reason"], "saved": card["saved"], "cover": card["cover_name"].split(".")[0], "route": f"project:{card['project'].pk}",
    } for card in cards]}


def people_block(people):
    return {"kind": "people", "people": [{"id": person.pk, "name": mh.person_name(person), "initials": mh.initials_of(mh.person_name(person))}
                                         for person in people]}


def brainbreak_block(workspace):
    """Today's Brain Break, below the main action as on the website, for builds that draw it (capability brain_break)."""
    from .brainbreak import home_block
    return home_block(workspace)


def blocks(workspace, progress_row=None, now=None):
    """The website's Home for this member, as typed blocks in phone order. Empty blocks the website leaves out are left out."""
    from config.behaviour.features import READ
    token = READ.set({}) if READ.get() is None else None
    try:
        home = mh.home(workspace, progress_row, now)
    finally:
        if token is not None:
            READ.reset(token)
    made = {
        "next": next_block(workspace, home["action"]),
        "waiting": waiting_block(home["waiting"]),
        "about": about_block(home["about"]),
        "learning": learning_block(home["learning"]),
        "activity": activity_block(home["activity"]),
        "progress": progress_block(home["progress"], home["firsts"]),
        "meeting": meeting_block(home["meeting"]),
        "projects": projects_block(home["projects"]),
        "people": people_block(home["people"]),
        "brainBreak": brainbreak_block(workspace),
    }
    return home["action"], [made[name] for name in ORDER if made[name]]
