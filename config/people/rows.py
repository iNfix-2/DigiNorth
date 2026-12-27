"""People lists: one line for each member, support case, follow-up, appointment or application."""
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role
from config.operations.templatetags.ui import readable, said, when


def person_name(identity):
    """A person's name, or their address until they add one."""
    return identity.user.get_full_name() or identity.email


def line(title, kind, pk, facts, status, icon="", **more):
    """One row for operations/rows.html. A row without an icon shows the person's photo or initials."""
    url = reverse("people:member", args=[pk]) if kind == "member" else reverse("people:record", args=[kind, pk])
    return {"title": title, "url": url, "facts": [(name, text) for name, text in facts if text], "status": status,
            "icon": icon, "person": not icon and "day" not in more, "progress": None, **more}


def member_row(member, status="", photo=False, progress=None, facts=()):
    percent = progress["percent"] if progress else None
    return line(member.name, "member", member.pk, [("", member.reference), *facts], status or member.get_status_display(),
                photo=reverse("people:member_photo", args=[member.pk]) if photo else "",
                progress=percent if percent is not None and percent < 100 else None, progress_label="Onboarding")


def directory_row(tab, row, named=True):
    """named=False leaves out the member's name, for lists that sit on their own page."""
    if tab == "members":
        ambassadors = [person_name(item.ambassador.identity) for item in row.current_support]
        return member_row(row, photo=row.has_photo, progress=row.progress, facts=[
            ("mail", row.identity.email), ("graduation-cap", str(row.program or "")),
            ("life-buoy", f"Supported by {', '.join(ambassadors)}" if ambassadors else "No ambassador yet"),
            ("shield-check", ", ".join(role.get_role_display() for role in row.identity.scoped_roles if role.role != Role.MEMBER)),
        ])
    if tab == "assigned":
        return member_row(row.member, row.get_status_display(), row.member_photo, facts=[
            ("list-todo", f"Onboarding {row.progress['percent']}%" if row.progress["percent"] < 100 else ""),
            ("graduation-cap", str(row.member.program or "")),
            ("calendar-days", said(row.upcoming[0].scheduled, "Follow-up") if row.upcoming else ""),
        ])
    if tab == "cases":
        return line(row.subject, "case", row.pk, [
            ("user-round", row.assignment.member.name if named else ""), ("flag", "" if row.priority == "normal" else f"{row.get_priority_display()} priority"),
            ("clock", said(row.updated, "Updated"))], row.get_status_display(), "life-buoy")
    if tab == "followups":
        return line(row.subject, "followup", row.pk, [("user-round", row.assignment.member.name if named else ""), ("clock", when(row.scheduled))],
                    row.get_status_display(), day=timezone.localtime(row.scheduled))
    if tab == "appointments":
        dates = f"From {readable(row.effective)}" + (f" to {readable(row.expires_on)}" if row.expires_on else "")
        return line(person_name(row.assignment.identity), "appointment", row.pk, [
            ("shield-check", row.assignment.get_role_display()), ("calendar-days", dates), ("file-text", row.responsibility)],
            row.display_status)
    return line(person_name(row.applicant), "application", row.pk, [
        ("", f"APP-{row.pk}"), ("graduation-cap", str(row.program)),
        ("calendar-days", said(row.submitted, "Sent") if row.submitted else ""),
        ("user-round", f"Reviewed by {person_name(row.reviewer.identity)}" if row.reviewer else "No reviewer yet"),
    ], row.get_status_display())
