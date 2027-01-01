"""The daily Brain Break reminder (switch bb_remind): at most one a day per member, by phone notification or email.

Never in the quiet hours, never to anyone who opted out, and never on a day they've already solved the daily stage.
The Reminder row is written first, so a job that runs twice still sends once. The email has no scripts: a picture,
a headline, one button and a way to change preferences.
"""
from django.db import IntegrityError, transaction
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from config.accounts.models import Role, RoleAssignment
from config.engage import delivery
from config.engage.emails import BLUE, INK, SOFT, first_name, frame, go_link, site, stop_link
from config.engage.models import Email, Unsubscribe

from . import catalogue, daily, engine
from .models import Preference, Reminder

SEND_FROM, SEND_UNTIL = 9, 19     # Lagos hours for the daily reminder, well inside the quiet-hours rule
EMAIL_KIND = Email.Kind.BRAINBREAK


def subject(game, name):
    template = game.subject
    if name:
        return template.format(name=name)
    rest = template.split("{name}, ", 1)[-1]
    return rest[:1].upper() + rest[1:]


def build_email(member, row):
    """(subject, html, text) for one member's daily pick. Used by the job and by the staging preview."""
    game = catalogue.game(row.game)
    name = first_name(member)
    art = site(static(f"brainbreak/art/{game.id}-email.png"))
    prefs = site(reverse("brainbreak:preferences"))

    def build(email_id):
        play = go_link(email_id, daily.link(row, "email"))
        body = (f'<tr><td style="padding:4px 28px 8px"><img src="{art}" width="504" alt="{escape(game.topic.get("alt", game.title))}" '
                f'style="display:block;width:100%;max-width:504px;height:auto;border:0;border-radius:16px"></td></tr>'
                f'<tr><td style="padding:10px 28px 0;color:{INK};font-size:16px;line-height:1.6">{escape(game.blurb)}<br>'
                f'<span style="color:{SOFT}">{escape(game.minutes)}.</span></td></tr>')
        footer = (f'<a href="{prefs}" style="color:{BLUE}">Manage email preferences</a> · '
                  f'<a href="{stop_link(member.pk, EMAIL_KIND)}" style="color:{SOFT}">Stop Brain Break emails</a><br>'
                  "You're getting this because you're a DigiNorth member and Brain Break reminders are on.")
        html = frame("Daily Brain Break", "", body, ("Play now", play), footer, preheader=f"{game.blurb} {game.minutes}.")
        text = "\n".join([subject(game, name), "", "Daily Brain Break", game.blurb, f"{game.minutes}.", "",
                          f"Play now: {play}", "", f"Manage email preferences: {prefs}",
                          f"Stop Brain Break emails: {stop_link(member.pk, EMAIL_KIND)}"])
        return subject(game, name), html, text
    return build


def wants(member, channel):
    pref = Preference.objects.filter(member=member).first()
    if channel == "email":
        return (pref is None or pref.email) and not Unsubscribe.objects.filter(workspace=member, kind=EMAIL_KIND).exists()
    return pref is None or pref.push


def has_phone(member, now):
    from config.mobile.models import DeviceSession
    user = member.identity.user
    return DeviceSession.objects.filter(user=user, expires__gt=now, push_enabled=True, platform__in=["ios", "android"]).exclude(push_token="").exists()


def send_daily(now=None, write=print):
    """Write today's reminders. Returns how many were written (email rows queued plus push notices)."""
    if not (engine.on(engine.SWITCH) and engine.on(engine.REMIND)):
        return 0
    now = now or timezone.now()
    local = now.astimezone(daily.LAGOS)
    if not (SEND_FROM <= local.hour < SEND_UNTIL):
        return 0
    day = daily.today(now)
    written = 0
    members = (RoleAssignment.objects.filter(role=Role.MEMBER, active=True, identity__development_only=False)
               .select_related("identity__user"))
    for member in members:
        if not engine.can_play(member) or Reminder.objects.filter(member=member, day=day).exists():
            continue
        row = daily.pick(member, day)
        if row is None or daily.done(member, row):
            continue
        channel = "push" if wants(member, "push") and has_phone(member, now) else "email" if wants(member, "email") else ""
        if not channel or (channel == "email" and not member.identity.email):
            continue
        try:
            with transaction.atomic():
                Reminder.objects.create(member=member, day=day, channel=channel)
                if channel == "push":
                    from config.engage.community import tell
                    game = catalogue.game(row.game)
                    tell(member, f"engage:brainbreak:{day.isoformat()}", subject(game, first_name(member)),
                         f"{game.blurb} {game.minutes}.", daily.link(row, "push"))
                else:
                    delivery.queue(EMAIL_KIND, f"brainbreak:{member.pk}:{day.isoformat()}", member.identity.email,
                                   build_email(member, row), workspace=member)
            written += 1
        except IntegrityError:
            continue  # another run wrote it first
    return written
