# The plan's fix 6b: one fresh-start email from John to the quiet first group, then silence. NOT approved to send yet.
# Who: members approved before 18 Dec (the first group) who haven't opened DigiNorth since visits began to be recorded,
# can be reached and haven't stopped any DigiNorth email. Each gets it once (key personal:fresh-start:<workspace>).
# It names the 2-minute first step, so it refuses to keep anything unless switch first_win is on (fix 1 live).
# DRY=1 (default) writes them in a transaction and rolls back: nothing is kept or sent, and the counts are printed.
# DRY=0, after John's approval, keeps them and the 10-minute engagement timer sends them.
# Run on the live site with: cd LIVE && DRY=1 venv/bin/python manage.py shell < this file
import os
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import RoleAssignment
from config.behaviour import populations as pop
from config.behaviour.features import feature
from config.engage import delivery
from config.engage.emails import first_name, frame, go_link, member_footer, member_footer_text, plain_text, stop_link
from config.engage.models import Email, Unsubscribe, Visit
from config.operations.models import OutreachOptOut
from config.people.models import Membership

DRY = os.environ.get("DRY", "1") != "0"
ACTOR = RoleAssignment.objects.get(pk=1, active=True)
FIRST_GROUP_BEFORE = datetime(2026, 12, 18, tzinfo=ZoneInfo("Africa/Lagos"))
TITLE = "DigiNorth is simpler now"
BODY = ("DigiNorth is simpler than when you joined. Your first step now takes about two minutes: tap an area and write one "
        "sentence about a problem you’ve noticed. Only you see it until you choose to share it.")


def build(email_id, ws):
    name = first_name(ws)
    subject = f"A fresh start on DigiNorth, {name}" if name else "A fresh start on DigiNorth"
    hello = f"Hello {name}," if name else "Hello,"
    button = ("Take my first step", go_link(email_id, reverse("dashboard")))
    pause = stop_link(ws.pk, "pause")
    footer = (f'If now isn’t a good time, that’s fine: <a href="{pause}" style="color:#2056c9">Pause my emails</a>.<br><br>'
              + member_footer(ws, Email.Kind.PERSONAL))
    footer_text = f"If now isn’t a good time, that’s fine. Pause my emails: {pause}\n\n" + member_footer_text(ws, Email.Kind.PERSONAL)
    intro = f"{escape(hello)}<br><br>{escape(BODY)}<br><br>John and the DigiNorth team"
    return (subject, frame(TITLE, intro, "", button, footer, preheader=BODY[:110]),
            plain_text(TITLE, f"{hello}\n\n{BODY}\n\nJohn and the DigiNorth team", [], button, footer_text))


print("run at", timezone.now().isoformat(timespec="seconds"), "DRY" if DRY else "LIVE")
if not feature("first_win"):
    print("first_win is OFF: the email would promise a first step Home doesn't give." + ("" if DRY else " Nothing kept."))
    if not DRY:
        raise SystemExit(1)
start = pop.tracking_start()
if start is None:
    raise SystemExit("No visits recorded at all, so nobody can be called quiet. Nothing written.")
first_group = set(Membership.objects.filter(status="active", activated_at__lt=FIRST_GROUP_BEFORE).values_list("identity_id", flat=True))
people = (RoleAssignment.objects.filter(pk__in=pop.member_ids(), identity_id__in=first_group, active=True)
          .select_related("identity__user").order_by("pk"))
counts = {"first group, active members": 0, "visited since": 0, "unreachable or stopped emails": 0, "written": 0}
with transaction.atomic():
    for ws in people:
        counts["first group, active members"] += 1
        address = ws.identity.user.email
        if Visit.objects.filter(workspace=ws, started__gte=start).exists():
            counts["visited since"] += 1
            continue
        if delivery.unreachable(address) or OutreachOptOut.objects.filter(email__iexact=address).exists() \
                or Unsubscribe.objects.filter(workspace=ws).exists():
            counts["unreachable or stopped emails"] += 1
            continue
        email = delivery.queue(Email.Kind.PERSONAL, f"personal:fresh-start:{ws.pk}", address,
                               lambda email_id, w=ws: build(email_id, w), workspace=ws, queued_by=ACTOR)
        if email:
            counts["written"] += 1
            print(f"== ws {ws.pk}: {email.subject}")
            if counts["written"] == 1:
                print("\n".join("    " + line for line in email.text.splitlines()))
    for label, value in counts.items():
        print(f"{label}: {value}")
    if DRY:
        transaction.set_rollback(True)
        print("DRY RUN: rolled back; nothing kept or sent.")
    else:
        print("KEPT. The 10-minute engagement timer sends them.")
