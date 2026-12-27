# Member-return data changes for the live site. Run AFTER go-live.sh (it needs the new tables).
#
#   cd /home/digihosting/Documents/Apzs/Diginorth
#   venv/bin/python manage.py shell < ../Diginorth-return/member-return-data.py          # report only (default)
#   DRY=0 venv/bin/python manage.py shell < ../Diginorth-return/member-return-data.py    # write
#
# What it does (nothing is emailed by this script):
#   1. Week 1 "Introduction and problem mapping": new member wording, "tentative" removed. Only the description and
#      instructions change. Task IDs, status, due date, reviewer, feedback, submissions and enrolments stay as they are.
#   2. One starter question per project, saved as a DRAFT: only the project's team sees it until its lead opens it.
#   3. Email switches: general news OFF, personal alerts ON, weekly rhythm ON (weekly summary stays ON).
# Running it twice changes nothing the second time.
import os

from django.db import transaction
from django.db.migrations.recorder import MigrationRecorder

from config.operations.models import Project, Task
from config.people.models import RoleAssignment

DRY = os.environ.get("DRY", "1") != "0"
TITLE = "Week 1: Introduction and problem mapping"
MANAGEMENT = 1   # RoleAssignment of the DigiNorth management account that records these changes

DESCRIPTION = ("Write about one problem you want to solve, what you can bring, and the feedback you got. "
               "You can write everything on DigiNorth, a little at a time. Your draft stays private until you submit it.")
INSTRUCTIONS = (
    "What is one problem you want to solve? Start with two sentences about who faces it and why it matters. "
    "Then add one skill you can offer, one thing you want to learn and a question for the group. "
    "Ask a peer and a facilitator for feedback. Add what you learnt and the next thing you will try. "
    "You can write everything here.\n\n"
    "Optional first-draft check-in: 30 December 2026.\n"
    "Final deadline: 5 pm WAT on 15 January 2027.\n"
    "First cohort meeting: 9 January 2027 at 10 am WAT, Air Force Institute of Technology (AFIT), Kaduna, Hall A1 (hybrid)."
)

# project title -> (prompt, detail, choices)
QUESTIONS = {
    "AFIT Nest": (
        "What would you check before travelling to view a room?",
        "Only the project team will see your choice. The team will share a revised sample listing for you to test.",
        "Whether the room is still available\nThe total cost, including fees\nDistance from campus"),
    "SmartAttend": (
        "Describe how a student present in class might be recorded absent.",
        "A sentence or two is enough. The team will share a correction screen for you to review.", ""),
    "Chat application": (
        "Write helpful wording for a voice note that failed to send.",
        "What should the message say, and what should the person be able to do next? The team will share two versions for you to compare.", ""),
    "Traffic-light system prototype": (
        "Sketch a pedestrian signal for a classroom model.",
        "Describe it in words, or add a link to a photo of your sketch. The team will share a photo showing the change they made.", ""),
    "Drone and automation experiments": (
        "Suggest labels for three visible parts in a project photo.",
        "Look at the photo the team shared and name three parts you can see. The team will share an annotated picture for you to check.", ""),
    "Indigenous AI-operated 3D printer": (
        "Name a small object somebody needs and explain what it is for.",
        "Something you have seen people struggle without. The team will share a sketch of the proposed object.", ""),
    "Quantum Random Number Generator": (
        "Highlight a term you didn't understand in the beginner introduction.",
        "Paste the term and say where you got stuck. The team will share revised wording for you to review.", ""),
}

SWITCHES = {"news": False, "alerts": True, "rhythm": True, "weekly": True}

applied = MigrationRecorder.Migration.objects.filter(app="engage", name="0006_member_return").exists()
if not applied:
    raise SystemExit("The member-return update is not live yet (engage 0006 missing). Run go-live.sh first.")

from config.engage.models import Question, Switch   # noqa: E402  (only importable once the update is live)

print("DRY RUN: nothing will be written" if DRY else "WRITING")
with transaction.atomic():
    manager = RoleAssignment.objects.get(pk=MANAGEMENT)

    # 1. Week 1 wording. Read right before writing: another assistant also edits tasks.
    tasks = Task.objects.select_for_update().filter(title=TITLE).order_by("pk")
    change = [t for t in tasks if t.description != DESCRIPTION or (t.instructions or "") != INSTRUCTIONS]
    print(f"\n1. Week 1 tasks: {tasks.count()} found, {len(change)} to update")
    for status in sorted({t.status for t in change}):
        print(f"   {status}: {sum(1 for t in change if t.status == status)}")
    for task in change[:3]:
        print(f"   #{task.pk} {task.assignee} · due {task.due:%d %b %Y %H:%M} UTC · status {task.status}")
    if len(change) > 3:
        print(f"   ... and {len(change) - 3} more")
    if change:
        print("   old description:", repr(change[0].description[:160]))
        print("   new description:", repr(DESCRIPTION))
    if not DRY and change:
        # queryset update: only these two columns, no save() signals, nothing else touched
        Task.objects.filter(pk__in=[t.pk for t in change]).update(description=DESCRIPTION, instructions=INSTRUCTIONS)

    # 2. Starter questions, as drafts.
    print("\n2. Starter questions (drafts)")
    for title, (prompt, detail, choices) in QUESTIONS.items():
        project = Project.objects.filter(title=title).first()
        if not project:
            print(f"   SKIP {title}: no such project")
            continue
        if Question.objects.filter(project=project, prompt=prompt).exists():
            print(f"   already there: {title}")
            continue
        owner = project.lead or manager
        print(f"   + {title} · owner {owner.identity.user.get_full_name() or owner} · “{prompt}”"
              f"{' · choices: ' + ' / '.join(choices.splitlines()) if choices else ''}")
        if not DRY:
            Question.objects.create(project=project, prompt=prompt, detail=detail, choices=choices, allow_text=True, minutes=2,
                                    owner=owner, status=Question.Status.DRAFT, created_by=manager)

    # 3. Email switches.
    print("\n3. Email switches")
    for key, on in SWITCHES.items():
        row = Switch.objects.filter(key=key).first()
        now = row.on if row else None
        print(f"   {key}: {'on' if now else 'off' if now is False else 'not set'} -> {'on' if on else 'off'}"
              f"{'' if now != on else ' (no change)'}")
        if not DRY and now != on:
            Switch.objects.update_or_create(key=key, defaults={"on": on, "changed_by": manager})

    if DRY:
        transaction.set_rollback(True)
print("\nrolled back (dry run)" if DRY else "\ndone")
