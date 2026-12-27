# The proposed first-reply rota for the 14 days after Release 1 goes live. Run with the live site's manage.py shell.
#
# DRY=1 (the default): prints the plan and writes nothing. Works before Release 1 is live (it only reads people).
# DRY=0: after Release 1 is live and John has approved it, adds the rows as "Proposed, not asked yet" and writes an
#        audit entry for each. Proposed rows are plans: nobody covers a day, nobody is told anything, no notice or email
#        is sent, and the reply promise stays impossible, until each person has said yes and John marks them Agreed.
# Nobody on this list has been asked. John is the only staff account, so the backups are the members who lead projects.
import os
from datetime import date, timedelta

from django.db import transaction

from config.accounts.models import RoleAssignment

STARTS = date.fromisoformat(os.environ.get("STARTS", (date.today() + timedelta(days=1)).isoformat()))
ENDS = STARTS + timedelta(days=13)
JOHN = 1
# (workspace, kind, weekdays 0=Mon..6=Sun, why them)
PLAN = [
    (JOHN, "primary", "0123456", "Only staff account; answers every day until others agree"),
    (37, "backup", "01", "Leads the 3D printer project"),
    (49, "backup", "23", "Leads the Quantum Random Number Generator project"),
    (28, "backup", "4", "Leads AFIT Nest"),
    (8, "backup", "5", "Leads SmartAttend"),
    (17, "backup", "6", "Leads the drone and traffic-light projects"),
]
DAYS = "Mon Tue Wed Thu Fri Sat Sun".split()
DRY = os.environ.get("DRY", "1") != "0"

people = {w.pk: w for w in RoleAssignment.objects.filter(pk__in=[row[0] for row in PLAN]).select_related("identity__user")}
print(f"Proposed rota {STARTS:%a %d %b} to {ENDS:%a %d %b %Y} ({'report only' if DRY else 'WRITING'})")
for pk, kind, weekdays, why in PLAN:
    w = people.get(pk)
    state = "active" if w and w.active else "NOT ACTIVE: leave out"
    print(f"  {kind:7} {' '.join(DAYS[int(d)] for d in weekdays):27} {w.identity.user.get_full_name() if w else pk} ({state}) - {why}")
for offset in range(14):
    day = STARTS + timedelta(days=offset)
    backup = [people[pk].identity.user.get_full_name() for pk, kind, weekdays, _ in PLAN if kind == "backup" and str(day.weekday()) in weekdays]
    print(f"    {day:%a %d %b}: primary {people[JOHN].identity.user.get_full_name()}, backup {', '.join(backup) or 'NONE'}")
print("  Every row would start as 'Proposed, not asked yet'. None covers a day until marked Agreed.")

if not DRY:
    from config.engage.models import Responder
    from config.operations import services as s
    with transaction.atomic():
        actor = people[JOHN]
        added = 0
        for pk, kind, weekdays, why in PLAN:
            w = people.get(pk)
            if not w or not w.active or Responder.objects.filter(person=w, kind=kind, starts=STARTS).exists():
                continue
            row = Responder.objects.create(person=w, kind=kind, weekdays=weekdays, starts=STARTS, ends=ENDS, note=why[:300],
                                           status=Responder.Status.PROPOSED, created_by=actor)
            s.audit(actor, "responder_add", row.pk, after={"person": w.pk, "kind": kind, "weekdays": weekdays, "starts": str(STARTS),
                                                           "ends": str(ENDS), "status": row.status}, reason="Proposed rota, Release 1")
            added += 1
        print(f"Added {added} proposed rows.")
