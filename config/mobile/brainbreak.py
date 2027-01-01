"""Brain Break in the phone app, the website's way (app capability brain_break).

The library, a game's level map, a stage with the member's saved moves, and the reminder settings. The website's engine
judges every move and every solve, so stars, unlocking and progress are the same on the phone and the website, and a
game carries on from one to the other. The app only draws. Builds that don't list brain_break never see any of it.
"""
import json
import re

from django.templatetags.static import static

from config.behaviour.features import app_can
from config.behaviour.record import once
from config.brainbreak import bridge, catalogue, daily, engine
from config.brainbreak.catalogue import Invalid
from config.brainbreak.models import Preference
from config.engage.emails import site

CAPABILITY = "brain_break"
SOURCES = {"push", "home", "library", "map", "result", "next", "daily", "email"}
OPS = ("save", "hint", "restart", "complete")


class Unavailable(Exception):
    """Brain Break is off, or this member can't play it (not a member, or outside the pilot cohorts)."""


class Refused(Exception):
    def __init__(self, status, message, **data):
        super().__init__(message)
        self.status, self.data = status, data


def available(ws):
    """Shown in this build? Only builds that can draw it, and only to members who can play."""
    return bool(ws) and app_can(CAPABILITY) and engine.can_play(ws)


def art(game):
    """The game's picture as an absolute address the app can load."""
    return site(static(f"brainbreak/art/{game.id}-email.png"))


def card(summary, game):
    return {**summary, "art": art(game)}


def today_of(ws):
    row = daily.card(ws)
    if row is None:
        return None
    game = row["game"]
    return {"game": game.id, "gameTitle": game.title, "blurb": game.blurb, "minutes": game.minutes, "art": art(game),
            "level": row["level"], "stage": row["stage"], "levelName": row["levelName"], "title": row["title"],
            "solved": row["solved"], "replay": row["replay"]}


def step_of(url):
    found = re.search(r"[?&]step=(\d+)", url or "")
    return int(found.group(1)) if found else 0


def week1_for_app(ws, game=None):
    """The website's one next action after a game, with the app screen it opens instead of a web address."""
    action = bridge.week1_action(ws, game)
    task = bridge.week1_task(ws)
    state = action["state"]
    if state in ("start", "resume") and task:
        route = f"draft:{task.pk}:{step_of(action['url'])}"
    elif state in ("ready", "revision", "blocked") and task:
        route = f"workitem:{task.pk}"
    elif state == "team":
        found = re.search(r"/(\d+)/", action["url"])
        route = f"project:{found.group(1)}" if found else "projects"
    else:
        route = "projects"
    return {"state": state, "title": action["title"], "label": action["label"], "detail": action["detail"], "route": route}


def home_block(ws):
    """The Brain Break card on the app's Home, as the website draws it on Home; None when it isn't shown."""
    if not available(ws):
        return None
    today = today_of(ws)
    return {"kind": "brainBreak", "today": today, "totals": engine.totals(ws)} if today else None


def library(ws):
    summaries = [(engine.game_summary(ws, game), game) for game in engine.games()]
    going = [engine.game_summary(ws, game) for game in engine.continuing(ws)]
    return {
        "today": today_of(ws),
        "games": [card(row, game) for row, game in summaries],
        # The website shows "Continue playing" only once there's more than one game to choose between.
        "continuing": [row for row in going if not row["mastered"]] if len(summaries) > 1 else [],
        "totals": engine.totals(ws),
        "week1": week1_for_app(ws),
        "levels": [{"level": number, "name": name, "goal": goal} for number, name, goal in catalogue.LEVELS],
    }


def level_map(ws, game_id):
    game = catalogue.game(game_id)
    if game is None or game not in engine.games():
        raise Refused(404, "This game isn't available.")
    data = engine.level_map(ws, game)
    data["game"] = card(data["game"], game)
    return data


def stage(ws, game_id, level, number, source, device):
    try:
        game, built = engine.require(ws, game_id, level, number)
    except engine.Locked as exc:
        raise Refused(403, str(exc))
    attempt = engine.open_attempt(ws, game_id, level, number, source=source, device=device)
    if source in ("email", "push", "daily"):
        once("bb_link_open", ws, "bb_stage", None, key=f"bb_link_open:{ws.pk}:{daily.today().isoformat()}:{source}",
             detail=built.key)
    data = engine.payload(game, built, attempt)
    following = engine.after(level, number, engine.skipped(game_id))
    pref = Preference.objects.filter(member=ws).first()
    data.update(
        levelName=catalogue.LEVEL_NAMES[level], already=data["best"] > 0, sound=bool(pref and pref.sound),
        next={"level": following[0], "stage": following[1], "title": catalogue.stage_of(game_id, *following).title}
        if following else None,
        rules=("Tap a tile to turn it a quarter turn. Power leaves the solar panel and passes only where two tile edges "
               "meet; the gold line shows how far it has got. Tiles with a lock can't turn. Light every building to finish.")
        if game_id == "campus" else "",
    )
    return data


def act(ws, game_id, level, number, op, body):
    try:
        moves = [int(move) for move in (body.get("moves") or [])]
        revision, seconds = int(body.get("revision", 0)), int(body.get("seconds") or 0)
    except (TypeError, ValueError):
        raise Refused(400, "Check the supplied fields.")
    try:
        if op in ("save", "restart"):
            attempt = engine.save(ws, game_id, level, number, [] if op == "restart" else moves, revision, seconds)
            return {"revision": attempt.revision, "saved": True}
        if op == "hint":
            attempt, text = engine.hint(ws, game_id, level, number, moves, revision)
            return {"revision": attempt.revision, "hints": attempt.hints, "hint": text}
        result = engine.complete(ws, game_id, level, number, moves, revision, seconds)
    except engine.Locked as exc:
        raise Refused(403, str(exc))
    except engine.Stale as exc:
        attempt = exc.attempt
        raise Refused(409, "This game was saved on another device. Carry on from there.", conflict=True,
                      attempt={"revision": attempt.revision, "moves": attempt.moves, "hints": attempt.hints} if attempt else None)
    except Invalid as exc:
        raise Refused(422, str(exc), invalid=True)
    game = catalogue.game(game_id)
    data = result.as_dict()
    if result.next:
        data["nextTitle"] = catalogue.stage_of(game_id, *result.next).title
        data["nextLevelName"] = catalogue.LEVEL_NAMES[result.next[0]]
    data["lit"] = game.topic.get("lit", "Solved!")
    data["question"] = game.topic.get("question", "")
    # As on the website: the Week 1 invitation comes with the Week 1 suggestions switch.
    data["week1"] = week1_for_app(ws, game) if engine.on(engine.SUGGEST) else None
    data["invite"] = bool(result.first and data["week1"] and data["week1"]["state"] in ("start", "resume", "ready", "revision"))
    if data["invite"]:
        once("bb_week1_invite", ws, "bb_stage", None, key=f"bb_week1_invite:{ws.pk}:{result.key}", detail=result.key)
    return data


def preferences(ws, write, post):
    pref, _made = Preference.objects.get_or_create(member=ws)
    if write:
        for name in ("email", "push", "sound"):
            if name in post:
                value = post.get(name)
                if value not in ("yes", "no"):
                    raise Refused(422, "Use yes or no.")
                setattr(pref, name, value == "yes")
        pref.save()
    return {"email": pref.email, "push": pref.push, "sound": pref.sound,
            "note": "At most one Brain Break reminder a day, and none on days you've already played."}


def dispatch(request, ws, resource, write):
    """GET brainbreak, brainbreak/preferences, brainbreak/{game}, brainbreak/{game}/{level}/{stage};
    POST brainbreak/preferences and brainbreak/{game}/{level}/{stage}/{save|hint|restart|complete}."""
    if not available(ws):
        raise Unavailable()
    parts = resource.split("/")[1:]
    if not parts:
        return library(ws)
    if parts == ["preferences"]:
        return preferences(ws, write, request.POST)
    if len(parts) == 1 and not write:
        return level_map(ws, parts[0])
    game_id, level, number = parts[0], int(parts[1]), int(parts[2])
    if len(parts) == 3 and not write:
        source = request.GET.get("from", "")
        device = "ios" if "iphone" in request.headers.get("User-Agent", "").lower() else "app"
        return stage(ws, game_id, level, number, source if source in SOURCES else "", device)
    if len(parts) == 4 and write and parts[3] in OPS:
        return act(ws, game_id, level, number, parts[3], json.loads(request.body or b"{}"))
    raise Refused(404, "Not found.")
