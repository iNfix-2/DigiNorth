# The first three weekly challenges. Run AFTER go-live.sh, from the live folder:
#   DRY=1 venv/bin/python manage.py shell < ../Diginorth-community/first-challenges.py   (shows what it would do, keeps nothing)
#   DRY=0 venv/bin/python manage.py shell < ../Diginorth-community/first-challenges.py   (saves them)
# The one running now is announced at once (a notice in DigiNorth for everyone, no email). The later ones are announced by
# the ten-minute job on their start day. Running it twice does not make copies.
import os
from datetime import date, datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from config.accounts.models import RoleAssignment
from config.engage.community import announce
from config.engage.models import Challenge
from config.people.models import AuditEvent

DRY = os.environ.get("DRY", "1") != "0"
ACTOR = RoleAssignment.objects.get(pk=1, active=True)  # the management account that sets them
zone = timezone.get_current_timezone()
CHALLENGES = [
    ("Introduce yourself and what you want to build", date(2026, 12, 22), date(2026, 12, 27),
     "Write a short post: your name, what you're studying or working on, and one thing you'd love to build with DigiNorth.\n"
     "Add a photo of yourself or your workspace if you like.\n"
     "Then reply to two other people's introductions and say hello."),
    ("Pick a project and ask to join", date(2026, 12, 28), date(2027, 1, 3),
     "Open Projects to join, pick the project that fits you best and ask to join it.\n"
     "Then share a post here: which project you chose, and what you'd like to help with or learn."),
    ("Map one problem in your community", date(2027, 1, 4), date(2027, 1, 10),
     "Pick one everyday problem in your school, street or town that technology could help with.\n"
     "In a few lines, say who it affects, how they cope today and one idea for fixing it. A photo helps."),
]
with transaction.atomic():
    for title, first, last, brief in CHALLENGES:
        if Challenge.objects.filter(title=title).exists():
            print("Already there:", title)
            continue
        item = Challenge.objects.create(title=title, brief=brief, points=10, created_by=ACTOR,
                                        starts=timezone.make_aware(datetime.combine(first, time.min), zone),
                                        ends=timezone.make_aware(datetime.combine(last + timedelta(days=1), time.min), zone))
        AuditEvent.objects.create(actor=ACTOR, action="community-challenge-created", target=item.pk, previous={}, current={"title": title})
        told = announce(item)
        print(f"{title}: {first:%a %d %b} to {last:%a %d %b}" + (" (announced now)" if told else " (announced on its start day)"))
    if DRY:
        transaction.set_rollback(True)
        print("DRY RUN: nothing was kept")
    else:
        print("Saved.")
