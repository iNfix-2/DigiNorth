"""Public event pages, like Luma: diginorth.net/homebrew/. Members register with one tap; everyone else with a name and
an email address. The joining link is only for people who have registered."""
from datetime import datetime, timedelta
from io import StringIO
from unittest import mock
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import LoginWindow, Role, Scope
from config.operations import models as m, policies as p
from config.people import event_pages
from config.people.models import WorkspaceGrant
from config.people.public_events import homepage_events
from config.test_people import workspace

LAGOS = ZoneInfo("Africa/Lagos")
MEET = "https://meet.google.com/abc-defg-hij"
SEND = "config.people.invitations.deliver_email"


def saturday(weeks_ahead=2):
    day = (timezone.now() + timedelta(days=7 * weeks_ahead)).astimezone(LAGOS)
    day += timedelta(days=(5 - day.weekday()) % 7)
    return datetime(day.year, day.month, day.day, 10, 0, tzinfo=LAGOS)


class EventPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = workspace("eventmanager", Role.MANAGEMENT, Scope.ECOSYSTEM)
        cls.member = workspace("eventmember", Role.MEMBER, Scope.ECOSYSTEM)
        for row in (cls.manager, cls.member):
            row.identity.development_only = False
            row.identity.save(update_fields=["development_only"])
        WorkspaceGrant.objects.get_or_create(workspace=cls.manager, capability=p.GRANTS["meetings"])
        first = saturday()
        cls.meetings = []
        for week, title in enumerate(("DigiNorth Homebrew: introductions", "Week 2: Workshops", "Week 3: Build clinic", "Week 4: Demos")):
            starts = first + timedelta(days=7 * week)
            cls.meetings.append(m.Meeting.objects.create(
                scope=Scope.ECOSYSTEM, created_by=cls.manager, title=title, purpose="Welcome members and find collaborators.",
                format=m.Meeting.Format.HYBRID, location="Air Force Institute of Technology (AFIT), Kaduna, Hall A1",
                starts=starts, ends=starts + timedelta(minutes=90), status=m.Meeting.Status.SCHEDULED,
                audience=m.Meeting.Audience.SCOPE, online_url=MEET, homepage=True))
        cls.page = m.EventPage.objects.create(slug="homebrew", title="DigiNorth Homebrew")
        cls.page.meetings.set(cls.meetings)

    def setUp(self):
        LoginWindow.objects.all().delete()
        cache.clear()

    def register(self, email="ada@example.org", name="Ada Obi", joining="online", follow=False, address="/homebrew/", **extra):
        with mock.patch(SEND) as send:
            response = self.client.post(address, {"op": "guest", "name": name, "email": email, "joining": joining, **extra}, follow=follow)
        return response, send

    # ---- The public page ----

    def test_anyone_can_open_the_page_and_it_never_shows_the_joining_link(self):
        for address in ("/homebrew/", "/events/homebrew/"):
            page = self.client.get(address)
            self.assertContains(page, "DigiNorth Homebrew")
            self.assertContains(page, "4 Saturdays")
            self.assertContains(page, "Hall A1")
            self.assertContains(page, "or online with Google Meet")
            self.assertContains(page, "One registration covers all 4 sessions")
            self.assertNotContains(page, "meet.google.com")
        calendar = self.client.get(reverse("event-calendar", args=["homebrew"]))
        self.assertEqual(calendar["Content-Type"], "text/calendar; charset=utf-8")
        self.assertNotIn("meet.google.com", calendar.content.decode())
        self.assertIn("register for the joining link", calendar.content.decode().replace("\r\n ", ""))

    def test_the_preview_picture_is_a_small_jpeg_of_the_flyer(self):
        import tempfile
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from PIL import Image
        from config.operations import flyers
        from config.settings import STORAGES
        with tempfile.TemporaryDirectory() as folder:
            stores = {**STORAGES, "work_private": {**STORAGES["work_private"], "OPTIONS": {"location": folder}}}
            with override_settings(STORAGES=stores):
                out = BytesIO()
                Image.new("RGB", (1080, 1440), "navy").save(out, "PNG")
                meeting = self.meetings[0]
                with self.captureOnCommitCallbacks(execute=True):
                    flyers.put(meeting, SimpleUploadedFile("flyer.png", out.getvalue()))
                    meeting.save()
                page = self.client.get("/homebrew/").content.decode()
                address = page.split('property="og:image" content="')[1].split('"')[0]
                picture = self.client.get(urlparse(address).path)
                self.assertEqual(picture["Content-Type"], "image/jpeg")
                with Image.open(BytesIO(picture.content)) as image:
                    self.assertEqual((image.format, image.size), ("JPEG", (600, 800)))
        self.assertEqual(self.client.get(f"/events/flyer/{'0' * 32}/share.jpg").status_code, 404)

    def test_share_preview_uses_the_flyer(self):
        self.meetings[0].flyer.name = "flyers/0123456789abcdef0123456789abcdef.webp"
        self.meetings[0].save(update_fields=["flyer"])
        page = self.client.get("/homebrew/").content.decode()
        self.assertIn('property="og:image" content="', page)
        self.assertIn("/events/flyer/01234567-89ab-cdef-0123-456789abcdef/share.jpg", page)
        self.assertIn('content="image/jpeg"', page)
        self.assertNotIn("images/site/share.jpg", page)

    # ---- Guests ----

    def test_a_guest_registers_with_a_name_and_email_and_gets_everything(self):
        response, send = self.register(email="Ada@Example.org", source="x")
        guest = m.EventGuest.objects.get()
        self.assertEqual((guest.email, guest.name, guest.joining), ("ada@example.org", "Ada Obi", "online"))
        self.assertRedirects(response, reverse("event-guest", args=["homebrew", guest.key]))
        send.assert_called_once()
        to, subject, html, text = send.call_args.args
        self.assertEqual((to, subject), ("ada@example.org", "You're registered for DigiNorth Homebrew"))
        for words in (MEET, "Add to Google Calendar", "Hall A1", reverse("event-guest-calendar", args=["homebrew", guest.key])):
            self.assertIn(words, html)
        self.assertIn(MEET, text)
        google = next(part for part in html.split('"') if part.startswith("https://calendar.google.com/"))
        query = parse_qs(urlparse(google.replace("&amp;", "&")).query)
        self.assertEqual(query["recur"], ["RRULE:FREQ=WEEKLY;COUNT=4"])
        self.assertIn(MEET, query["details"][0])
        self.assertEqual(query["text"], ["DigiNorth Homebrew"])
        guest.refresh_from_db()
        self.assertIsNotNone(guest.emailed)
        own = self.client.get(reverse("event-guest", args=["homebrew", guest.key]))
        self.assertContains(own, "You're registered")
        self.assertContains(own, MEET)
        self.assertContains(own, "Cancel my registration")
        self.assertEqual(own["X-Robots-Tag"], "noindex")

    def test_the_link_they_came_from_is_kept(self):
        with mock.patch(SEND):
            self.client.post("/homebrew/?from=whatsapp", {"op": "guest", "name": "Bola", "email": "bola@example.org", "joining": "in_person"})
        self.assertEqual(m.EventGuest.objects.get().source, "whatsapp")

    def test_the_same_address_again_does_not_open_their_page_or_send_twice_at_once(self):
        self.register()
        guest = m.EventGuest.objects.get()
        response, send = self.register(name="Someone Else")
        self.assertRedirects(response, "/homebrew/#register", fetch_redirect_response=False)
        self.assertEqual(m.EventGuest.objects.count(), 1)
        guest.refresh_from_db()
        self.assertEqual(guest.name, "Ada Obi")
        send.assert_not_called()
        m.EventGuest.objects.filter(pk=guest.pk).update(emailed=timezone.now() - timedelta(minutes=11))
        _, send = self.register()
        send.assert_called_once()

    def test_how_they_will_join_is_asked_for_a_hybrid_event(self):
        response, send = self.register(joining="")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(m.EventGuest.objects.exists())
        send.assert_not_called()

    def test_programs_that_fill_every_box_save_nothing(self):
        response, send = self.register(website="http://spam.example")
        self.assertEqual(response.status_code, 302)
        self.assertFalse(m.EventGuest.objects.exists())
        send.assert_not_called()

    def test_many_registrations_from_one_place_are_slowed_down(self):
        for number in range(event_pages.PER_VISITOR):
            self.register(email=f"person{number}@example.org")
        response, send = self.register(email="one-more@example.org")
        self.assertEqual(response.status_code, 429)
        send.assert_not_called()
        self.assertEqual(m.EventGuest.objects.count(), event_pages.PER_VISITOR)

    def test_when_the_email_fails_the_registration_is_kept_and_the_page_says_so(self):
        with mock.patch(SEND, side_effect=RuntimeError("down")):
            response = self.client.post("/homebrew/", {"op": "guest", "name": "Ada Obi", "email": "ada@example.org", "joining": "online"}, follow=True)
        guest = m.EventGuest.objects.get()
        self.assertIsNone(guest.emailed)
        self.assertContains(response, "but the email didn")
        self.assertNotContains(response, "We've emailed this")
        self.assertContains(response, MEET)

    def test_a_guest_can_cancel_and_register_again(self):
        self.register()
        guest = m.EventGuest.objects.get()
        own = reverse("event-guest", args=["homebrew", guest.key])
        self.client.post(own, {"op": "cancel"})
        guest.refresh_from_db()
        self.assertIsNotNone(guest.cancelled)
        page = self.client.get(own)
        self.assertContains(page, "Your registration is cancelled")
        self.assertNotContains(page, "meet.google.com")
        self.assertEqual(self.client.get(reverse("event-guest-calendar", args=["homebrew", guest.key])).status_code, 404)
        self.client.post(own, {"op": "restore"})
        guest.refresh_from_db()
        self.assertIsNone(guest.cancelled)

    def test_a_guest_calendar_file_has_every_session_and_the_link(self):
        self.register()
        guest = m.EventGuest.objects.get()
        body = self.client.get(reverse("event-guest-calendar", args=["homebrew", guest.key])).content.decode()
        self.assertEqual(body.count("BEGIN:VEVENT"), 4)
        self.assertIn("TRIGGER:-PT1H", body)
        unfolded = body.replace("\r\n ", "")
        self.assertIn(MEET, unfolded)
        self.assertIn(str(guest.key), unfolded)
        self.assertTrue(all(len(line.encode()) <= 75 for line in body.split("\r\n")))

    def test_without_a_joining_link_people_are_told_where_it_will_be(self):
        m.Meeting.objects.filter(pk__in=[row.pk for row in self.meetings]).update(online_url="")
        _, send = self.register()
        html = send.call_args.args[2]
        self.assertIn("The joining link will be on your registration page", html)
        guest = m.EventGuest.objects.get()
        self.assertContains(self.client.get(reverse("event-guest", args=["homebrew", guest.key])), "The joining link appears here before the session")

    def test_a_closed_page_takes_no_registrations(self):
        self.page.open = False
        self.page.save()
        response, send = self.register(follow=True)
        self.assertContains(response, "Registration is closed")
        self.assertFalse(m.EventGuest.objects.exists())
        send.assert_not_called()

    def test_sessions_that_are_not_weekly_get_one_calendar_link_each(self):
        moved = self.meetings[2]
        moved.starts += timedelta(days=1)
        moved.ends += timedelta(days=1)
        moved.save()
        self.register()
        guest = m.EventGuest.objects.get()
        own = self.client.get(reverse("event-guest", args=["homebrew", guest.key]))
        self.assertContains(own, "Google Calendar adds one session at a time")
        self.assertEqual(len(own.context["session_links"]), 4)

    # ---- Members ----

    def test_a_member_registers_for_every_session_with_one_tap(self):
        self.client.force_login(self.member.identity.user)
        page = self.client.get("/homebrew/")
        self.assertContains(page, "Register for all 4 sessions")
        self.assertNotContains(page, "Email address")
        self.assertNotContains(page, "meet.google.com")
        self.client.post("/homebrew/", {"op": "member"})
        self.assertEqual(m.Registration.objects.filter(participant=self.member, response="accepted", confirmed=True).count(), 4)
        self.assertFalse(m.EventGuest.objects.exists())
        page = self.client.get("/homebrew/")
        self.assertContains(page, "You're registered")
        self.assertContains(page, MEET)
        self.assertContains(page, "Meetings page")
        self.assertIn(MEET, self.client.get(reverse("event-calendar", args=["homebrew"])).content.decode().replace("\r\n ", ""))

    def test_a_member_who_said_yes_to_one_session_is_offered_the_rest(self):
        m.Registration.objects.create(meeting=self.meetings[0], participant=self.member, response="accepted", confirmed=True)
        self.client.force_login(self.member.identity.user)
        self.assertContains(self.client.get("/homebrew/"), "Register for all 4 sessions")

    # ---- Staff ----

    def test_staff_see_who_registered_and_can_download_it(self):
        self.register()
        m.Registration.objects.create(meeting=self.meetings[0], participant=self.member, response="accepted", confirmed=True,
                                      responded=timezone.now())
        self.client.force_login(self.manager.identity.user)
        page = self.client.get(reverse("event-registrations", args=["homebrew"]))
        self.assertContains(page, "Ada Obi")
        self.assertContains(page, "Eventmember Fixture")
        self.assertEqual(page.context["figures"]["total"], 2)
        sheet = self.client.get(reverse("event-registrations", args=["homebrew"]) + "?download=csv").content.decode()
        self.assertIn("ada@example.org", sheet)
        self.assertIn("eventmember@example.test", sheet)
        public = self.client.get("/homebrew/")
        self.assertContains(public, "See who's registered")
        self.client.post(reverse("event-registrations", args=["homebrew"]), {"op": "close"})
        self.page.refresh_from_db()
        self.assertFalse(self.page.open)

    def test_staff_are_told_when_a_session_has_no_joining_link(self):
        self.meetings[1].online_url = ""
        self.meetings[1].save(update_fields=["online_url"])
        self.client.force_login(self.manager.identity.user)
        self.assertContains(self.client.get(reverse("event-registrations", args=["homebrew"])), "The joining link isn't on this session yet")

    def test_members_cannot_see_the_list(self):
        self.client.force_login(self.member.identity.user)
        self.assertEqual(self.client.get(reverse("event-registrations", args=["homebrew"])).status_code, 403)

    # ---- One page per event ----

    def one_page_each(self):
        self.page.meetings.set([self.meetings[0]])
        for number, meeting in enumerate(self.meetings[1:], start=2):
            m.EventPage.objects.create(slug=f"homebrew-week-{number}", title=meeting.title).meetings.set([meeting])

    def test_each_event_has_its_own_page_and_registration(self):
        self.one_page_each()
        page = self.client.get("/homebrew/")
        self.assertContains(page, self.meetings[0].title.split(":")[0])
        self.assertNotContains(page, "One registration covers")
        self.assertNotContains(page, "The sessions")
        self.assertNotContains(self.client.get(reverse("event-guest", args=["homebrew", m.EventGuest.objects.get().key])) if m.EventGuest.objects.exists() else page,
                               "one session at a time")
        self.assertContains(page, f"{timezone.localtime(self.meetings[0].starts):%A} {timezone.localtime(self.meetings[0].starts).day}")
        response, send = self.register()
        guest = m.EventGuest.objects.get()
        self.assertEqual(guest.page.slug, "homebrew")
        html = send.call_args.args[2]
        self.assertIn("The session", html)
        self.assertNotIn("Week 2", html)
        google = next(part for part in html.split('"') if part.startswith("https://calendar.google.com/"))
        self.assertNotIn("recur", google)
        body = self.client.get(reverse("event-guest-calendar", args=["homebrew", guest.key])).content.decode()
        self.assertEqual(body.count("BEGIN:VEVENT"), 1)
        self.assertNotContains(self.client.get(reverse("event-guest", args=["homebrew", guest.key])), "one session at a time")
        # The same person registers for week 2 separately, on its own page.
        _, send = self.register(address="/events/homebrew-week-2/")
        self.assertEqual(m.EventGuest.objects.filter(email="ada@example.org").count(), 2)
        send.assert_called_once()

    def test_a_member_registers_for_one_event_at_a_time(self):
        self.one_page_each()
        self.client.force_login(self.member.identity.user)
        page = self.client.get("/homebrew/")
        self.assertContains(page, "Register with one tap")
        self.assertNotContains(page, "for all")
        self.client.post("/homebrew/", {"op": "member"})
        self.assertEqual(list(m.Registration.objects.filter(participant=self.member, response="accepted").values_list("meeting", flat=True)),
                         [self.meetings[0].pk])
        self.assertContains(self.client.get("/events/homebrew-week-2/"), "Register with one tap")

    def test_each_homepage_card_links_to_its_own_page(self):
        self.one_page_each()
        self.assertEqual([card["register"] for card in homepage_events()],
                         ["/homebrew/", "/events/homebrew-week-2/", "/events/homebrew-week-3/", "/events/homebrew-week-4/"])

    # ---- Homepage and set-up ----

    def test_the_homepage_cards_link_to_the_open_page(self):
        cards = homepage_events()
        self.assertTrue(cards and all(card["register"] == "/homebrew/" for card in cards))
        self.assertContains(self.client.get("/"), 'class="cover-next" href="/homebrew/"')
        self.page.open = False
        self.page.save()
        self.assertTrue(all(card["register"] == "" for card in homepage_events()))

    def test_the_set_up_command_reports_first_and_saves_only_when_asked(self):
        out = StringIO()
        ids = [str(row.pk) for row in self.meetings]
        call_command("event_page", "spring", "--title", "Spring meetup", "--meetings", *ids, stdout=out)
        self.assertIn("Nothing was saved", out.getvalue())
        self.assertFalse(m.EventPage.objects.filter(slug="spring").exists())
        call_command("event_page", "spring", "--title", "Spring meetup", "--meetings", *ids, "--apply", stdout=StringIO())
        self.assertEqual(m.EventPage.objects.get(slug="spring").meetings.count(), 4)
        self.assertEqual(self.client.get("/events/spring/").status_code, 200)
