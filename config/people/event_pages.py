"""Public event pages, like an event on Luma: diginorth.net/homebrew/ (any page: /events/<slug>/).

One page can cover several meetings, such as the four Homebrew Saturdays: one registration covers them all.
- A signed-in member registers with one tap. That is an ordinary Registration for each meeting, so their Meetings page,
  reminders and the phone app all show it.
- Someone without a DigiNorth account types a name and an email address (an EventGuest). They get their own page, a
  calendar file and an email with everything in it.
The joining link (the meeting's online link) is never on the public page. People see it once they have registered: on
their own page, in the email and inside the calendar entry. The page answers the same way whether or not an address
already belongs to someone, so it can't be used to find out who has registered.
"""
import csv
import logging
from datetime import timedelta, timezone as dt_timezone
from urllib.parse import urlencode

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape, format_html
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods, require_safe

from config.accounts.models import EmailIdentity
from config.accounts.throttle import _take_attempt, visitor
from config.operations import models as m
from config.operations import policies as p

from .public_events import card

logger = logging.getLogger(__name__)

SHORT = {"homebrew"}             # pages with their own short address: diginorth.net/homebrew/
PER_VISITOR, PER_ADDRESS = 10, 3  # registrations in 15 minutes
RESEND_AFTER = timedelta(minutes=10)


def address(page):
    return reverse(page.slug) if page.slug in SHORT else reverse("event-page", args=[page.slug])


def site(path):
    return settings.PUBLIC_BASE_URL.rstrip("/") + path


def guest_address(guest):
    return reverse("event-guest", args=[guest.page.slug, guest.key])


def open_page(meeting):
    """The open page this meeting is on, for the homepage's Register link, or None."""
    return next((page for page in meeting.event_pages.all() if page.open), None)


# ---- What the page says ----------------------------------------------------------------------------------------------

def sessions_of(page, now):
    rows = []
    for meeting in page.meetings.filter(demo=False).order_by("starts"):
        facts = card(meeting, now)
        local = timezone.localtime(meeting.starts)
        rows.append({**facts, "meeting": meeting, "number": local.day, "month": f"{local:%b}",
                     "weekday": f"{local:%A}", "over": meeting.ends <= now, "cancelled": meeting.cancelled,
                     "online": meeting.format != m.Meeting.Format.PHYSICAL, "link": meeting.online_url})
    return rows


def listed(words):
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def facts_of(rows):
    """One line for the days, one for the time and one for the place, from the sessions themselves."""
    live = [row for row in rows if not row["cancelled"]] or rows
    first = timezone.localtime(live[0]["meeting"].starts)
    weekdays = {row["weekday"] for row in live}
    months = {(timezone.localtime(row["meeting"].starts).month, timezone.localtime(row["meeting"].starts).year) for row in live}
    if len(live) == 1:
        days = row_day = live[0]["day"]
        dates = ""
    else:
        days = f"{len(live)} {first:%A}s" if len(weekdays) == 1 else f"{len(live)} sessions"
        if len(months) == 1:
            dates = f"{listed([str(row['number']) for row in live])} {first:%B %Y}"
        else:
            dates = listed([f"{row['number']} {row['month']}" for row in live]) + f" {timezone.localtime(live[-1]['meeting'].starts):%Y}"
        row_day = None
    times = {row["time"] for row in live}
    place = next((row["meeting"].location.strip() for row in live
                  if row["meeting"].location.strip() and "://" not in row["meeting"].location
                  and row["meeting"].format != m.Meeting.Format.VIRTUAL), "")
    online = any(row["online"] for row in live)
    about = next((row["meeting"].purpose or row["meeting"].description for row in live), "")
    return {"days": days, "dates": dates, "single_day": row_day, "time": times.pop() if len(times) == 1 else "",
            "place": place, "online": online, "hybrid": bool(place) and online, "about": about}


def flyer_of(rows):
    return next(((row["flyer"], row["small"], row["meeting"]) for row in rows if row["flyer"]), ("", "", None))


def share_picture(meeting):
    from config.operations.flyers import key_of
    key = key_of(meeting.flyer.name) if meeting else None
    return site(reverse("meeting-flyer-share", args=[key])) if key else ""


# ---- Calendar entries ------------------------------------------------------------------------------------------------

def utc(moment):
    return moment.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def ahead(rows, now):
    return [row for row in rows if not row["cancelled"] and row["meeting"].ends > now]


def details(page, rows, facts, links, mine):
    """The words inside a calendar entry. Only a registered person's entry holds the joining link."""
    parts = [facts["about"]] if facts["about"] else []
    if facts["place"]:
        parts.append(f"In person: {facts['place']}")
    if facts["online"]:
        found = {row["link"] for row in rows if row["link"]}
        if links and len(found) == 1:
            parts.append(f"Online: {found.pop()}")
        elif links and found:
            parts += [f"Online on {row['short']}: {row['link']}" for row in rows if row["link"]]
        elif links:
            parts.append("Online: the joining link will be on your registration page before the session.")
        else:
            parts.append(f"Online: register for the joining link at {site(address(page))}")
    if mine:
        parts.append(f"Your registration: {mine}")
    return "\n\n".join(parts)


def where(facts, rows, links):
    found = {row["link"] for row in rows if row["link"]}
    if facts["place"]:
        return facts["place"]
    return found.pop() if links and len(found) == 1 else ("Online" if facts["online"] else "")


def weekly(rows):
    """True when the sessions are one a week at the same time, so one repeating calendar entry holds them all."""
    if len(rows) < 2:
        return False
    starts = [row["meeting"].starts for row in rows]
    lengths = {row["meeting"].ends - row["meeting"].starts for row in rows}
    return len(lengths) == 1 and all(b - a == timedelta(days=7) for a, b in zip(starts, starts[1:]))


def google_link(page, rows, facts, *, links, mine=""):
    """Add to Google Calendar. Every session ahead, as one repeating entry when they are weekly, otherwise the next one."""
    now = timezone.now()
    coming = ahead(rows, now)
    if not coming:
        return ""
    chosen = coming if weekly(coming) else coming[:1]
    first = chosen[0]["meeting"]
    query = {"action": "TEMPLATE", "text": page.title if len(chosen) > 1 else first.title,
             "dates": f"{utc(first.starts)}/{utc(first.ends)}", "details": details(page, chosen, facts, links, mine),
             "location": where(facts, chosen, links), "ctz": first.timezone_name or "Africa/Lagos"}
    if len(chosen) > 1:
        query["recur"] = f"RRULE:FREQ=WEEKLY;COUNT={len(chosen)}"
    return "https://calendar.google.com/calendar/render?" + urlencode(query)


def session_google_link(page, row, facts, *, links, mine=""):
    meeting = row["meeting"]
    query = {"action": "TEMPLATE", "text": meeting.title, "dates": f"{utc(meeting.starts)}/{utc(meeting.ends)}",
             "details": details(page, [row], facts, links, mine), "location": where(facts, [row], links),
             "ctz": meeting.timezone_name or "Africa/Lagos"}
    return "https://calendar.google.com/calendar/render?" + urlencode(query)


def ics_text(value):
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")


def fold(line):
    """Calendar files keep lines to 75 bytes; longer ones go on with a space at the start of the next line."""
    data, out = line.encode("utf-8"), []
    while len(data) > 75:
        cut = 75 if not out else 74
        while cut > 0 and (data[cut] & 0xC0) == 0x80:   # never split a letter in two
            cut -= 1
        out.append(data[:cut].decode("utf-8"))
        data = data[cut:]
    out.append(data.decode("utf-8"))
    return "\r\n ".join(out)


def calendar_file(page, rows, facts, *, links, mine=""):
    now = timezone.now()
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//DigiNorth//Event pages//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{ics_text(page.title)}"]
    for row in ahead(rows, now):
        meeting = row["meeting"]
        lines += ["BEGIN:VEVENT", f"UID:diginorth-meeting-{meeting.pk}@diginorth.net", f"DTSTAMP:{utc(now)}",
                  f"DTSTART:{utc(meeting.starts)}", f"DTEND:{utc(meeting.ends)}", f"SUMMARY:{ics_text(meeting.title)}",
                  f"DESCRIPTION:{ics_text(details(page, [row], facts, links, mine))}",
                  f"LOCATION:{ics_text(where(facts, [row], links))}", f"URL:{mine or site(address(page))}",
                  "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{ics_text(meeting.title)}", "TRIGGER:-PT1H", "END:VALARM",
                  "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(line) for line in lines) + "\r\n"


def calendar_response(page, body):
    response = HttpResponse(body, content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{page.slug}.ics"'
    response["Cache-Control"] = "private, no-store"
    return response


# ---- Members ---------------------------------------------------------------------------------------------------------

def member_of(user):
    if not user.is_authenticated:
        return None
    from config.engage.shares import member_workspace
    return member_workspace(user)


def member_rows(workspace, page, now):
    """The page's meetings this member can see and still register for."""
    visible = p.records(workspace, "meeting").filter(pk__in=page.meetings.values("pk"))
    return list(visible.filter(cancelled=False, starts__gt=now).order_by("starts"))


def member_registered(workspace, page, now):
    meetings = member_rows(workspace, page, now)
    if not meetings:
        return False
    going = m.Registration.objects.filter(participant=workspace, meeting__in=meetings,
                                          response=m.Registration.Response.ACCEPTED).count()
    return going == len(meetings)


def register_member(workspace, page, now):
    """A Registration for every meeting on the page that is still ahead, like the member's own Register button."""
    count = 0
    with transaction.atomic():
        for meeting in p.locked_records(workspace, "meeting").filter(pk__in=[row.pk for row in member_rows(workspace, page, now)]):
            registration, _ = m.Registration.objects.get_or_create(meeting=meeting, participant=workspace, defaults={"expected": True})
            registration.confirmed, registration.response, registration.responded = True, m.Registration.Response.ACCEPTED, now
            registration.save(update_fields=["confirmed", "response", "responded"])
            count += 1
    return count


# ---- Guests ----------------------------------------------------------------------------------------------------------

class GuestForm(forms.Form):
    name = forms.CharField(label="Your name", max_length=120, widget=forms.TextInput(attrs={"autocomplete": "name"}))
    email = forms.EmailField(label="Email address", max_length=254,
                             widget=forms.EmailInput(attrs={"autocomplete": "email", "inputmode": "email"}))
    joining = forms.ChoiceField(label="How will you join?", choices=m.EventGuest.Joining.choices, widget=forms.RadioSelect)
    # Left empty by people. Programs that fill in every box fill this one too, and nothing is saved for them.
    website = forms.CharField(required=False, label="Leave this empty", widget=forms.TextInput(attrs={"tabindex": "-1", "autocomplete": "off"}))

    def __init__(self, *args, hybrid=True, online=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.fixed = "" if hybrid else (m.EventGuest.Joining.ONLINE if online else m.EventGuest.Joining.IN_PERSON)
        if self.fixed:
            del self.fields["joining"]

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if len(name) < 2:
            raise forms.ValidationError("Type your name as you'd like it on the list.")
        return name


def allowed(request, email):
    now = timezone.now()
    return (_take_attempt(f"event:{visitor(request)}", PER_VISITOR, now)
            and _take_attempt(f"event:address:{email}", PER_ADDRESS, now))


def first_word(name):
    return (name.split() or ["there"])[0]


def guest_email(guest, rows, facts):
    """The confirmation: the sessions, where, the joining link (when there is one) and the calendar buttons."""
    from config.engage.emails import BLUE, SOFT, frame, plain_text, section
    page = guest.page
    mine = site(guest_address(guest))
    calendar = site(reverse("event-guest-calendar", args=[page.slug, guest.key]))
    google = google_link(page, rows, facts, links=True, mine=mine)
    coming = ahead(rows, timezone.now())
    found = {row["link"] for row in coming if row["link"]}
    title = f"You're registered for {page.title}"
    many = len(coming) > 1
    intro = (f"Hello {escape(first_word(guest.name))}, you're in. "
             + ("Here are the sessions, the place and how to join." if many else "Here's when, where and how to join."))
    sessions = [(f"{row['day']}, {row['time']}", row["title"], "") for row in coming]
    join = []
    if facts["place"]:
        join.append((facts["place"], "In person", ""))
    if facts["online"]:
        if len(found) == 1:
            link = next(iter(found))
            join.append(("Join on Google Meet" if "meet.google" in link else "Join online", "Online", link))
        elif found:
            join += [(f"Join online on {row['short']}", "Online", row["link"]) for row in coming if row["link"]]
        else:
            join.append(("Online", "The joining link will be on your registration page before the session.", mine))
    yours = [("Add to another calendar", "Apple Calendar, Outlook and others", calendar),
             ("Your registration page", "The joining link, any changes and a button to cancel", mine)]
    body = (section("The sessions" if many else "The session", sessions) + section("How to join", join)
            + section("Your registration", yours))
    join_url = site(reverse("portal-home"))
    footer = (f"You're getting this because you registered for {escape(page.title)} on diginorth.net. Can't come? Cancel on "
              f'<a href="{mine}" style="color:{SOFT}">your registration page</a>. Want to keep building after the event? '
              f'<a href="{join_url}" style="color:{BLUE}">Join DigiNorth</a>.')
    button = ("Add to Google Calendar", google) if google else ("Open your registration page", mine)
    html = frame(title, intro, body, button, footer, preheader=f"{facts['days']}{', ' + facts['time'] if facts['time'] else ''}")
    text = plain_text(title, f"Hello {first_word(guest.name)}, you're in.",
                      [("The sessions" if many else "The session", sessions), ("How to join", join), ("Your registration", yours)],
                      button, f"You're getting this because you registered for {page.title} on diginorth.net. "
                              f"Can't come? Cancel on your registration page: {mine}\nJoin DigiNorth: {join_url}")
    return title, html, text


def send_confirmation(guest, rows, facts, now):
    from config.people.invitations import deliver_email
    subject, html, text = guest_email(guest, rows, facts)
    try:
        deliver_email(guest.email, subject, html, text, idempotency_key=f"event-guest-{guest.key}-{now:%Y%m%d%H%M}")
    except Exception as error:  # noqa: BLE001 - the registration is saved; the page shows everything too
        logger.warning("Event confirmation for guest %s was not sent (%s).", guest.pk, type(error).__name__)
        return False
    m.EventGuest.objects.filter(pk=guest.pk).update(emailed=now)
    return True


def save_guest(page, data, joining, source, now):
    """Returns (guest, new). An address already on the list keeps its registration: nothing about it is shown."""
    email = data["email"].strip().lower()
    with transaction.atomic():
        guest = m.EventGuest.objects.select_for_update().filter(page=page, email=email).first()
        if guest:
            if guest.cancelled:
                guest.cancelled, guest.name, guest.joining = None, data["name"], joining
                guest.save(update_fields=["cancelled", "name", "joining"])
            return guest, False
        try:
            with transaction.atomic():
                return m.EventGuest.objects.create(page=page, name=data["name"], email=email, joining=joining,
                                                   source=source[:40]), True
        except IntegrityError:   # the same address, sent twice at once
            return m.EventGuest.objects.get(page=page, email=email), False


# ---- Pages -----------------------------------------------------------------------------------------------------------

def context_of(request, page, now):
    rows = sessions_of(page, now)
    if not rows:
        raise Http404
    facts = facts_of(rows)
    flyer, small, pictured = flyer_of(rows)
    coming = ahead(rows, now)
    still_open = page.open and any(row["meeting"].starts > now for row in coming)
    return {"event": page, "rows": rows, "facts": facts, "flyer": flyer, "small": small, "coming": coming,
            "taking": still_open, "ended": not coming, "page_address": address(page),
            "share_image": share_picture(pictured), "public_start": True}


@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def page(request, slug):
    event = get_object_or_404(m.EventPage, slug=slug)
    now = timezone.now()
    context = context_of(request, event, now)
    facts, rows = context["facts"], context["rows"]
    workspace = member_of(request.user)
    staff = request.user.is_authenticated and workspace is None
    form = GuestForm(request.POST if request.method == "POST" and request.POST.get("op") == "guest" else None,
                     hybrid=facts["hybrid"], online=facts["online"])
    status = 200
    if request.method == "POST":
        op = request.POST.get("op")
        if not context["taking"]:
            messages.info(request, "Registration for this event is closed.")
            return redirect(address(event))
        if op == "member" and workspace:
            if register_member(workspace, event, now):
                messages.success(request, "You're registered. It's on your Meetings page too.")
            return redirect(address(event) + "#register")
        if op == "guest" and not workspace and form.is_valid():
            data = form.cleaned_data
            if data["website"]:
                return redirect(address(event))
            email = data["email"].strip().lower()
            if not allowed(request, email):
                form.add_error(None, "That's a lot of registrations from here. Wait a few minutes, then try again.")
                status = 429
            else:
                joining = form.fixed or data["joining"]
                guest, new = save_guest(event, data, joining, request.GET.get("from", "")[:40], now)
                if new or not guest.emailed or guest.emailed < now - RESEND_AFTER:
                    sent = send_confirmation(guest, rows, facts, now)
                else:
                    sent = True
                if new:
                    if not sent:
                        messages.warning(request, "You're registered, but the email didn't go out. Keep this page: it has everything.")
                    return redirect(guest_address(guest))
                messages.success(request, f"That address is already registered. We've sent the details to {email} again.")
                return redirect(address(event) + "#register")
        elif op == "guest":
            status = 400
    registered = bool(workspace and member_registered(workspace, event, now))
    mine = site(address(event)) if registered else ""
    context.update({
        "form": form, "workspace": workspace, "staff": staff, "registered": registered,
        "sign_in": reverse("login") + "?" + urlencode({"next": address(event)}),
        "google": google_link(event, rows, facts, links=registered, mine=mine),
        "calendar": reverse("event-calendar", args=[event.slug]),
        "show_links": registered, "next_link": next((row for row in context["coming"] if row["link"]), None),
        "manage": staff and _is_manager(request),
    })
    return render(request, "portal/event.html", context, status=status)


def _is_manager(request):
    from django.core.exceptions import PermissionDenied
    from config.engage.views import manager
    try:
        manager(request)
        return True
    except PermissionDenied:
        return False


@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def guest(request, slug, key):
    row = get_object_or_404(m.EventGuest.objects.select_related("page"), key=key, page__slug=slug)
    now = timezone.now()
    context = context_of(request, row.page, now)
    if request.method == "POST":
        op = request.POST.get("op")
        if op == "cancel" and not row.cancelled:
            row.cancelled = now
            row.save(update_fields=["cancelled"])
            messages.success(request, "Your registration is cancelled. Changed your mind? You can register again below.")
        elif op == "restore" and row.cancelled and context["taking"]:
            row.cancelled = None
            row.save(update_fields=["cancelled"])
            messages.success(request, "You're registered again.")
        return redirect(guest_address(row))
    mine = site(guest_address(row))
    rows, facts = context["rows"], context["facts"]
    context.update({
        "guest": row, "registered": not row.cancelled, "show_links": not row.cancelled, "mine": mine,
        "google": google_link(row.page, rows, facts, links=True, mine=mine),
        "calendar": reverse("event-guest-calendar", args=[row.page.slug, row.key]),
        "next_link": next((r for r in context["coming"] if r["link"]), None), "join_url": reverse("portal-home"),
        "session_links": [] if len(context["coming"]) < 2 or weekly(context["coming"]) else
                         [(r["short"], session_google_link(row.page, r, facts, links=True, mine=mine)) for r in context["coming"]],
    })
    response = render(request, "portal/event.html", context)
    response["X-Robots-Tag"] = "noindex"
    return response


@require_safe
def calendar(request, slug):
    """The page's sessions for any calendar. A registered member's copy holds the joining link; anyone else's doesn't."""
    event = get_object_or_404(m.EventPage, slug=slug)
    now = timezone.now()
    context = context_of(request, event, now)
    workspace = member_of(request.user)
    links = bool(workspace and member_registered(workspace, event, now))
    return calendar_response(event, calendar_file(event, context["rows"], context["facts"], links=links,
                                                  mine=site(address(event)) if links else ""))


@require_safe
def guest_calendar(request, slug, key):
    row = get_object_or_404(m.EventGuest.objects.select_related("page"), key=key, page__slug=slug, cancelled__isnull=True)
    context = context_of(request, row.page, timezone.now())
    return calendar_response(row.page, calendar_file(row.page, context["rows"], context["facts"], links=True,
                                                     mine=site(guest_address(row))))


# ---- Staff: who has registered ---------------------------------------------------------------------------------------

def registered_members(page):
    meetings = page.meetings.filter(demo=False)
    regs = (m.Registration.objects.filter(meeting__in=meetings, response=m.Registration.Response.ACCEPTED)
            .select_related("participant__identity__user").order_by("responded"))
    people = {}
    for reg in regs:
        entry = people.setdefault(reg.participant_id, {"workspace": reg.participant, "count": 0, "first": reg.responded})
        entry["count"] += 1
    return list(people.values())


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def registrations(request, slug):
    from config.engage.views import manager
    context = manager(request)
    event = get_object_or_404(m.EventPage, slug=slug)
    now = timezone.now()
    if request.method == "POST":
        op = request.POST.get("op")
        if op in ("open", "close"):
            event.open = op == "open"
            event.save(update_fields=["open"])
            messages.success(request, "Registration is open again." if event.open else "Registration is closed. The page still shows the event.")
        return redirect("event-registrations", slug=event.slug)
    page_context = context_of(request, event, now)
    guests = list(event.guests.all())
    members = registered_members(event)
    accounts = set(EmailIdentity.objects.filter(email__in=[g.email for g in guests]).values_list("email", flat=True))
    accounts = {email.lower() for email in accounts}
    if request.GET.get("download") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{event.slug}-registrations.csv"'
        out = csv.writer(response)
        out.writerow(["Name", "Email", "Kind", "How they'll join", "Came from", "Registered", "Cancelled"])
        for row in members:
            user = row["workspace"].identity.user
            out.writerow([user.get_full_name(), row["workspace"].identity.email, "Member", "", "",
                          timezone.localtime(row["first"]).strftime("%Y-%m-%d %H:%M") if row["first"] else "", ""])
        for g in guests:
            out.writerow([g.name, g.email, "Guest" + (" (has an account)" if g.email in accounts else ""), g.get_joining_display(),
                          g.source, timezone.localtime(g.created).strftime("%Y-%m-%d %H:%M"),
                          timezone.localtime(g.cancelled).strftime("%Y-%m-%d %H:%M") if g.cancelled else ""])
        return response
    active = [g for g in guests if not g.cancelled]
    missing = [row for row in page_context["coming"] if row["online"] and not row["link"]]
    base = site(address(event))
    return render(request, "portal/event_registrations.html", {
        **context, "heading": event.title, "active_nav": "Insights", "operations_page": True, "event": event,
        "address": base, "examples": [f"{base}?from={word}" for word in ("whatsapp", "instagram", "x")],
        "guests": guests, "members": members, "accounts": accounts, "missing": missing, "rows": page_context["rows"],
        "figures": {"total": len(members) + len(active), "members": len(members), "guests": len(active),
                    "in_person": sum(g.joining == m.EventGuest.Joining.IN_PERSON for g in active),
                    "online": sum(g.joining == m.EventGuest.Joining.ONLINE for g in active),
                    "cancelled": len(guests) - len(active), "unsent": sum(not g.emailed for g in active)},
    })
