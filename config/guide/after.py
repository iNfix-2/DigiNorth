"""After someone finishes something, the success message points to what usually comes next.

A step on the same record is offered only when that record's own page would offer it to this person,
so the link never leads somewhere they cannot go."""
import logging

from django.urls import reverse
from django.utils.html import format_html

from config.operations import policies as p
from config.operations.details import describe

log = logging.getLogger(__name__)

# (kind, op): (a short sentence, then either ("op", label, the op on the record) or ("url", label, a function giving the address)).
NEXT = {
    ("task", "create"): ("", ("url", "Assign another task", lambda: reverse("operations:action", args=["task", "create", 0]))),
    ("task", "start"): ("When the work is ready, press Submit work on this task.", None),
    ("task", "submit"): ("", ("url", "See my other tasks", lambda: reverse("operations:index", args=["work"]))),
    ("task", "blocker"): ("It stays on the task until someone resolves it.", None),
    ("task", "review"): ("", ("url", "Review the next one", lambda: reverse("operations:index", args=["work"], query={"status": "awaiting"}))),
    ("meeting", "create"): ("", ("op", "Invite participants", "invite")),
    ("meeting", "attendance"): ("", ("op", "Record a decision", "decision")),
    ("meeting", "register"): ("The time, place and joining link are on this page.", None),
    ("cohort", "create"): ("", ("op", "Enroll members", "enroll")),
    ("cohort", "enroll"): ("", ("op", "Enroll another member", "enroll")),
    ("catalog", "apply"): ("", ("url", "See my programs", lambda: reverse("operations:index", args=["programs"]))),
    ("project", "create"): ("", ("op", "Add your team", "team")),
    ("idea", "convert"): ("", ("op", "Add the team", "team")),
    ("project", "team"): ("", ("op", "Add a milestone", "milestone")),
    ("resource", "create"): ("", ("url", "Add another resource", lambda: reverse("operations:action", args=["resource", "create", 0]))),
}


def with_next(workspace, kind, op, record_kind, record, done):
    """The success message, with one sentence and one link to what usually comes next when there is one."""
    plan = NEXT.get((kind, op))
    if not plan:
        return done
    text, step = plan
    try:
        link = None
        if step and step[0] == "url":
            link = (step[1], step[2]())
        elif step and record is not None and record_kind in p.KINDS:
            wanted = reverse("operations:action", args=[record_kind, step[2], record.pk])
            if any(url == wanted for _label, url in describe(workspace, record_kind, record)["actions"]):
                link = (step[1], wanted)
    except Exception:  # The work is already saved: a missing hint must never turn that into an error page.
        log.exception("Could not work out the next step after %s %s", kind, op)
        link = None
    sentence = f"{done} {text}".strip()
    if link:
        return format_html('{} <a class="message-next" href="{}">{}</a>', sentence, link[1], link[0])
    return sentence
