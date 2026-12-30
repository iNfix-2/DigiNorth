"""Make or change a public event page, such as diginorth.net/homebrew/.

    manage.py event_page homebrew --title "DigiNorth Homebrew" --meetings 1 2 3 4
    manage.py event_page homebrew --close          (or --open)
    manage.py event_page --list

It only reports what it would do. Add --apply to save it. Nothing is emailed and no meeting is changed.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from config.operations.models import EventPage, Meeting
from config.people.event_pages import SHORT, address


class Command(BaseCommand):
    help = "Make, open or close a public event page. Reports only, unless --apply is given."

    def add_arguments(self, parser):
        parser.add_argument("slug", nargs="?")
        parser.add_argument("--title")
        parser.add_argument("--meetings", nargs="+", type=int)
        parser.add_argument("--open", action="store_true")
        parser.add_argument("--close", action="store_true")
        parser.add_argument("--list", action="store_true")
        parser.add_argument("--apply", action="store_true")

    def show(self, page):
        meetings = list(page.meetings.order_by("starts"))
        guests = page.guests.filter(cancelled__isnull=True).count()
        self.stdout.write(f"{address(page)} | {page.title} | {'open' if page.open else 'closed'} | {guests} guest(s)")
        for meeting in meetings:
            link = "joining link set" if meeting.online_url else ("NO JOINING LINK YET" if meeting.format != Meeting.Format.PHYSICAL else "in person only")
            self.stdout.write(f"   meeting {meeting.pk}: {meeting.title} | {timezone.localtime(meeting.starts):%a %d %b %Y %H:%M} | {link}")

    def handle(self, *args, slug=None, title=None, meetings=None, open=False, close=False, list=False, apply=False, **options):
        if list or not slug:
            for page in EventPage.objects.order_by("pk"):
                self.show(page)
            return
        if open and close:
            raise CommandError("Choose --open or --close, not both.")
        with transaction.atomic():
            page = EventPage.objects.select_for_update().filter(slug=slug).first()
            if page is None:
                if not (title and meetings):
                    raise CommandError("A new page needs --title and --meetings.")
                found = Meeting.objects.filter(pk__in=meetings, demo=False, cancelled=False)
                missing = set(meetings) - set(found.values_list("pk", flat=True))
                if missing:
                    raise CommandError(f"These meetings don't exist, are cancelled or are demo meetings: {sorted(missing)}")
                page = EventPage.objects.create(slug=slug, title=title, open=not close)
                page.meetings.set(found)
                self.stdout.write(("Made" if apply else "Would make") + f" the page{' (short address)' if slug in SHORT else ''}:")
            else:
                if title:
                    page.title = title
                if open or close:
                    page.open = open
                page.save()
                if meetings:
                    page.meetings.set(Meeting.objects.filter(pk__in=meetings, demo=False))
                self.stdout.write(("Changed" if apply else "Would change") + " the page:")
            self.show(page)
            if not apply:
                transaction.set_rollback(True)
                self.stdout.write("Nothing was saved. Add --apply to save it.")
