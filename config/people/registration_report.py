"""Everyone who has registered: people still filling in the form, and applications already sent."""
from collections import Counter

from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

from config.operations.templatetags.ui import readable, said

from .models import ApplicantIntake, PortalApplication
from .rows import person_name


def in_progress():
    return ApplicantIntake.objects.filter(application=None).annotate(
        normalized_email=Lower("email")
    ).exclude(normalized_email__in=PortalApplication.objects.values_list(Lower("email"), flat=True))


def registration_counts():
    started = in_progress().count()
    submitted = PortalApplication.objects.count()
    return {"all": started + submitted, "started": started, "submitted": submitted}


ACTIONS = {
    "Submitted": "Assign a reviewer and review the application",
    "Under Review": "Complete the review",
    "More Information Required": "Follow up on requested information",
    "Shortlisted": "Decide on membership and placement",
    "Invited": "Check the membership invitation",
    "Onboarded": "Review team placement and contributions",
    "Waitlisted": "Revisit availability",
    "Declined": "Review closed",
}


def approval_fields(row):
    from .approvals import LABELS, progress
    approval=getattr(row,"approval",None)
    return dict(approval_label="Approved" if approval else "Pending",next_section=LABELS[progress(row)[2]] if row and not row.application_id else "Complete",
                email_state=approval.delivery if approval else "",account_issue=approval.issue if approval else "")


def intake_stage(intake):
    """Where someone is before they send their application, and what the team can do about it."""
    if intake.identity_id:
        return "Completing checklist", "Remind them to finish their application"
    if intake.provider_id:
        return "Awaiting activation", "Ask if the account link reached them"
    if intake.mail_error:
        return "Email needs attention", "Check the email address with them"
    return "Email queued", "Wait for the account email to go out"


def intake_entry(intake):
    from .approvals import progress
    stage, action = intake_stage(intake)
    sequence, done, _ = progress(intake)
    personal = intake.draft.get("personal", {})
    return dict(**approval_fields(intake), name=intake.name, email=intake.email, phone=personal.get("phone", ""),
                progress=f"{done} of {len(sequence)} sections complete", percent=100 * done // len(sequence),
                institution=personal.get("institution", ""), stage=stage, action=action, reviewer=intake.reviewer,
                follow_up=intake.follow_up, intake=intake, reference=intake.reference, date=intake.requested)


def application_entry(app):
    action = ACTIONS.get(app.status, "Open the application")
    if app.status == "Submitted" and app.reviewer_id:
        action = "Review the application"
    return dict(**approval_fields(getattr(app, "applicantintake", None)), name=app.full_name, email=app.email, phone=app.phone,
                institution=app.institution, stage=app.status, action=action,
                reviewer=app.reviewer, follow_up=app.follow_up, app=app, reference=app.reference, date=app.submitted)


def application_entries(applications):
    return [application_entry(app) for app in applications.select_related(
        "reviewer__identity__user", "applicantintake__activity", "applicantintake__identity__user", "applicantintake__approval",
    ).order_by("-submitted")]


def registration_rows(started_only=False):
    rows = [intake_entry(intake) for intake in in_progress().select_related("reviewer__identity__user", "approval", "activity", "identity__user")]
    if not started_only:
        rows += application_entries(PortalApplication.objects.all())
    return sorted(rows, key=lambda row: row["date"], reverse=True)


def report_row(entry):
    """One line in the list, for operations/rows.html. attach_activity() fills in when someone was last seen."""
    seen, follow_up = entry["last_seen"] or entry["last_login"], entry["follow_up"]
    facts = [
        ("mail", entry["email"]), ("building-2", entry["institution"]),
        ("circle-check", "Membership approved" if entry["approval_label"] == "Approved" else ""),
        ("clock", "Online now" if entry["recent"] else said(seen, "Last seen") if seen else ""),
        ("user-round", f"With {person_name(entry['reviewer'].identity)}" if entry["reviewer"] else ""),
        ("circle-alert" if follow_up and follow_up < timezone.localdate() else "calendar-days", f"Follow up {readable(follow_up)}" if follow_up else ""),
    ]
    if "app" in entry:
        url = reverse("portal-detail", args=[entry["app"].pk])
    else:
        url = reverse("registration-activity", args=[entry["intake"].reference])
    percent = entry.get("percent")
    return {"title": entry["name"], "url": url, "facts": [(icon, text) for icon, text in facts if text], "status": entry["stage"],
            "description": f"Next: {entry['action'][0].lower()}{entry['action'][1:]}", "person": True, "progress": percent, "progress_label": "Form"}


def trends(applications):
    """Who applies and what they want, as (title, kind, pairs) for the charts."""
    months, pathways, interests, topics, cities = (Counter() for _ in range(5))
    for submitted, chosen, learning, city in applications.values_list("submitted", "interests", "skills__topics", "city").iterator():
        months[timezone.localtime(submitted).date().replace(day=1)] += 1
        pathways[" and ".join(key for key in ("Idea development", "Skills development") if key in chosen) or "Other interests"] += 1
        interests.update(chosen)
        topics.update(learning or [])
        cities[city or "Not given"] += 1
    charts = [("Applications by month", "columns", [(f"{month:%b %y}", total) for month, total in sorted(months.items())[-12:]])]
    charts += [(title, "bars", counts.most_common(8)) for title, counts in (
        ("What they came for", pathways), ("Interests", interests), ("Skills they want", topics), ("Where they live", cities))]
    return [(title, kind, pairs) for title, kind, pairs in charts if len(pairs) > (kind == "bars")]  # one bar alone compares nothing
