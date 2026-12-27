"""Follow-ups: members' posts waiting for a first reply, support items, and the 14-day responder rota.

First-reply items come from the community itself (engage.Post and the first reply by someone else, as in
engage.responders), so a reply written anywhere on DigiNorth clears its item and a staff note never does. The owner is a
hand assignment (engage.ReplyAssignment) or the agreed responder on duty. Notes and history are kept in
behaviour.FollowUp, one row per post. Support items are FollowUp rows of kind "support", resolved by hand.

Every write is permission-checked by the caller (scope.from_request), runs in a transaction, carries a client token
and is written to the audit log once: the same token twice changes nothing.
"""
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from config.engage import responders as R
from config.engage.models import Comment, Post, ReplyAssignment, Responder
from config.operations.services import audit
from config.people.models import AuditEvent

from ..models import FollowUp
from .period import local

ESCALATE, OVERDUE, WINDOW, DAYS = R.ESCALATE, R.OVERDUE, R.WINDOW, R.COVERAGE_DAYS


class Problem(Exception):
    def __init__(self, message, status=400, field="", **extra):
        super().__init__(message)
        self.message, self.status, self.field, self.extra = message, status, field, extra


def staff_choices():
    """People who can own a follow-up or a shift: staff first, then members (peers), as the reply queue offers."""
    staff, peers = R.candidates()
    return staff, peers


def name(workspace):
    return R.name_of(workspace)


def done(actor, token):
    return bool(token) and AuditEvent.objects.filter(actor=actor, token=token).exists()


def record(actor, action, target, before=None, after=None, reason="", token=None):
    try:
        with transaction.atomic():
            audit(actor, f"bi_{action}", target, before, after, reason, token)
    except IntegrityError:
        pass


def hours(delta):
    return int(delta.total_seconds() // 3600)


def waiting_label(h):
    return "Just added" if h < 1 else f"{h}h waiting"


# ---- The queue ------------------------------------------------------------------------------------------------------

def first_replies(ids, now):
    """Members' posts in the last 14 days, with their first reply by someone else (or none)."""
    posts = list(Post.objects.filter(author_id__in=ids, hidden=None, created__gte=now - WINDOW, created__lte=now)
                 .select_related("author__identity__user").defer("image").order_by("created"))
    author_of = {p.pk: p.author_id for p in posts}
    replies = {}
    for c in (Comment.objects.filter(post_id__in=list(author_of), hidden=None, created__lte=now).select_related("author")
              .order_by("created", "pk")):
        if c.author_id != author_of[c.post_id]:
            replies.setdefault(c.post_id, c)
    return posts, replies


def first_post_ids(authors):
    """Each author's first visible post, in one query."""
    firsts = {}
    for author, pk in (Post.objects.filter(author_id__in=set(authors), hidden=None).order_by("author_id", "created", "pk")
                       .values_list("author_id", "pk")):
        firsts.setdefault(author, pk)
    return firsts


def items(scope, now=None, staff=None):
    """Open and resolved follow-ups, oldest waiting first. Each item names its member, source, owner and history."""
    now = now or timezone.now()
    today = local(now).date()
    ids = scope.member_ids
    staff = staff if staff is not None else set()
    posts, replies = first_replies(ids, now)
    rows = {f.post_id: f for f in FollowUp.objects.filter(post_id__in=[p.pk for p in posts]).select_related("owner__identity__user")}
    manual = {a.post_id: a for a in ReplyAssignment.objects.filter(post_id__in=[p.pk for p in posts]).select_related("responder__identity__user")}
    first_ids = set(first_post_ids(p.author_id for p in posts).values())
    away = R.away_ids(today)
    planned = [row.person for row in R.rows_for(today, Responder.Kind.PRIMARY, (Responder.Status.PROPOSED, Responder.Status.ASKED))]
    cohorts_by_author, duty_by_cohorts = {}, {}

    def duty_for(author):
        if author.pk not in cohorts_by_author:
            cohorts_by_author[author.pk] = frozenset(R.cohorts_of(author))
        key = cohorts_by_author[author.pk]
        if key not in duty_by_cohorts:
            duty_by_cohorts[key] = (R.on_duty(today, key), R.on_duty(today, key, kind=Responder.Kind.BACKUP))
        return duty_by_cohorts[key]

    out = []
    for post in posts:
        reply = replies.get(post.pk)
        waited = (reply.created if reply else now) - post.created
        assignment = manual.get(post.pk)
        owner = assignment.responder if assignment and assignment.responder_id not in away and assignment.responder.active else None
        duty, backup = duty_for(post.author)
        via = "hand" if owner else ""
        if owner is None and duty:
            owner, via = duty[0], "rota"
        h = hours(waited)
        f = rows.get(post.pk)
        item = {
            "id": f"p{post.pk}", "kind": "first_reply", "post": post.pk, "member": post.author_id, "first": post.pk in first_ids,
            "title": " ".join(post.body.split())[:160] or "(image post)", "created": post.created.isoformat(),
            "createdLabel": f"{local(post.created).day} {local(post.created):%b · %H:%M}", "hours": h,
            "state": "resolved" if reply else ("overdue" if waited >= OVERDUE else "escalated" if waited >= ESCALATE else "new"),
            "done": bool(reply), "owner": owner.pk if owner else None, "via": via,
            "planned": planned[0].pk if (not owner and planned) else None,
            "backup": [b.pk for b in backup if not owner or b.pk != owner.pk] if waited >= ESCALATE and not reply else [],
            "note": f.note if f else "", "history": (f.history if f else [])[-12:],
            "url": reverse("community-post", args=[post.pk]),
            "reply": None,
        }
        if reply:
            item["reply"] = {"by": reply.author_id, "at": reply.created.isoformat(), "atLabel": f"{local(reply.created).day} {local(reply.created):%b · %H:%M}",
                             "hours": round((reply.created - post.created).total_seconds() / 3600, 1),
                             "staff": reply.author.identity_id in staff, "peer": reply.author_id in ids}
        out.append(item)
    for f in FollowUp.objects.filter(kind=FollowUp.Kind.SUPPORT, member_id__in=ids).select_related("owner").order_by("created"):
        waited = (f.resolved or now) - f.created
        out.append({
            "id": f"s{f.pk}", "kind": "support", "pk": f.pk, "member": f.member_id, "first": False, "title": f.subject,
            "created": f.created.isoformat(), "createdLabel": f"{local(f.created).day} {local(f.created):%b · %H:%M}", "hours": hours(waited),
            "state": "resolved" if f.status == FollowUp.Status.RESOLVED else ("overdue" if waited >= OVERDUE else "new"),
            "done": f.status == FollowUp.Status.RESOLVED, "owner": f.owner_id, "via": "hand" if f.owner_id else "",
            "planned": None, "backup": [], "note": f.note, "resolution": f.resolution, "history": f.history[-12:], "reply": None,
            "source": f.source,
        })
    return out


def summary(found):
    open_items = [i for i in found if not i["done"]]
    return {"open": len(open_items), "over24": sum(i["hours"] >= 24 for i in open_items),
            "unassigned": sum(not i["owner"] for i in open_items), "resolved": sum(i["done"] for i in found),
            "first_open": sum(i["kind"] == "first_reply" for i in open_items)}


def coverage_report(ids, start, end, now):
    """First posts made in [start, end) with a full 24-hour window, and how many had a human reply within 24 hours."""
    posts = list(Post.objects.filter(author_id__in=ids, hidden=None, created__gte=start, created__lt=end).defer("image").order_by("created"))
    firsts = first_post_ids(p.author_id for p in posts)
    posts = [p for p in posts if firsts.get(p.author_id) == p.pk]
    author_of = {p.pk: p.author_id for p in posts}
    first_reply_at = {}
    for post_id, author_id, created in (Comment.objects.filter(post_id__in=list(author_of), hidden=None).order_by("created")
                                        .values_list("post_id", "author_id", "created")):
        if author_id != author_of[post_id]:
            first_reply_at.setdefault(post_id, created)
    mature = within = young = 0
    for post in posts:
        if now - post.created < OVERDUE:
            young += 1
            continue
        mature += 1
        at = first_reply_at.get(post.pk)
        if at and at - post.created <= OVERDUE:
            within += 1
    return {"mature": mature, "within": within, "young": young}


# ---- The rota ---------------------------------------------------------------------------------------------------------

ACTIVE_STATUSES = (Responder.Status.PROPOSED, Responder.Status.ASKED, Responder.Status.CONFIRMED)


def shift(day, kind):
    rows = [r for r in R.rows_for(day, kind, ACTIVE_STATUSES) if r.cohort_id is None]
    rows.sort(key=lambda r: (r.starts != r.ends, -r.pk))      # a one-day row overrides a pattern
    return rows[0] if rows else None


def shift_in(rows, day, kind):
    """shift(), choosing from rows already loaded for a longer window."""
    rows = [r for r in rows if r.kind == kind and r.starts <= day and (r.ends is None or r.ends >= day)
            and str(day.weekday()) in r.weekdays and r.person.active]
    rows.sort(key=lambda r: (r.starts != r.ends, -r.pk))
    return rows[0] if rows else None


def rota(now=None):
    today = local(now or timezone.now()).date()
    last = today + timedelta(days=DAYS - 1)
    loaded = list(Responder.objects.filter(status__in=ACTIVE_STATUSES, cohort=None, starts__lte=last)
                  .filter(Q(ends__isnull=True) | Q(ends__gte=today)).select_related("person"))
    days = []
    for offset in range(DAYS):
        day = today + timedelta(days=offset)
        primary, backup = shift_in(loaded, day, Responder.Kind.PRIMARY), shift_in(loaded, day, Responder.Kind.BACKUP)
        p_ok, b_ok = primary is not None, backup is not None and (primary is None or backup.person_id != primary.person_id)
        agreed = bool(primary and backup and primary.status == Responder.Status.CONFIRMED and backup.status == Responder.Status.CONFIRMED and b_ok)
        days.append({"day": day.isoformat(), "label": f"{day:%a} {day.day} {day:%b}",
                     "primary": primary.person_id if primary else None, "primaryStatus": primary.status if primary else "",
                     "backup": backup.person_id if backup else None, "backupStatus": backup.status if backup else "",
                     "covered": p_ok and b_ok, "agreed": agreed})
    return {"days": days, "covered": sum(d["covered"] for d in days), "agreed": sum(d["agreed"] for d in days), "total": DAYS,
            "promise": False}


def set_shift(actor, day, kind, person, status=None, token=None):
    """Put one person on one day's primary or backup shift, splitting any pattern row that covered that day."""
    from config.accounts.models import RoleAssignment
    if done(actor, token):
        return
    with transaction.atomic():
        current = shift(day, kind)
        other = shift(day, Responder.Kind.BACKUP if kind == Responder.Kind.PRIMARY else Responder.Kind.PRIMARY)
        if person and other and other.person_id == person.pk:
            raise Problem("Choose two different responders for the primary and backup shifts.", 409, field=kind)
        before = {"person": current.person_id if current else None, "status": current.status if current else ""}
        keep = status or (current.status if current and current.person_id == (person.pk if person else None) else Responder.Status.PROPOSED)
        for row in Responder.objects.select_for_update().filter(kind=kind, cohort=None, status__in=ACTIVE_STATUSES, starts__lte=day):
            if (row.ends and row.ends < day) or str(day.weekday()) not in row.weekdays:
                continue
            split(row, day)
        if person:
            Responder.objects.create(person=person, kind=kind, weekdays=str(day.weekday()), starts=day, ends=day, status=keep,
                                     note="Set in Behavioural Intelligence", created_by=actor)
        record(actor, "rota_shift", int(day.strftime("%Y%m%d")), before, {"kind": kind, "person": person.pk if person else None, "status": keep if person else ""},
               token=token)


def split(row, day):
    """Take one day out of a responder row: shorten it, or cut it in two around the day."""
    if row.starts == day and row.ends == day:
        row.delete()
        return
    if row.starts == day:
        row.starts = day + timedelta(days=1)
        row.save(update_fields=["starts", "changed"])
        return
    if row.ends == day:
        row.ends = day - timedelta(days=1)
        row.save(update_fields=["ends", "changed"])
        return
    tail_end = row.ends
    row.ends = day - timedelta(days=1)
    row.save(update_fields=["ends", "changed"])
    Responder.objects.create(person=row.person, kind=row.kind, cohort=row.cohort, weekdays=row.weekdays, starts=day + timedelta(days=1),
                             ends=tail_end, status=row.status, note=row.note, created_by=row.created_by)


# ---- Writes -----------------------------------------------------------------------------------------------------------

def person_for(pk, allowed):
    if not pk:
        return None
    try:
        pk = int(pk)
    except (TypeError, ValueError):
        raise Problem("Choose someone from the list.", field="owner")
    found = allowed.get(pk)
    if not found:
        raise Problem("That person can't own follow-ups.", field="owner")
    return found


def allowed_people():
    staff, peers = staff_choices()
    return {p.pk: p for p in staff + peers}


def post_for(scope, post_pk):
    from config.engage import points as P
    post = P.posts_for(scope.workspace).filter(pk=post_pk, hidden=None, author_id__in=scope.member_ids).first()
    if post is None:
        raise Problem("This post is no longer visible.", 404)
    return post


def followup_row(post, actor):
    row, _ = FollowUp.objects.get_or_create(post=post, defaults={"kind": FollowUp.Kind.FIRST_REPLY, "member": post.author,
                                                                  "subject": " ".join(post.body.split())[:160], "created": post.created,
                                                                  "created_by": actor, "source": "community"})
    return row


def save_first_reply(scope, post_pk, data, token):
    actor = scope.workspace
    post = post_for(scope, post_pk)
    people = allowed_people()
    owner = person_for(data.get("owner"), people)
    note = (data.get("note") or "").strip()[:1500]
    if done(actor, token):
        return {"ok": True, "repeat": True}
    with transaction.atomic():
        row = FollowUp.objects.select_for_update().filter(post=post).first() or followup_row(post, actor)
        before = {"owner": getattr(ReplyAssignment.objects.filter(post=post).first(), "responder_id", None), "note": bool(row.note)}
        current = ReplyAssignment.objects.filter(post=post).first()
        if owner and (not current or current.responder_id != owner.pk):
            ReplyAssignment.objects.update_or_create(post=post, defaults={"responder": owner, "by": actor, "reason": "Behavioural Intelligence",
                                                                          "assigned": timezone.now()})
            row.log(actor, "assigned" if not current else "reassigned", name(owner))
        elif not owner and current:
            current.delete()
            row.log(actor, "unassigned", "")
        if note != row.note:
            row.note = note
            row.log(actor, "note", "")
        row.owner = owner
        row.save()
        record(actor, "followup_save", post.pk, before, {"owner": owner.pk if owner else None, "note": bool(note)}, token=token)
    return {"ok": True}


def reply_and_resolve(scope, post_pk, data, token):
    """Post the manager's reply in Community and resolve the item, once. If someone replied meanwhile, nothing is posted."""
    from config.engage.community import add_reply
    actor = scope.workspace
    body = (data.get("reply") or "").strip()
    if not body:
        raise Problem("Write the reply the member will see.", field="reply")
    if len(body) > 1500:
        raise Problem("Keep the reply under 1,500 characters.", field="reply")
    if data.get("confirm") not in ("yes", True, "true", "1"):
        raise Problem("Check the reply and confirm that it will be posted publicly under the member's post.", field="confirm")
    people = allowed_people()
    owner = person_for(data.get("owner"), people)
    if not owner:
        raise Problem("Choose who owns this follow-up before replying.", field="owner")
    if done(actor, token):
        return {"ok": True, "repeat": True}
    with transaction.atomic():
        post = Post.objects.select_for_update().filter(pk=post_for(scope, post_pk).pk).first()
        existing = R.first_reply(post)
        if existing:
            raise Problem(f"{name(existing.author)} replied at {local(existing.created):%H:%M} on {local(existing.created).day} {local(existing.created):%b}. "
                          "Nothing was posted. The queue has been refreshed.", 409)
        comment = add_reply(post, actor, body)
        row = FollowUp.objects.select_for_update().filter(post=post).first() or followup_row(post, actor)
        row.owner = owner
        row.status = FollowUp.Status.RESOLVED
        row.reply = comment
        row.resolved, row.resolved_by = comment.created, actor
        row.log(actor, "replied", "Reply posted in Community")
        row.save()
        if not ReplyAssignment.objects.filter(post=post).exists():
            ReplyAssignment.objects.create(post=post, responder=owner, by=actor, reason="Behavioural Intelligence")
        record(actor, "followup_reply", post.pk, {"status": "open"}, {"status": "resolved", "comment": comment.pk}, token=token)
    return {"ok": True, "comment": comment.pk}


def create_support(scope, data, token):
    actor = scope.workspace
    try:
        member = int(data.get("member") or 0)
    except (TypeError, ValueError):
        member = 0
    if member not in scope.member_ids:
        raise Problem("Choose a member.", field="member")
    subject = (data.get("subject") or "").strip()[:160]
    if not subject:
        raise Problem("Say what support could help.", field="subject")
    owner = person_for(data.get("owner"), allowed_people())
    note = (data.get("note") or "").strip()[:1500]
    if done(actor, token):
        found = FollowUp.objects.filter(member_id=member, kind=FollowUp.Kind.SUPPORT, created_by=actor).order_by("-pk").first()
        return {"ok": True, "repeat": True, "id": f"s{found.pk}" if found else None}
    with transaction.atomic():
        open_row = FollowUp.objects.select_for_update().filter(member_id=member, kind=FollowUp.Kind.SUPPORT, status=FollowUp.Status.OPEN).first()
        if open_row:
            raise Problem("This member already has an open follow-up. Open it instead of adding another.", 409, field="member", id=f"s{open_row.pk}")
        row = FollowUp(kind=FollowUp.Kind.SUPPORT, member_id=member, subject=subject, owner=owner, note=note, created_by=actor,
                       source=(data.get("source") or "")[:40])
        row.log(actor, "created", subject)
        if owner:
            row.log(actor, "assigned", name(owner))
        row.save()
        record(actor, "support_create", row.pk, None, {"member": member, "owner": owner.pk if owner else None}, token=token)
    return {"ok": True, "id": f"s{row.pk}"}


def save_support(scope, pk, data, token):
    actor = scope.workspace
    row = FollowUp.objects.filter(pk=pk, kind=FollowUp.Kind.SUPPORT, member_id__in=scope.member_ids).first()
    if row is None:
        raise Problem("This follow-up is no longer available.", 404)
    owner = person_for(data.get("owner"), allowed_people())
    note = (data.get("note") or "").strip()[:1500]
    resolution = (data.get("resolution") or "").strip()[:1500]
    op = data.get("op") or "save"
    if done(actor, token):
        return {"ok": True, "repeat": True}
    with transaction.atomic():
        row = FollowUp.objects.select_for_update().get(pk=row.pk)
        before = {"owner": row.owner_id, "status": row.status}
        if owner != row.owner:
            row.log(actor, "reassigned" if row.owner_id else "assigned", name(owner) if owner else "nobody")
            row.owner = owner
        if note != row.note:
            row.note = note
            row.log(actor, "note", "")
        if op == "resolve":
            if row.status == FollowUp.Status.RESOLVED:
                pass
            else:
                if not owner or not resolution:
                    raise Problem("Choose an owner and say how it was resolved.", field="resolution")
                row.status, row.resolution, row.resolved, row.resolved_by = FollowUp.Status.RESOLVED, resolution, timezone.now(), actor
                row.log(actor, "resolved", "")
        elif op == "reopen" and row.status == FollowUp.Status.RESOLVED:
            row.status, row.resolved, row.resolved_by = FollowUp.Status.OPEN, None, None
            row.log(actor, "reopened", "")
        elif resolution != row.resolution:
            row.resolution = resolution
        row.save()
        record(actor, f"support_{op}", row.pk, before, {"owner": row.owner_id, "status": row.status}, token=token)
    return {"ok": True}
