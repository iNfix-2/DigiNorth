"""Sending: check a message, put one email per person in the queue, send them, and keep the outcome of each.

The rules this keeps:
- What the sender reviewed is what goes out. If the people or the message changed after the review, sending stops
  and the review shows again.
- Pressing Send twice sends once. Each email carries its own request key, so the mail service also drops repeats.
- A scheduled message checks its groups again when it is time. People who no longer belong (for example, they
  submitted the task) are skipped. Nobody new is ever added.
- Only failed emails are retried. When we cannot tell whether an email went, the retry reuses its request key,
  so the person still gets it once.
"""
import base64
import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import timedelta
from uuid import UUID

import resend
from django.conf import settings
from django.db import connection, transaction
from django.db.models import Count, Q
from django.utils import timezone

from config.accounts.models import EmailIdentity

from . import mail_fields as F
from .mail_audience import Audience, Person
from .mail_html import absolute, clean, outgoing, wrap
from .models import MailDelivery, MailFile, SharedMail

log = logging.getLogger(__name__)
ADDRESS = "admin@diginorth.net"
SENDER = f"DigiNorth <{ADDRESS}>"
CONVERSATION_LIMIT = 50
CONFIRM_FROM = 100
ATTACHMENT_LIMIT = 20 * 1024 * 1024
PERSONAL = {"person", "application", "task"}
S = MailDelivery.Status


def allowed(actor):
    """Only ecosystem management may use the shared mailbox. Checked again before anything is sent."""
    return bool(actor and actor.active and actor.role == "management" and actor.scope == "ecosystem"
                and not actor.identity.development_only and actor.identity.user.is_active)


def recipients_of(compose):
    data = (compose or {}).get("recipients") or {}
    return {name: [str(token) for token in (data.get(name) or [])] for name in ("to", "cc", "bcc")}


def body_text_of(html):
    from .shared_mail import body_text
    return body_text(html)


@dataclass
class Plan:
    """Everything the review shows, and what sending will do."""
    audience: Audience
    individual: bool
    reason: str
    needed: set
    issues: list = field(default_factory=list)
    problems: list = field(default_factory=list)
    values: dict = field(default_factory=dict)
    shared: dict = field(default_factory=dict)
    needs_confirm: str = ""
    fingerprint: str = ""
    files: list = field(default_factory=list)

    @property
    def blocked(self):
        return bool(self.problems or self.issues or self.audience.invalid)

    def report(self, people=500):
        a = self.audience
        return {
            "mode": "individual" if self.individual else "conversation", "reason": self.reason, "total": a.total(),
            "emails": a.total() if self.individual else (1 if a.total() else 0),
            "duplicates": a.duplicates, "excluded": a.excluded, "invalid": a.invalid, "groups": a.groups,
            "issues": self.issues, "problems": self.problems, "needs_confirm": self.needs_confirm, "fingerprint": self.fingerprint,
            "people": [{"email": p.email, "name": p.name, "field": a.where[p.email]} for p in list(a.people.values())[:people]],
            "files": self.files, "fields": sorted(self.needed),
        }


def plan(mail, actor):
    """Check a draft for sending: who gets it, whether each copy is complete, and what still needs the sender's attention."""
    compose = mail.compose or {}
    audience = Audience(actor, recipients_of(compose), compose.get("exclude") or [])
    subject = F.subject_tokens(mail.subject)
    needed = F.used(mail.html, subject)
    personal = {name for name in needed if name in F.FIELDS and (F.FIELDS[name][0] in PERSONAL
                                                                 or (F.FIELDS[name][0] == "cohort" and not (compose.get("records") or {}).get("cohort")))}
    individual, reason = bool(compose.get("individual", True)), ""
    if audience.has_groups:
        individual, reason = True, "groups"
    elif personal:
        individual, reason = True, "personal"
    elif audience.total() > CONVERSATION_LIMIT:
        individual, reason = True, "size"
    result = Plan(audience, individual, reason, needed)
    if not audience.total():
        result.problems.append("Add at least one recipient.")
    if not subject.strip():
        result.problems.append("Add a subject.")
    if not body_text_of(outgoing(mail.html)).strip() and "<img" not in mail.html:
        result.problems.append("Write a message.")
    for name in F.unknown(needed):
        result.problems.append("{{%s}} is not a DigiNorth field. Remove it or choose a field from the list." % name)
    files = list(MailFile.objects.filter(mail=mail, inline=False).order_by("pk"))
    if any(not f.complete for f in files):
        result.problems.append("Wait for the files to finish uploading.")
    if sum(f.size for f in files) > ATTACHMENT_LIMIT:
        result.problems.append("Attachments add up to more than 20 MB. Remove some or share a link instead.")
    result.files = [{"key": str(f.key), "name": f.filename, "size": f.size} for f in files]
    people = list(audience.people.values())
    resolver = F.Resolver(actor, compose)
    resolver.prepare(people, needed)
    problems = {}
    if individual:
        for person in people:
            values, missing = resolver.values(person, needed)
            result.values[person.email] = values
            for name, problem in missing.items():
                problems.setdefault((name, problem), []).append(person)
    else:
        merged = Person(email=people[0].email if people else "", name="")
        for person in people:
            for category, ids in person.via.items():
                for pk in ids:
                    merged.reached(category, pk)
        result.shared, missing = resolver.values(merged, needed)
        for name, problem in missing.items():
            problems.setdefault((name, problem), []).append(merged)
    for (name, problem), who in sorted(problems.items()):
        result.issues.append({"field": name, "label": F.LABELS[name], "problem": problem, "count": len(who),
                              "people": [{"email": p.email, "name": p.name} for p in who[:50]]})
    tokens = [token for tokens in recipients_of(compose).values() for token in tokens]
    if "all" in tokens or any(t.startswith(("members:", "staff")) for t in tokens):
        result.needs_confirm = f"Yes, send this to all {audience.total()} people in the groups I chose"
    elif individual and audience.total() >= CONFIRM_FROM:
        result.needs_confirm = f"Yes, send {audience.total()} individual emails"
    digest = {"people": sorted(audience.people), "where": audience.where if not individual else {}, "subject": subject, "html": mail.html,
              "individual": individual, "files": [f["key"] for f in result.files], "records": compose.get("records") or {},
              "fallbacks": compose.get("fallbacks") or {}, "design": compose.get("design") or {}}
    result.fingerprint = hashlib.sha256(json.dumps(digest, sort_keys=True, default=str).encode()).hexdigest()[:32]
    return result


def compose_copy(mail, values):
    """One person's email: subject, designed HTML and plain words, with their details filled in."""
    subject = F.fill_text(F.subject_tokens(mail.subject), values).strip()[:255]
    body = absolute(F.fill_html(outgoing(clean(mail.html)), values), F.origin())
    html = wrap(body, (mail.compose or {}).get("design"), subject)
    return subject, html, body_text_of(body)


def preview(mail, actor, email=""):
    """What one person will receive. Shown in Compose before anything is sent."""
    result = plan(mail, actor)
    people = list(result.audience.people.values())
    if result.individual:
        person = result.audience.people.get(email.lower()) if email else None
        person = person or (people[0] if people else None)
        values = result.values.get(person.email, {}) if person else {}
        to = [f"{person.name} <{person.email}>" if person.name else person.email] if person else []
        index = people.index(person) + 1 if person else 0
        missing = [issue["label"] for issue in result.issues if person and any(p["email"] == person.email for p in issue["people"])]
    else:
        values, person, index, missing = result.shared, None, 1, [issue["label"] for issue in result.issues]
        to = result.audience.addresses("to")
    for name in result.needed:
        if not values.get(name) and name in F.LABELS:
            values = {**values, name: "[" + F.LABELS[name] + "]"}
    subject, html, text = compose_copy(mail, values)
    return {"subject": subject, "html": html, "text": text, "to": to, "from": SENDER, "index": index, "of": len(people) if result.individual else 1,
            "email": person.email if person else "", "missing": missing, "mode": "individual" if result.individual else "conversation",
            "cc": [] if result.individual else result.audience.addresses("cc"), "people": [{"email": p.email, "name": p.name} for p in people[:500]]}


class Changed(Exception):
    def __init__(self, result):
        self.result = result


class Blocked(Exception):
    def __init__(self, result):
        self.result = result


class NeedsConfirmation(Exception):
    def __init__(self, result):
        self.result = result


def queue(mail_id, actor, fingerprint, when=None, confirmed=False):
    """Put a reviewed draft in the queue: now, or at a set time. Returns the message, which is never queued twice."""
    with transaction.atomic():
        mail = SharedMail.objects.select_for_update().get(pk=mail_id)
        if mail.folder != "drafts":
            return mail, False
        result = plan(mail, actor)
        if result.fingerprint != fingerprint:
            raise Changed(result)
        if result.blocked:
            raise Blocked(result)
        if result.needs_confirm and not confirmed:
            raise NeedsConfirmation(result)
        now = timezone.now()
        status = S.SCHEDULED if when else S.QUEUED
        due = when or now
        audience = result.audience
        if result.individual:
            MailDelivery.objects.bulk_create([
                MailDelivery(mail=mail, email=p.email, name=p.name[:200], identity_id=p.identity_id, context=p.via, status=status, due=due)
                for p in audience.people.values()], batch_size=500)
            mail.recipients, mail.cc, mail.bcc = list(audience.people), [], []
        else:
            MailDelivery.objects.create(mail=mail, email="", name="Everyone on this message", status=status, due=due)
            mail.recipients, mail.cc, mail.bcc = audience.addresses("to"), audience.addresses("cc"), audience.addresses("bcc")
        mail.address = next(iter(audience.people), "")[:320]
        mail.individual = result.individual
        mail.subject = F.subject_tokens(mail.subject)[:255]
        mail.body = body_text_of(outgoing(mail.html))
        mail.scheduled = when
        mail.workspace = actor
        mail.folder = "scheduled" if when else "outbox"
        mail.compose = {**(mail.compose or {}), "summary": summary(audience), "fingerprint": fingerprint}
        thread = (mail.compose or {}).get("thread")
        if thread:
            try:
                mail.thread = UUID(str(thread))
            except ValueError:
                pass
        mail.unread = False
        mail.save()
    if not when:
        kick()
    return mail, True


def summary(audience):
    """How a sent message describes who it went to: the groups by name, then the people."""
    labels = [g["label"] if g["kind"] != "group" else f"{g['label']} ({g['detail'][:1].lower()}{g['detail'][1:]})" if g["detail"] else g["label"] for g in audience.groups]
    return {"label": ", ".join(labels[:3]) + (f" and {len(labels) - 3} more" if len(labels) > 3 else ""), "total": audience.total()}


def recheck(mail):
    """Just before a scheduled message goes out: the sender must still have access, and each person must still belong."""
    actor = mail.workspace
    waiting = mail.deliveries.filter(status=S.SCHEDULED)
    if not allowed(actor):
        waiting.update(status=S.SKIPPED, reason="The sender no longer has access to the shared mailbox.")
        return
    if mail.individual:
        still = set(Audience(actor, recipients_of(mail.compose), (mail.compose or {}).get("exclude") or []).people)
        waiting.exclude(email__in=still).update(status=S.SKIPPED, reason="No longer in the group when it was time to send.")
    mail.deliveries.filter(status=S.SCHEDULED).update(status=S.QUEUED)


def start_due_schedules(now):
    for mail in SharedMail.objects.filter(folder="scheduled", deliveries__status=S.SCHEDULED, deliveries__due__lte=now).distinct().select_related("workspace__identity__user"):
        with transaction.atomic():
            locked = SharedMail.objects.select_for_update().filter(pk=mail.pk, folder="scheduled").first()
            if not locked:
                continue
            recheck(mail)
            SharedMail.objects.filter(pk=mail.pk).update(folder="outbox")


def attachments_of(mail, cache):
    if mail.pk not in cache:
        cache[mail.pk] = [{"filename": f.filename, "content": base64.b64encode(f.read()).decode()}
                          for f in MailFile.objects.filter(mail=mail, inline=False).order_by("pk")]
        if mail.filename and mail.attachment:
            cache[mail.pk].append({"filename": mail.filename, "content": base64.b64encode(bytes(mail.attachment)).decode()})
    return cache[mail.pk]


def person_of(delivery):
    person = Person(email=delivery.email, name=delivery.name, identity_id=delivery.identity_id, via=delivery.context or {})
    if delivery.identity_id:
        identity = EmailIdentity.objects.filter(pk=delivery.identity_id).select_related("user").first()
        if identity:
            person.first, person.last, person.name = identity.user.first_name, identity.user.last_name, identity.user.get_full_name() or delivery.name
    return person


def payload_for(delivery, mail, resolver, needed, shared):
    if mail.individual:
        person = person_of(delivery)
        values, missing = resolver.values(person, needed)
        if missing:
            return None, "Missing " + ", ".join(F.LABELS[name].lower() for name in missing) + " when it was time to send."
        to = [f"{person.name} <{person.email}>" if person.name and "<" not in person.name else person.email]
        headers = {"Message-ID": f"<{delivery.key}@diginorth.net>"}
    else:
        values = shared
        to = mail.recipients or [mail.address]
        headers = {"Message-ID": f"<{mail.key}@diginorth.net>"}
        parent = (mail.compose or {}).get("in_reply_to")
        if parent:
            headers |= {"In-Reply-To": parent, "References": parent}
    subject, html, text = compose_copy(mail, values)
    payload = {"from": SENDER, "reply_to": ADDRESS, "to": to, "subject": subject, "html": html, "text": text, "headers": headers}
    if not mail.individual:
        for name in ("cc", "bcc"):
            if getattr(mail, name):
                payload[name] = getattr(mail, name)
    from .campaigns import add_tracking
    return payload, add_tracking(delivery, payload)


def record(delivery, **values):
    MailDelivery.objects.filter(pk=delivery.pk).update(**values)


def send_one(delivery, mail, resolver, needed, shared, files):
    payload, problem = payload_for(delivery, mail, resolver, needed, shared)
    if problem:
        record(delivery, status=S.SKIPPED, reason=problem, claimed=None)
        return
    attachments = attachments_of(mail, files)
    if attachments:
        payload["attachments"] = attachments
    resend.api_key = settings.RESEND_API_KEY
    now = timezone.now()
    try:
        receipt = resend.Emails.send(payload, {"idempotency_key": f"dn-mail-{delivery.key}-{delivery.attempt}"})
    except resend.exceptions.ResendError as error:
        code, kind = str(error.code), getattr(error, "error_type", "")
        tries = delivery.tries + 1
        if code in ("400", "422"):
            record(delivery, status=S.FAILED, uncertain=False, reason=f"The mail service refused it: {error.message}"[:300], tries=tries, claimed=None)
        elif code == "409" and kind == "invalid_idempotent_request":
            record(delivery, status=S.SENT, reason="Sent by an earlier attempt.", tries=tries, claimed=None, sent_at=now, subject=payload["subject"])
        elif code in ("401", "403"):
            wait = now + timedelta(minutes=10)
            final = tries >= 6
            record(delivery, status=S.FAILED if final else S.QUEUED, uncertain=False, next_try=None if final else wait, tries=tries, claimed=None,
                   reason="Mail sending is not set up correctly. Ask the site administrator to check the mail key.")
        else:
            final = tries >= (10 if code == "429" else 6)
            wait = now + timedelta(seconds=60 if code == "429" else min(1800, 30 * 2 ** tries))
            record(delivery, status=S.FAILED if final else S.QUEUED, uncertain=True, next_try=None if final else wait, tries=tries, claimed=None,
                   reason=("The mail service is busy. Trying again shortly." if code == "429" else "We could not confirm that this was sent. Trying again.")
                   if not final else "We could not confirm that this was sent.")
        return
    except Exception:
        log.exception("Shared mail delivery %s could not be sent", delivery.pk)
        tries = delivery.tries + 1
        final = tries >= 6
        record(delivery, status=S.FAILED if final else S.QUEUED, uncertain=True, tries=tries, claimed=None,
               next_try=None if final else now + timedelta(seconds=min(1800, 30 * 2 ** tries)), reason="We could not confirm that this was sent.")
        return
    record(delivery, status=S.SENT, provider_id=str(receipt.get("id", ""))[:100], sent_at=now, subject=payload["subject"], reason="",
           uncertain=False, tries=delivery.tries + 1, claimed=None)
    from .campaigns import captured_receipt
    captured_receipt(receipt.get("id"))
    if not mail.individual:
        SharedMail.objects.filter(pk=mail.pk).update(internet_id=payload["headers"]["Message-ID"], provider_id=str(receipt.get("id", ""))[:100])


def finish(mail_ids):
    """A message leaves the Outbox for Sent once nothing is waiting and at least one email went."""
    for mail_id in mail_ids:
        counts = dict(MailDelivery.objects.filter(mail_id=mail_id).values_list("status").annotate(total=Count("pk")).order_by())
        waiting = sum(counts.get(s, 0) for s in MailDelivery.WAITING)
        sent = sum(counts.get(s, 0) for s in MailDelivery.DONE) + counts.get(S.BOUNCED, 0)
        if not waiting and sent:
            SharedMail.objects.filter(pk=mail_id, folder="outbox").update(folder="sent")


def process(limit=500, seconds=540, mail_id=None):
    """Send what is due. Safe to run in several places at once: each email is claimed before it is sent."""
    if not settings.RESEND_API_KEY:
        return 0
    started = time.monotonic()
    now = timezone.now()
    MailDelivery.objects.filter(status=S.SENDING, claimed__lt=now - timedelta(minutes=10)).update(status=S.QUEUED, uncertain=True, claimed=None)
    start_due_schedules(now)
    due = MailDelivery.objects.filter(status=S.QUEUED, due__lte=now).filter(Q(next_try__isnull=True) | Q(next_try__lte=now))
    if mail_id:
        due = due.filter(mail_id=mail_id)
    candidates = list(due.order_by("due", "pk").values_list("pk", "mail_id")[:limit])
    sent, touched, mails, files = 0, set(), {}, {}
    interval = float(getattr(settings, "MAIL_SEND_INTERVAL", 0.55))
    for pk, owner in candidates:
        if time.monotonic() - started > seconds:
            break
        if not MailDelivery.objects.filter(pk=pk, status=S.QUEUED).update(status=S.SENDING, claimed=timezone.now()):
            continue
        delivery = MailDelivery.objects.get(pk=pk)
        if owner not in mails:
            mail = SharedMail.objects.select_related("workspace__identity__user").get(pk=owner)
            actor = mail.workspace
            if not allowed(actor):
                MailDelivery.objects.filter(mail=mail, status__in=(S.QUEUED, S.SENDING)).update(
                    status=S.SKIPPED, reason="The sender no longer has access to the shared mailbox.", claimed=None)
                touched.add(owner)
                mails[owner] = None
                continue
            needed = F.used(mail.html, F.subject_tokens(mail.subject))
            resolver = F.Resolver(actor, mail.compose)
            batch = [person_of(d) for d in MailDelivery.objects.filter(mail=mail, status__in=(S.QUEUED, S.SENDING)).exclude(email="")[:limit]]
            resolver.prepare(batch, needed)
            shared = {}
            if not mail.individual:
                audience = Audience(actor, recipients_of(mail.compose), (mail.compose or {}).get("exclude") or [])
                merged = Person(email=mail.address)
                for person in audience.people.values():
                    for category, ids in person.via.items():
                        for record_id in ids:
                            merged.reached(category, record_id)
                resolver.prepare([merged], needed)
                shared, _ = resolver.values(merged, needed)
            mails[owner] = (mail, resolver, needed, shared)
        if mails[owner] is None:
            continue
        mail, resolver, needed, shared = mails[owner]
        send_one(delivery, mail, resolver, needed, shared, files)
        touched.add(owner)
        sent += 1
        if interval:
            time.sleep(interval)
    finish(touched | set(SharedMail.objects.filter(folder="outbox", deliveries__isnull=False).values_list("pk", flat=True)[:200]))
    return sent


_runner = threading.Lock()


def kick():
    """Start sending in the background, so the sender never waits for a long list. A timer also runs every minute."""
    if getattr(settings, "MAIL_QUEUE_INLINE", False):
        process()
        return
    if not settings.RESEND_API_KEY or not _runner.acquire(blocking=False):
        return

    def run():
        try:
            process()
        except Exception:
            log.exception("The shared mail queue stopped")
        finally:
            connection.close()
            _runner.release()
    threading.Thread(target=run, name="shared-mail-queue", daemon=True).start()


def work_waiting():
    now = timezone.now()
    return MailDelivery.objects.filter(Q(status=S.QUEUED, due__lte=now) & (Q(next_try__isnull=True) | Q(next_try__lte=now))
                                       | Q(status=S.SCHEDULED, due__lte=now)).exists()


def retry(mail):
    """Try the failed emails again. Ones that may have gone keep their request key, so nobody gets two."""
    with transaction.atomic():
        mail = SharedMail.objects.select_for_update().get(pk=mail.pk)
        failed = list(mail.deliveries.filter(status=S.FAILED))
        for delivery in failed:
            delivery.attempt += 0 if delivery.uncertain else 1
            delivery.status, delivery.reason, delivery.due, delivery.next_try, delivery.tries = S.QUEUED, "", timezone.now(), None, 0
            delivery.save(update_fields=["attempt", "status", "reason", "due", "next_try", "tries"])
        if failed and mail.folder in ("sent", "outbox"):
            mail.folder = "outbox"
            mail.save(update_fields=["folder"])
    if failed:
        kick()
    return len(failed)


def cancel_schedule(mail):
    """Take a scheduled message back to Drafts before it goes out."""
    with transaction.atomic():
        mail = SharedMail.objects.select_for_update().get(pk=mail.pk)
        if mail.folder != "scheduled" or not mail.deliveries.exists():
            return False
        if mail.deliveries.exclude(status=S.SCHEDULED).exists():
            return False
        mail.deliveries.all().delete()
        mail.folder, mail.scheduled = "drafts", None
        mail.save(update_fields=["folder", "scheduled"])
    return True


def send_test(mail, actor, email=""):
    """A copy to the sender's own address, as one chosen person will see it."""
    copy = preview(mail, actor, email)
    resend.api_key = settings.RESEND_API_KEY
    payload = {"from": SENDER, "reply_to": ADDRESS, "to": [actor.identity.email], "subject": f"[Test] {copy['subject']}"[:255],
               "html": copy["html"], "text": copy["text"]}
    files = attachments_of(mail, {})
    if files:
        payload["attachments"] = files
    resend.Emails.send(payload)
    return actor.identity.email


def report(mail, page=1, size=100):
    """What happened to each email of a sent message."""
    rows = mail.deliveries.order_by("status", "email")
    counts = dict(rows.values_list("status").annotate(total=Count("pk")).order_by())
    start = (max(1, page) - 1) * size
    return {
        "counts": counts, "total": sum(counts.values()),
        "sent": sum(counts.get(s, 0) for s in MailDelivery.DONE), "failed": sum(counts.get(s, 0) for s in MailDelivery.PROBLEM),
        "waiting": sum(counts.get(s, 0) for s in MailDelivery.WAITING), "skipped": counts.get(S.SKIPPED, 0),
        "retryable": counts.get(S.FAILED, 0),
        "rows": [{"email": d.email or "Everyone on this message", "name": d.name, "status": d.status, "label": d.get_status_display(),
                  "reason": d.reason, "when": d.sent_at.isoformat() if d.sent_at else ""} for d in rows[start:start + size]],
    }


def webhook(event_type, provider_id):
    """The mail service tells us an email was delivered, bounced or failed."""
    status = {"email.delivered": S.DELIVERED, "email.bounced": S.BOUNCED, "email.complained": S.BOUNCED, "email.failed": S.FAILED}.get(event_type)
    if not status or not provider_id:
        return
    reasons = {S.BOUNCED: "The address did not accept it.", S.FAILED: "The mail service could not deliver it."}
    rows = MailDelivery.objects.filter(provider_id=provider_id)
    if status == S.DELIVERED:
        from .campaigns import captured_receipt
        captured_receipt(provider_id)
        rows.filter(status=S.SENT).update(status=S.DELIVERED)
    else:
        rows.update(status=status, reason=reasons[status], uncertain=False)
