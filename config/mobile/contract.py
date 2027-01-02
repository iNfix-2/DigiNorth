"""Generate a machine-readable contract for the bundled client."""

import json
from pathlib import Path

READ = {
    "live": "Active lessons for this member workspace. Optional room query returns a short-lived viewer token.",
    "registration": "Current start form schema, choices and consent",
    "me": "Identity, active member spaces, intake and mentoring capabilities, the capabilities this server accepted, the switches the app uses, and which phones (android, ios) this server can send alerts to",
    "sessions": "Own signed-in devices and expiry dates",
    "application": "Current application section or submitted receipt",
    "application/{step}": "Authorised section, saved values, version and attachment policy",
    "home": "Django next action, onboarding requirements and unread count; with X-DN-Supports home_blocks, the website's Home as typed blocks",
    "profile": "Editable fields and current values",
    "work": "Assigned tasks with status, due time and, for Week 1, what it asks and why to start now",
    "questions/{id}": "Visible starter question, team and own answer",
    "work/{id}": "Private draft, parts, sentence starters, Week 1 examples, latest feedback and who wrote it, and preview",
    "work/{id}/feedback": "Eligible recipients and requested extracts",
    "feedback": "Incoming requests for feedback addressed to this workspace",
    "learning": "Track choices, plan, approved steps, progress, mentor status",
    "mentorships": "Active relationships and invitations addressed to this mentor",
    "mentorships/{id}": "Authorised conversation and WAT meeting",
    "mentorships/{id}/pulse": "Mark that changes with the conversation, for frequent checks while it is open",
    "posts": "Newest 15 visible posts, optional before cursor. Builds that send feed_filters in X-DN-Supports get the "
    "website's feed instead: show (foryou, answer, projects, challenges, all, mine) and page, pinned posts first, "
    "filters, thin, starter, starters and projects for the composer",
    "posts/{id}": "Thread including visible replies, cheer state and picture availability; with feed_filters also "
    "replyStarters and, per reply, when, useful and canMarkUseful",
    "posts/{id}/picture": "JPEG attached to a visible post, optional size=thumb for a bounded feed preview",
    "projects": "Openings, follow state, assigned teams and pending decisions. Builds that send project_start in "
    "X-DN-Supports also get the website's catalogue for tab (all, for-you, teams, saved): tabs, tiles, empty, lead, "
    "waiting, canStart and roles",
    "projects/{id}": "The website's project page, for builds that send team_space: state, first task, latest update, "
    "the team, the team space (to-dos, team updates, invitations, links) and requests waiting for whoever answers them",
    "reviews": "Pending revisions assigned to this reviewer, including earlier versions",
    "studio/{id}": "Own contribution to a project with active membership",
    "showcase/{id}": "Public subset of an approved and shared contribution",
    "notices": "Latest 50 personal notices and authorised destinations",
    "ideas": "Own ideas",
    "blocks": "People this member blocked",
    "events": "Upcoming accessible meetings",
    "brainbreak": "With brain_break, for members who can play: today's puzzle, the game library with stars and the "
    "current stage, continuing games, totals, the Week 1 next step (with the app screen it opens) and the level names",
    "brainbreak/preferences": "With brain_break: Brain Break reminder email and push, and game sound",
    "brainbreak/{game}": "With brain_break: a game's level map, stage by stage, with stars and which stages are open",
    "brainbreak/{game}/{level}/{stage}": "With brain_break: an open stage, its board and the member's saved moves, revision "
    "and hints, the next stage and the rules; optional from (push, home, library, map, result, next, daily, email)",
}
WRITE = {
    "activate": "email token password1 password2 platform confirm",
    "link": "email token platform confirm",
    "login": "email password platform",
    "registration": "full_name email phone whatsapp? institution field current_status current_status_other? consent",
    "logout": "",
    "device": "token",
    "activity": "page device?",
    "activity/{id}": "seconds",
    "problem": "page message version?",
    "alerts/ask": "moment answer",
    "sessions": "id",
    "profile": "first_name last_name",
    "application/{step}": "version skip? confirm? attachment64?",
    "onboarding/{id}": "version confirm",
    "home/about": "key op? choice*",
    "home/first": "who? area? do?",
    "home/hello": "body wish? first_step?",
    "home/hello-skip": "",
    "work/{id}/save": "version",
    "work/{id}/first": "who why audience",
    "questions/{id}": "choice? text?",
    "work/{id}/share": "version confirm",
    "work/{id}/submit": "version confirm",
    "work/{id}/feedback": "version recipient extract question",
    "feedback/{id}": "reply",
    "learning/plan": "track level hours goal?",
    "learning/complete": "step note? knew? share? match?",
    "learning/ask": "goal topic? when",
    "learning/withdraw": "request",
    "learning/pause": "paused",
    "learning/invite": "accept topics? availability? about? capacity?",
    "mentorships/{id}/answer": "decision reason?",
    "mentorships/{id}/entry": "kind body",
    "mentorships/{id}/meeting": "when where?",
    "mentorships/{id}/end": "reason?",
    "posts": "kind body link? project? starter? wish? first_step?",
    "posts/{id}/reply": "body",
    "posts/{id}/cheer": "on",
    "posts/{id}/useful": "comment on",
    "posts/{id}/mute": "on",
    "posts/{id}/delete": "",
    "posts/{id}/delete-reply": "comment",
    "projects/{id}/answer": "question choice? text?",
    "projects/{id}/follow": "on",
    "projects/{id}/ask": "message?",
    "projects/{id}/withdraw": "",
    "projects/{id}/accept": "request",
    "projects/{id}/decline": "request",
    "projects/start": "title about roles* looking_for? link?",
    "projects/{id}/team": "op title? owner? todo? member? message? answer? repository? demo_url?",
    "projects/{id}/save": "on",
    "projects/{id}/dismiss": "",
    "studio/{id}/research": "version need finding criterion",
    "studio/{id}/build": "version from? to? time0? time1? time2? time3? report?",
    "studio/{id}/test": "version check",
    "studio/{id}/submit": "version confirm summary",
    "studio/{id}/finish": "version reflection",
    "studio/{id}/visibility": "version publish",
    "reviews/{id}/approve": "feedback",
    "reviews/{id}/changes": "feedback",
    "notices/{id}": "",
    "ideas": "title problem solution",
    "report": "kind id reason details?",
    "block": "kind id",
    "unblock": "id",
    "account/delete": "confirm reason?",
    "events/{id}": "attend",
    "brainbreak/preferences": "email? push? sound?",
    "brainbreak/{game}/{level}/{stage}/{op}": "revision moves* seconds?",
}


def contract():
    doc = {
        "openapi": "3.0.3",
        "info": {"title": "DigiNorth mobile lab", "version": "1.0.0"},
        "servers": [{"url": "/api/mobile/v1"}],
        "security": [{"device": []}],
        "components": {
            "securitySchemes": {"device": {"type": "http", "scheme": "bearer"}},
            "responses": {
                "Result": {
                    "description": "Server receipt or resource",
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["ok", "at"],
                                "properties": {
                                    "ok": {"type": "boolean"},
                                    "at": {"type": "string", "format": "date-time"},
                                    "replayed": {"type": "boolean"},
                                },
                                "additionalProperties": True,
                            }
                        }
                    },
                },
                "Error": {
                    "description": "400 invalid input, 401 expired, 403 forbidden, 404 unavailable, 409 conflict, 413 too large, 422 invalid fields, 429 throttled",
                    "content": {
                        "application/json": {
                            "example": {
                                "ok": False,
                                "error": "Check your answers.",
                                "fields": {"goal": ["This field is required."]},
                            }
                        }
                    },
                },
            },
        },
        "paths": {},
    }
    for method, table in (("get", READ), ("post", WRITE)):
        for path, description in table.items():
            params = []
            kinds = {"id": {"type": "integer"}, "step": {"type": "string"},
                     "game": {"type": "string", "pattern": "^[a-z][a-z0-9]{1,23}$"},
                     "level": {"type": "integer", "minimum": 1, "maximum": 5},
                     "stage": {"type": "integer", "minimum": 1, "maximum": 5},
                     "op": {"type": "string", "enum": ["save", "hint", "restart", "complete"]}}
            for key, kind in kinds.items():
                if "{" + key + "}" in path:
                    params.append({"name": key, "in": "path", "required": True, "schema": kind})
            if method == "get" and path == "projects":
                params.append(
                    {"name": "tab", "in": "query", "schema": {"type": "string"},
                     "description": "With project_start: all (default), for-you, teams or saved"}
                )
            if method == "get" and path == "brainbreak/{game}/{level}/{stage}":
                params.append(
                    {"name": "from", "in": "query", "schema": {"type": "string"},
                     "description": "Where the member came from: push, home, library, map, result, next, daily or email"}
                )
            if method == "get" and path == "posts":
                params.append(
                    {"name": "before", "in": "query", "schema": {"type": "integer"}}
                )
                params.append(
                    {"name": "show", "in": "query", "schema": {"type": "string"},
                     "description": "With feed_filters: foryou (default), answer, projects, challenges, all or mine"}
                )
                params.append(
                    {"name": "page", "in": "query", "schema": {"type": "integer"},
                     "description": "With feed_filters: page of 15, newest first"}
                )
            public = path in ("login", "registration", "activate", "link")
            if not public:
                params.append(
                    {
                        "name": "X-Workspace",
                        "in": "header",
                        "schema": {"type": "integer"},
                    }
                )
            if not public:
                params.append(
                    {
                        "name": "X-DN-Supports",
                        "in": "header",
                        "schema": {"type": "string"},
                        "description": "What this app build can draw, comma separated, e.g. home_blocks,first_win,say_hello. "
                        "Older builds send none and keep the earlier screens.",
                    }
                )
            operation = {
                "parameters": params,
                "responses": {
                    "200": {"$ref": "#/components/responses/Result"},
                    "default": {"$ref": "#/components/responses/Error"},
                },
            }
            if method == "get" and path == "mentorships/{id}":
                params.append({
                    "name": "revision",
                    "in": "query",
                    "schema": {"type": "string"},
                    "description": "Previous conversation revision. If unchanged, the result omits entries and sets unchanged to true.",
                })
            if public:
                operation["security"] = []
            if method == "post":
                if not public and path not in (
                    "sessions", "device", "logout", "activity", "activity/{id}", "problem", "alerts/ask"
                ):
                    params.append(
                        {
                            "name": "Idempotency-Key",
                            "in": "header",
                            "required": True,
                            "schema": {"type": "string", "format": "uuid"},
                        }
                    )
                fields = description.split()
                # name? is optional; name* is an optional list of strings.
                schema = {
                    "type": "object",
                    "properties": {
                        f.rstrip("?*"): {"type": "array", "items": {"type": "string"}} if f.endswith("*") else {"type": "string"}
                        for f in fields
                    },
                    "additionalProperties": True,
                }
                required = [f for f in fields if not f.endswith(("?", "*"))]
                if required:
                    schema["required"] = required
                operation["requestBody"] = {
                    "content": {"application/json": {"schema": schema}}
                }
                operation["summary"] = "Save " + path
            else:
                operation["summary"] = description
            doc["paths"].setdefault("/" + path, {})[method] = operation
    return doc


if __name__ == "__main__":
    Path(__file__).with_name("openapi.json").write_text(
        json.dumps(contract(), indent=2) + "\n", encoding="utf8"
    )
