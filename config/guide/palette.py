"""Everything the Ctrl+K box can open for this person, each with the everyday words people use for it.
Built from what they may do, so nobody is offered a page they cannot open."""
from django.urls import reverse

from config.accounts.models import Role, Scope
from config.dashboard.live import shortcuts
from config.operations.mail_delivery import allowed as uses_mail
from config.operations.policies import reviews_applications

SECTIONS = {
    "Home": "home dashboard overview start next step today",
    "People": "people members directory profile onboarding staff ambassadors",
    "Work": "work tasks assignments submit hand in deadline due review homework",
    "Meetings": "meetings meeting schedule attend calendar join call event",
    "Programs": "programs program cohort learning course track enroll class phase resources",
    "Innovation": "innovation projects project ideas idea build prototype team milestone",
    "Mail": "mail email inbox newsletter send message write",
    "Community": "community feed posts share update question chat talk members friends announcements opportunities news outreach",
    "Insights": "insights reports report analytics growth performance statistics numbers",
}
SHORTCUTS = {
    "Create a task": "assign task give work new task",
    "Submit an idea": "share idea suggest propose",
    "Find a program": "join program cohort apply learn course",
    "See opportunities": "opportunities jobs internships events",
    "Update my profile": "edit profile change details photo name bio",
    "Record outreach": "outreach activity log record",
    "My assigned members": "my members assigned support",
    "Schedule a meeting": "new meeting plan invite calendar",
    "Invite a member": "invite add member staff new person",
    "Post an announcement": "announce post news publish",
}


def entry(title, url, icon, words, kind="Page", action=""):
    return {"title": title, "url": url, "icon": icon, "words": words, "kind": kind, "action": action}


def actions(workspace, navigation, can_edit=False):
    member = workspace.role == Role.MEMBER
    rows = []
    for label, icon in navigation:
        if label == "Home":
            url = reverse("dashboard")
        elif label == "Mail":
            url = reverse("workspace-mail")
        elif label == "People":
            url = reverse("people:index")
        elif label == "Community":
            url = reverse("community-feed")
        else:
            url = reverse("operations:index", args=[label.lower()])
        title = "My profile" if label == "People" and member else "My tasks" if label == "Work" and member else label
        rows.append(entry(title, url, icon, SECTIONS.get(label, label.lower())))
    for label, icon, url in shortcuts(workspace):
        rows.append(entry(label, url, icon, SHORTCUTS.get(label, ""), "Action"))
    if member:
        rows += [entry("Where is my cohort?", reverse("operations:index", args=["programs"]), "layers", "cohort my group class where", "Answer"),
                 entry("Submit my work", reverse("operations:index", args=["work"]), "clipboard-check", "submit hand in upload task work finished", "Answer"),
                 entry("Projects to join", reverse("open-projects"), "folder-kanban", "projects join build team discover looking for people", "Action")]
    rows += [entry("Share an update", reverse("community-feed") + "#post-body", "message-square", "post share update ask question show what I made write feed", "Action"),
             entry("Members", reverse("members"), "users", "members directory people who is here find skills collaborators classmates", "Page"),
             entry("Weekly challenge", reverse("challenges"), "flag", "challenge weekly points streak badges leaderboard", "Page"),
             entry("Announcements", reverse("operations:index", args=["community"]), "megaphone", "announcements opportunities news outreach campaigns partnerships", "Page")]
    if workspace.role == Role.MANAGEMENT:
        rows.append(entry("Set a weekly challenge", reverse("challenge-new"), "flag", "new challenge create set weekly points", "Action"))
    if reviews_applications(workspace):
        rows.append(entry("Review applications", reverse("portal-queue"), "clipboard-list", "applications registrations applicants review approve new members", "Action"))
    if uses_mail(workspace):
        rows += [entry("Write an email", reverse("workspace-mail") + "?compose=new", "square-pen", "write email send newsletter message compose bulk", "Action"),
                 entry("Audience", reverse("mail-crm"), "users", "contacts audience directory list people emails", "Page"),
                 entry("Import contacts", reverse("mail-crm") + "?import=1#import", "upload", "import upload contacts excel csv spreadsheet list", "Action"),
                 entry("Campaigns", reverse("campaigns"), "megaphone", "campaigns invitations outreach results tracking", "Page"),
                 entry("New email campaign", reverse("campaigns") + "?new=1#new", "send", "new campaign invite invitation recruit send", "Action"),
                 entry("Community growth", reverse("campaigns") + "?growth=1", "chart-no-axes-column-increasing", "growth funnel registrations conversion", "Page")]
    if can_edit:
        rows.append(entry("Guidance", reverse("guide-manage"), "compass", "guidance help articles tours tooltips onboarding edit", "Page"))
        rows += [entry("Engagement", reverse("engagement"), "activity", "engagement visits time spent active members away weekly email reminders come back", "Page"),
                 entry("Open a project to new members", reverse("open-projects") + "#manage", "folder-kanban", "open project join requests team members recruit", "Action")]
    # Same rule as the Shared links page itself (engage.views.manager), so nobody is offered a page they can't open.
    if workspace.role == Role.MANAGEMENT and workspace.scope == Scope.ECOSYSTEM and not workspace.identity.development_only:
        rows += [entry("Shared links", reverse("share-links"), "link", "shared links whatsapp group invite link track tracking who joined registered came back share address", "Page"),
                 entry("Make a shared link", reverse("share-links") + "#new-link", "link", "new link create make whatsapp group invite share track", "Action"),
               entry("New projects to look at", reverse("new-projects"), "folder-kanban", "new projects members started check list approve forex waiting look", "Page")]
    rows += [entry("Notifications", reverse("operations:inbox"), "bell", "notifications alerts messages unread", "Page"),
             entry("Account settings", reverse("operations:account"), "settings", "account settings password sign in", "Page"),
             entry("Notification preferences", reverse("operations:notification-preferences"), "bell", "notification preferences email alerts turn off", "Page"),
             entry("Change password", reverse("password_change"), "lock", "password change reset security", "Action"),
             entry("Take the tour", "", "compass", "tour tutorial walkthrough guide restart how to use", "Help", "tour"),
             entry("Getting started", reverse("dashboard") + "#getting-started", "list-todo", "getting started checklist setup first steps onboarding", "Help"),
             entry("Help and guidance", "", "circle-help", "help support questions faq explain", "Help", "help"),
             entry("Report a problem", "", "circle-alert", "problem bug broken error report support contact", "Help", "report")]
    return rows
