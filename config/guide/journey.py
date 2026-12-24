"""Where each person is on their way in: the Getting started list, the greeting and the wording of the next step.
Everything is worked out from the records each time, so it is right on any device and ticks itself off."""
from django.urls import reverse
from django.utils import timezone

from config.accounts.models import Role
from config.operations import models as m, policies as p
from config.operations.mail_delivery import allowed as uses_mail
from config.people.access import memberships
from config.people.models import Capability, Invitation, Profile
from config.people.onboarding import onboarding, profile_progress

from .models import GuideProgress, Suggestion


def progress_for(identity):
    return GuideProgress.objects.filter(identity=identity).first() or GuideProgress(identity=identity)


def onboarding_for(workspace):
    """A member's onboarding steps, worked out the same way as on their home page."""
    if workspace.role != Role.MEMBER:
        return None
    profile = Profile.objects.filter(identity=workspace.identity).defer("photo").first() or Profile(identity=workspace.identity)
    member = memberships(workspace).filter(identity=workspace.identity).first()
    return onboarding(member, profile, workspace.scope, actor=workspace)


def greeting(name):
    hour = timezone.localtime().hour
    part = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
    return f"Good {part}, {name}" if name else f"Good {part}"


def suggestion(key, url):
    """A next step in words management can change. Falls back to plain wording if the row was removed."""
    row = Suggestion.objects.filter(key=key).first()
    if not row:
        return {"title": key.replace("-", " ").capitalize(), "detail": "", "label": "Open", "url": url, "minutes": None}
    return {"title": row.title, "detail": row.detail, "label": row.label, "url": url, "minutes": row.minutes}


def item(key, title, detail, done, url, label, action=""):
    return {"key": key, "title": title, "detail": detail, "done": bool(done), "url": url, "label": label, "action": action}


def checklist(workspace, progress, onboarding=None):
    """The first things worth doing in this role, each ticked when the records show it is done."""
    toured = bool(progress.tours.get("welcome", {}).get("finished"))
    tour = item("tour", "Take the quick tour", "Two minutes to see where everything is.", toured, "", "Start the tour", action="tour")
    profile = Profile.objects.filter(identity=workspace.identity).defer("photo").first() or Profile(identity=workspace.identity)
    profile_percent = profile_progress(profile)["percent"]
    profile_done = profile_percent == 100
    profile_url = reverse("people:action", args=["profile", 0])
    items = []
    if workspace.role == Role.MEMBER:
        attended = m.Attendance.objects.filter(present=True, registration__participant=workspace).exists()
        handed_in = m.Task.objects.filter(assignee=workspace, submissions__isnull=False).exists()
        items = [item("account", "Create your account", "You are signed in, so this is done.", True, "", ""),
                 item("profile", "Complete your profile", f"{profile_percent}% done. Add the rest so DigiNorth can match you with the right program.", profile_done, profile_url, "Complete my profile")]
        if onboarding and onboarding.get("steps"):
            items.append(item("onboarding", "Finish your onboarding steps", f"{onboarding['percent']}% done so far.",
                              onboarding["state"] == "Completed", reverse("people:index") + "#onboarding", "See my steps"))
        items += [item("program", "Join a program", "Programs are how members learn together.",
                       p.records(workspace, "enrollment").exists(), reverse("operations:index", args=["programs"]) + "?tab=catalog", "See programs"),
                  item("meeting", "Attend your first meeting", "Meet your cohort and coordinators.", attended, reverse("operations:index", args=["meetings"]), "See meetings"),
                  item("task", "Hand in your first task", "Open a task, do the work and submit it.", handed_in, reverse("operations:index", args=["work"]), "See my tasks"),
                  tour]
    elif workspace.role == Role.AMBASSADOR:
        items = [item("profile", "Complete your profile", "So the members you support know who you are.", profile_done, profile_url, "Complete my profile"),
                 tour,
                 item("outreach", "Record your first outreach", "Log an outreach activity in one of your campaigns.",
                      m.Outreach.objects.filter(ambassador=workspace).exists(), reverse("operations:index", args=["community"]), "Open campaigns"),
                 item("report", "Hand in an activity report", "Reports show the work you have done.",
                      m.Task.objects.filter(assignee=workspace, report=True, submissions__isnull=False).exists(),
                      reverse("operations:index", args=["work"]) + "?tab=reports", "See my reports")]
    else:
        items = [tour]
        if not workspace.identity.user.get_full_name():
            items.insert(0, item("name", "Add your name", "So people know who they are hearing from.", False, profile_url, "Add my name"))
        if p.can_manage(workspace, "programs"):
            items.append(item("cohort", "Set up a cohort", "Group members who learn together.", p.records(workspace, "cohort").exists(),
                              reverse("operations:action", args=["cohort", "create", 0]), "New cohort"))
        if workspace.people_grants.filter(capability=Capability.INVITE).exists():
            items.append(item("invite", "Invite a member or staff", "Send someone a link to join this workspace.",
                              Invitation.objects.filter(scope=workspace.scope).exists(), reverse("invitations:new"), "Invite someone"))
        if p.can_manage(workspace, "work"):
            items.append(item("task", "Assign a task", "Give someone work with a deadline and a reviewer.", p.records(workspace, "task").exists(),
                              reverse("operations:action", args=["task", "create", 0]), "Assign a task"))
        if p.can_manage(workspace, "meetings"):
            items.append(item("meeting", "Schedule a meeting", "Invite people and record who came.", p.records(workspace, "meeting").exists(),
                              reverse("operations:action", args=["meeting", "create", 0]), "Schedule a meeting"))
        if uses_mail(workspace):
            items.append(item("campaign", "Launch an email campaign", "Invite your contacts to join DigiNorth.", m.OutreachCampaign.objects.exists(),
                              reverse("campaigns") + "?new=1#new", "New campaign"))
    done = sum(row["done"] for row in items)
    upcoming = next((row for row in items if not row["done"]), None)
    # The list shows the next three open steps; finished ones and the rest wait behind "Show all".
    open_steps = [row["key"] for row in items if not row["done"]]
    later = set(open_steps[3:])
    return {"items": items, "done": done, "total": len(items), "percent": round(100 * done / len(items)) if items else 100,
            "next": upcoming, "complete": upcoming is None, "hidden": progress.checklist_hidden,
            "later": later, "extra": bool(later) or done > 0}


def members_without_cohort(workspace):
    """Active members in this workspace who are not in any cohort yet."""
    return (memberships(workspace).filter(status="active").exclude(pk__in=m.Enrollment.objects.values("member")).count()
            if p.can_manage(workspace, "programs") else 0)
