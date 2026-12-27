"""Live content, one row: the members' welcome tour stop "Projects" points at the new sidebar's Projects link.

The member design replaced the Innovation link with Projects, so the stop pointing at [data-tour=nav-innovation] was
skipped. This is the same edit an admin can make in Guide manager.

  DRY=1 (default) shows the change and saves nothing.   DRY=0 saves it.   UNDO=1 puts the old values back.
It stops without changing anything if the step was edited since (it only changes the exact old wording).
Run with the live code:  venv/bin/python manage.py shell < ../Diginorth-member-design/tour-step.py
"""
import os

from django.db import transaction

from config.guide.models import TourStep

OLD = {"target": "[data-tour=nav-innovation]", "text": "Innovation is where you share ideas and join projects with other members."}
NEW = {"target": "[data-tour=nav-projects]", "text": "Projects is where you find a team to join and answer short questions from project leads."}
dry = os.environ.get("DRY", "1") != "0"
want, have = (OLD, NEW) if os.environ.get("UNDO") == "1" else (NEW, OLD)
with transaction.atomic():
    steps = list(TourStep.objects.select_for_update().filter(tour="welcome", role="member", title="Projects"))
    if len(steps) != 1:
        raise SystemExit(f"STOPPED: expected one members' welcome step called Projects, found {len(steps)}. Nothing changed.")
    step = steps[0]
    current = {"target": step.target, "text": step.text}
    if current == want:
        print(f"Step {step.pk} already reads: {want}")
    elif current != have:
        raise SystemExit(f"STOPPED: step {step.pk} was edited since this was written: {current}. Nothing changed.")
    else:
        step.target, step.text = want["target"], want["text"]
        step.save(update_fields=["target", "text"])
        print(f"{'Would change' if dry else 'Changed'} step {step.pk}:\n  from {current}\n  to   {want}")
    if dry:
        transaction.set_rollback(True)
        print("Dry run: nothing was saved.")
