"""Reporting, blocking and asking for an account to be deleted. Google Play and the App Store require all three.

Reports and deletion requests arrive in the shared DigiNorth inbox, like problem reports, so the team can reply from Mail.
"""
from datetime import timedelta
from uuid import uuid4

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from config.accounts.models import Role
from config.behaviour.models import Event
from config.behaviour.record import once

from .models import Block, DeviceSession

REASONS = {
    "harassment": "Bullying or harassment",
    "hate": "Hate or discrimination",
    "sexual": "Sexual content",
    "child": "Harm to a child",
    "violence": "Violence or self-harm",
    "scam": "Scam or spam",
    "private": "Shares private information",
    "other": "Something else",
}
REPORTS_PER_HOUR = 20


def between(viewer, path):
    """Rows whose author (at this path to an identity) and viewer have a block between them, either way round."""
    pair = Q(blocker=viewer.identity_id, blocked=OuterRef(path)) | Q(blocker=OuterRef(path), blocked=viewer.identity_id)
    return Exists(Block.objects.filter(pair))


def apart(rows, viewer, path="author__identity_id"):
    """Without what these two would show each other. Management sees everything, to be able to act on reports."""
    return rows if viewer.role == Role.MANAGEMENT else rows.exclude(between(viewer, path))


def blocked_pair(one, two):
    return Block.objects.filter(
        Q(blocker=one.identity_id, blocked=two.identity_id) | Q(blocker=two.identity_id, blocked=one.identity_id)
    ).exists()


def find(ws, kind, pk):
    """(the other person, the words in question, where it is) for something this member can see."""
    from config.engage import points
    from config.engage.models import Comment
    from config.learning import services as learn
    from config.learning.models import Mentorship

    if kind == "post":
        row = points.posts_for(ws).select_related("author__identity__user").get(pk=pk)
        return row.author, row.body, f"Community post {row.pk}"
    if kind == "comment":
        row = apart(Comment.objects.filter(hidden=None, post__in=points.posts_for(ws)), ws).select_related(
            "author__identity__user").get(pk=pk)
        return row.author, row.body, f"Reply {row.pk} on Community post {row.post_id}"
    match = Mentorship.objects.filter(Q(mentor=ws) | Q(learner=ws)).select_related(
        "mentor__identity__user", "learner__identity__user").get(pk=pk)
    return learn.other(match, ws), "", f"Mentorship {match.pk}"


def post_to_inbox(identity, subject, body):
    from config.operations.mail_delivery import ADDRESS
    from config.operations.models import SharedMail

    SharedMail.objects.create(key=uuid4(), folder="inbox", address=identity.email, recipients=[ADDRESS],
                              subject=subject[:255], body=body)


def report(ws, d, refuse):
    from config.engage import points

    reason = REASONS.get(d.get("reason", ""))
    refuse(reason, "Choose what is wrong.", 422)
    details = d.get("details", "").strip()
    refuse(len(details) <= 1000, "Keep the details under 1,000 characters.", 422)
    person, words, where = find(ws, d.get("kind", ""), int(d["id"]))
    refuse(person.pk != ws.pk, "This is your own.", 422)
    recent = Event.objects.filter(kind="safety_report", workspace=ws, at__gte=timezone.now() - timedelta(hours=1))
    refuse(recent.count() < REPORTS_PER_HOUR, "Please wait before sending more reports.", 429)
    body = (f"{points.name_of(ws)} reported {points.name_of(person)} <{person.identity.email}> from the phone app.\n\n"
            f"Reason: {reason}\nWhere: {where}\n")
    if details:
        body += f"\nWhat they said:\n{details}\n"
    if words:
        body += f"\nThe reported text:\n{words[:3000]}\n"
    urgent = "URGENT: " if d["reason"] in ("child", "violence") else ""
    post_to_inbox(ws.identity, f"{urgent}Report from a member: {reason}", body)
    once("safety_report", ws, d["kind"][:20], int(d["id"]), detail=d["reason"])
    return {}


def block(ws, d, refuse):
    from config.learning import services as learn
    from config.learning.models import Mentorship

    person, _words, _where = find(ws, d.get("kind", ""), int(d["id"]))
    refuse(person.identity_id != ws.identity_id, "This is your own.", 422)
    refuse(person.role != Role.MANAGEMENT, "The DigiNorth team can't be blocked. You can report this instead.", 422)
    Block.objects.get_or_create(blocker_id=ws.identity_id, blocked_id=person.identity_id)
    # No name or reason in the ending: the other person isn't told they were blocked.
    for match in Mentorship.objects.filter(
        Q(mentor=ws, learner__identity=person.identity_id) | Q(learner=ws, mentor__identity=person.identity_id)):
        if match.is_open:
            learn.end(ws, match)
    return {}


def blocks(ws):
    rows = Block.objects.filter(blocker=ws.identity_id).select_related("blocked__user").order_by("-created")
    return {"items": [{"id": row.pk, "name": row.blocked.user.get_full_name() or "Member"} for row in rows]}


def unblock(ws, d):
    Block.objects.filter(blocker=ws.identity_id, pk=int(d["id"])).delete()
    return {}


def delete_account(user, d, refuse):
    """Ask the team to delete the account and its data, and sign every phone out now."""
    from config.accounts.models import EmailIdentity

    refuse(d.get("confirm") == "yes", "Confirm that you want your account deleted.", 422)
    identity = EmailIdentity.objects.get(user=user)
    asked = Event.objects.filter(kind="account_delete", object_type="user", object_id=user.pk,
                                 at__gte=timezone.now() - timedelta(days=1)).exists()
    if not asked:
        reason = d.get("reason", "").strip()[:1000]
        post_to_inbox(identity, "ACTION NEEDED: delete my account",
                      f"{user.get_full_name() or identity.email} <{identity.email}> asked in the phone app for their DigiNorth "
                      f"account and data to be deleted.\n\nSigned in as user {user.pk}, so the request is theirs.\n"
                      + (f"\nReason: {reason}\n" if reason else ""))
        once("account_delete", None, "user", user.pk)
    DeviceSession.objects.filter(user=user).delete()
    return {}
