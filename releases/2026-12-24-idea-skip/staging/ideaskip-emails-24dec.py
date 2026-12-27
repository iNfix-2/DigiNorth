# 24 Dec, as the user asked ("yes, put it live and email them"), on the LIVE site, after the idea-skip change went live:
# one personal email each to the people whose application stopped at the idea step or at the PDF on the last step.
# Their button opens their onboarding checklist (sign-in keeps that destination). Sent by the 10-minute engagement timer.
# Anyone who has sent their application since, or stopped these emails, is left out.
# DRY=1 (default) writes them inside a transaction and rolls it back: nothing is kept or sent. DRY=0 keeps them.
import os
from html import escape

from django.db import transaction
from django.urls import reverse

from config.accounts.models import RoleAssignment
from config.engage import delivery
from config.engage.emails import SOFT, first_name, frame, go_link, member_footer, member_footer_text, plain_text
from config.engage.models import Email
from config.engage.news import intake_stop_link
from config.operations.models import OutreachOptOut
from config.people.approvals import progress
from config.people.models import ApplicantIntake

DRY = os.environ.get("DRY", "1") != "0"
ACTOR = RoleAssignment.objects.get(pk=1, active=True)
EXPECTED = {18: "idea", 22: "idea", 45: "idea", 52: "idea", 17: "review", 32: "review", 35: "review", 50: "review"}
CHECKLIST = reverse("intake-checklist")
WORDS = {
    "idea": ("You can skip the idea step now",
             "{first}, you can finish your application now",
             ["Not everyone has an idea when they join, and that's fine. You can now skip the idea step: choose Skip for now, "
              "and share an idea later from My ideas, whenever you're ready.",
              "The idea proposal PDF is optional too. The rest of your application is saved, so it only takes a few minutes to finish."],
             "Finish my application"),
    "review": ("Your DigiNorth application is ready to send",
               "{first}, your application is ready to send",
               ["You've already answered every question, including your idea. The only thing left was the PDF proposal, and it's "
                "now optional.",
                "Open your application, check your answers and press Submit application. If you have a proposal, you can still attach it."],
               "Send my application"),
}


def footers(row, workspace):
    if workspace:
        return member_footer(workspace, "personal"), member_footer_text(workspace, "personal")
    stop = intake_stop_link(row)
    return (f"You're getting this because this address was used for a DigiNorth application. Reply to this email if you have a "
            f'question. <a href="{stop}" style="color:{SOFT}">Stop these emails</a>.',
            f"You're getting this because this address was used for a DigiNorth application. Reply to this email if you have a "
            f"question.\nStop these emails: {stop}")


def build(row, workspace, kind, email_id):
    subject, heading, lines, label = WORDS[kind]
    first = first_name(workspace) if workspace else first_name(name=row.name)
    title = heading.format(first=first) if first else heading.split(", ", 1)[1].capitalize()
    lines = lines + ["John and the DigiNorth team"]
    button = (label, go_link(email_id, CHECKLIST))
    html_footer, text_footer = footers(row, workspace)
    html = frame(title, "<br><br>".join(escape(line) for line in lines), "", button, html_footer, preheader=lines[0][:110])
    return subject, html, plain_text(title, "\n\n".join(lines), [], button, text_footer)


with transaction.atomic():
    written, left_out = [], []
    for pk, expected in EXPECTED.items():
        row = ApplicantIntake.objects.select_related("identity__user").get(pk=pk)
        _, done, step = progress(row)
        if row.application_id or step != expected:
            left_out.append((row.name, f"now at {'sent' if row.application_id else step}")); continue
        workspace = RoleAssignment.objects.filter(identity=row.identity, role="member", active=True).first()
        if (workspace and delivery.unsubscribed(workspace, Email.Kind.PERSONAL)) or OutreachOptOut.objects.filter(email__iexact=row.email).exists():
            left_out.append((row.name, "stopped these emails")); continue
        email = delivery.queue(Email.Kind.PERSONAL, f"personal:ideaskip:{row.pk}", row.email,
                               lambda email_id, r=row, w=workspace, k=expected: build(r, w, k, email_id),
                               workspace=workspace, intake=row, queued_by=ACTOR)
        if email is None:
            left_out.append((row.name, "already written")); continue
        written.append((row.name, expected, "member" if workspace else "applicant", email.status, email.subject))
    for item in written:
        print("  written:", *item)
    print("  left out:", left_out)
    for kind in ("idea", "review"):
        sample = Email.objects.filter(key__startswith="personal:ideaskip:", intake__pk__in=[k for k, v in EXPECTED.items() if v == kind]).order_by("pk").first()
        if sample:
            print(f"\n  SAMPLE ({kind}) to {sample.intake.name}:\n" + "\n".join("    " + line for line in sample.text.splitlines()))
            if DRY:
                open(f"/tmp/claude-1000/s/251616821736/scratchpad/ideaskip-{kind}.html", "w").write(sample.html)
    if DRY:
        transaction.set_rollback(True)
        print("DRY RUN: rolled back; nothing kept or sent.")
    else:
        print("KEPT. The 10-minute engagement timer sends them.")
