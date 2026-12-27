"""Put DigiNorth's four public events, with their flyers, into the meetings the homepage and the phone app read.

It only reports what it would do until --apply is given. A meeting already planned for the same day with a matching title
keeps its own details: it only gets the flyer (if it has none) and a place on the homepage. Nobody is notified. Safe to
run again.
"""
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from config.accounts.models import Role, RoleAssignment, Scope
from config.operations import flyers, policies as p
from config.operations.models import Meeting
from config.operations.work_files import cleanup_on_failure
from config.people.public_events import FIRST_MEETUP

LAGOS = ZoneInfo("Africa/Lagos")
PICTURES = Path(settings.BASE_DIR) / "config" / "static" / "images" / "community-activities"
HALL = "Hall A1, AFIT Kaduna"
# title, words that recognise it, day, start, minutes, type, format, flyer, what it is
EVENTS = (
    ("DigiNorth Homebrew: Introductions and Problem Mapping", ("homebrew",), "2027-01-09", "10:00", 90, "meetup", "hybrid",
     "diginorth-homebrew.webp",
     "Welcome members, exchange ideas and unfinished work, find collaborators across disciplines and agree small next steps. "
     "Come ready to share one thing you can offer and one thing you need."),
    ("Practical Workshops & Mixed-Team Sketches", ("practical workshop", "mixed-team", "mixed team"), "2027-01-16", "10:00", 90,
     "workshop", "hybrid", "practical-workshops.webp",
     "A 90-minute beginner workshop: short demonstrations, mixed-discipline problem interviews and sketches, peer feedback and "
     "one small next step. Bring a question or an unfinished idea."),
    ("Behind the Click", ("behind the click",), "2026-12-18", "16:00", 120, "workshop", "hybrid", "behind-the-click.webp",
     "What really happens when you use a website? A DigiNorth tech workshop for beginners, designers and developers."),
    (FIRST_MEETUP, ("emerging technology",), "2026-11-25", "17:00", 120, "meetup", "physical", "emerging-technology.webp",
     "A community gathering around machine learning, robotics, drone technology, design and software engineering."),
)


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Save the changes. Without it, only report them.")
        parser.add_argument("--manager", default="", help="Email of the manager to record as organiser of new meetings.")

    def handle(self, *args, **options):
        manager = self.manager(options["manager"])
        self.stdout.write(f"Organiser of any new meeting: {p.actor_name(manager)}")
        with cleanup_on_failure(), transaction.atomic():
            for event in EVENTS:
                self.one(event, manager, options)
        self.stdout.write("Saved." if options["apply"] else "Nothing was saved. Add --apply to save this.")

    def manager(self, email):
        rows = RoleAssignment.objects.filter(
            role=Role.MANAGEMENT, scope=Scope.ECOSYSTEM, active=True, identity__development_only=False,
            people_grants__capability=p.GRANTS["meetings"]).distinct().order_by("pk")
        if email:
            rows = rows.filter(identity__email__iexact=email)
        found = rows.first()
        if not found:
            raise CommandError("No active manager who can plan meetings was found. Check --manager.")
        return found

    def one(self, event, manager, options):
        title, words, day, start, minutes, kind, form, picture, about = event
        starts = datetime.strptime(f"{day} {start}", "%Y-%m-%d %H:%M").replace(tzinfo=LAGOS)
        midnight = starts.replace(hour=0, minute=0)
        same_day = list(Meeting.objects.filter(scope=Scope.ECOSYSTEM, demo=False, cancelled=False, starts__gte=midnight,
                                               starts__lt=midnight + timedelta(days=1)).exclude(status=Meeting.Status.CANCELLED).order_by("pk"))
        found = next((row for row in same_day if any(word in row.title.lower() for word in words)), None)
        if found:
            meeting = found
            self.stdout.write(f"- {title}: already planned as {meeting.reference} \"{meeting.title}\". "
                              f"{'Its flyer stays.' if meeting.flyer else 'It gets the flyer.'} It goes on the homepage.")
            if meeting.starts != starts:
                self.stdout.write(f"  Check the time: the flyer says {start}, the meeting says {meeting.starts.astimezone(LAGOS):%H:%M}.")
            if meeting.status == Meeting.Status.DRAFT:
                self.stdout.write("  It is still a draft, so the homepage won't show it until you schedule it.")
        else:
            self.stdout.write(f"- {title}: new meeting on {day} at {start}.")
            for row in same_day:
                self.stdout.write(f"  Another meeting is planned that day: {row.reference} \"{row.title}\". Check it isn't the same one.")
            meeting = Meeting(scope=Scope.ECOSYSTEM, created_by=manager, title=title, purpose=about, meeting_type=kind, format=form,
                              starts=starts, ends=starts + timedelta(minutes=minutes), location=HALL)
        if not options["apply"]:
            return
        meeting.homepage, meeting.audience = True, Meeting.Audience.SCOPE
        if not meeting.flyer:
            data = (PICTURES / picture).read_bytes()
            flyers.put(meeting, ContentFile(data, name=picture))
        meeting.full_clean()
        meeting.save()
