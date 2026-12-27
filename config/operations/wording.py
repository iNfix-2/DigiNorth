"""Plain words for every form: the page title, the button, and the message after saving."""
from django import forms

FORMS = {
    ("task", "create"): ("Assign a task", "Create task", "Task created."),
    ("task", "edit"): ("Edit task", "Save changes"),
    ("task", "deadline"): ("Change the deadline", "Change deadline", "Deadline changed."),
    ("task", "start"): ("Start work", "Start work", "Work started."),
    ("task", "progress"): ("Update progress", "Save progress", "Progress saved."),
    ("task", "submit"): ("Submit work", "Submit work", "Work submitted."),
    ("task", "blocker"): ("Report a blocker", "Send report", "Blocker reported."),
    ("task", "review"): ("Review work", "Save review", "Review saved."),
    ("task", "resolve"): ("Resolve a blocker", "Mark as resolved", "Blocker resolved."),
    ("task", "publish"): ("Publish assignment", "Publish", "Assignment published."),
    ("task", "reassign"): ("Reassign task", "Reassign task", "Task reassigned."),
    ("task", "cancel"): ("Cancel task", "Cancel this task", "Task cancelled."),
    ("task", "archive"): ("Archive task", "Archive task", "Task archived."),
    ("meeting", "create"): ("Schedule a meeting", "Schedule meeting", "Meeting saved."),
    ("meeting", "edit"): ("Edit meeting", "Save changes"),
    ("meeting", "register"): ("Confirm participation", "Yes, I will attend", "You are on the list."),
    ("meeting", "respond"): ("Respond to invitation", "Send reply", "Reply sent."),
    ("meeting", "invite"): ("Invite participants", "Send invitations", "Invitations sent."),
    ("meeting", "attendance"): ("Record attendance", "Save attendance", "Attendance saved."),
    ("meeting", "decision"): ("Record a decision", "Save decision", "Decision saved."),
    ("meeting", "action-task"): ("Create a task from a decision", "Create task", "Task created."),
    ("meeting", "coordination"): ("Record a coordination note", "Save note", "Note saved."),
    ("program", "create"): ("New program", "Create program", "Program created."),
    ("version", "create"): ("New program version", "Create version", "Program version created."),
    ("version", "track"): ("Add a track", "Add track", "Track added."),
    ("version", "phase"): ("Add a phase", "Add phase", "Phase added."),
    ("version", "requirement"): ("Add a requirement", "Add requirement", "Requirement added."),
    ("version", "version-status"): ("Change program availability", "Save", "Program availability changed."),
    ("cohort", "create"): ("New cohort", "Create cohort", "Cohort created."),
    ("cohort", "edit"): ("Edit cohort", "Save changes"),
    ("cohort", "enroll"): ("Enroll a member", "Enroll member", "Member enrolled."),
    ("cohort", "coordination"): ("Record a coordination note", "Save note", "Note saved."),
    ("resource", "create"): ("New resource", "Add resource", "Resource added."),
    ("resource", "edit"): ("Edit resource", "Save changes"),
    ("enrollment", "progress"): ("Review progression", "Save decision", "Decision saved."),
    ("catalog", "apply"): ("Apply for this program", "Send application", "Application sent."),
    ("idea", "create"): ("Share an idea", "Submit for review"),
    ("idea", "revise"): ("Revise your idea", "Submit for review"),
    ("idea", "evaluate"): ("Evaluate this idea", "Save decision", "Decision saved."),
    ("idea", "convert"): ("Turn this idea into a project", "Create project", "Project created."),
    ("stage", "create"): ("New project stage", "Add stage", "Project stage added."),
    ("project", "create"): ("New project", "Create project", "Project created."),
    ("project", "edit"): ("Edit project", "Save changes"),
    ("project", "project-update"): ("Record a project update", "Save update", "Update saved."),
    ("project", "team"): ("Add a team member", "Add to team", "Team member added."),
    ("project", "end-team"): ("End a team membership", "End membership", "Team membership ended."),
    ("project", "milestone"): ("Add a milestone", "Add milestone", "Milestone added."),
    ("project", "milestone-review"): ("Review a milestone", "Save review", "Review saved."),
    ("project", "stage"): ("Change the project stage", "Change stage", "Stage changed."),
    ("campaign", "create"): ("New campaign", "Create campaign", "Campaign created."),
    ("campaign", "edit"): ("Edit campaign", "Save changes"),
    ("campaign", "outreach"): ("Record outreach", "Save activity", "Outreach recorded."),
    ("campaign", "campaign-invite"): ("Record an invitation", "Save invitation", "Invitation recorded."),
    ("campaign", "verify"): ("Verify outreach", "Mark as verified", "Outreach verified."),
    ("partnership", "create"): ("New partnership", "Create partnership", "Partnership created."),
    ("partnership", "edit"): ("Edit partnership", "Save changes"),
    ("publication", "create"): ("New announcement or opportunity", "Save", "Saved."),
    ("publication", "edit"): ("Edit this update", "Save changes"),
    ("publication", "referral"): ("Record a referral", "Save referral", "Referral saved."),
    ("publication", "acknowledge"): ("Confirm you have read this", "I have read this", "Thank you."),
}

# Questions asked first. Everything else on these forms waits under More options.
ESSENTIAL = {
    ("task", "create"): ("title", "description", "assignee", "due"),
    ("meeting", "create"): ("title", "purpose", "starts", "ends", "format", "location", "online_url", "audience", "flyer", "homepage"),
}
ESSENTIAL["meeting", "edit"] = ESSENTIAL["meeting", "create"]
ESSENTIAL["meeting", "action-task"] = ("decision", *ESSENTIAL["task", "create"])
TASK_MORE, MEETING_MORE = "Reviewer, priority, files and links to other records", "Agenda, coordinators, summary, minutes and status"
MORE = {("task", "create"): TASK_MORE, ("meeting", "action-task"): TASK_MORE,
        ("meeting", "create"): MEETING_MORE, ("meeting", "edit"): MEETING_MORE}

ESSENTIAL["task", "submit"] = ("notes", "link", "evidence")
MORE["task", "submit"] = "A title for this version and any comments"
ESSENTIAL["idea", "create"] = ESSENTIAL["idea", "revise"] = ("title", "problem", "solution", "evidence")
MORE["idea", "create"] = MORE["idea", "revise"] = "Who it is for, what it needs and how long it would take"
REPORT_ORDER = ("title", "period_start", "period_end", "notes", "achievements", "challenges", "next_actions", "link", "evidence", "comments")

# Labels taken from database columns, said the way people would say them. A pair is for one kind of form only.
LABELS = {("idea", "problem"): "What problem does it solve?", ("idea", "solution"): "How would it work?",
          ("idea", "audience"): "Who is it for?", ("idea", "relevance"): "Why does it matter here?",
          ("idea", "resources"): "What would you need to build it?", ("idea", "skills"): "Which skills does it need?",
          ("idea", "duration"): "How long would it take?", ("idea", "commitment"): "How much time can you give?",
          "assignee": "Assign to", "due": "Due date and time", "starts": "Starts", "depends_on": "Comes after task",
          "enrollment": "Participant", "requirement": "Program requirement", "required": "This work is required",
          "team_visible": "Let the whole team see this task", "attachments": "Files", "evidence": "Files",
          "link": "Link to your work", "online_url": "Online meeting link", "external_url": "Link", "demo_url": "Demo link",
          "repository": "Code repository link", "timezone_name": "Time zone", "meeting_type": "Type of meeting",
          "period_start": "Reporting from", "period_end": "Reporting to", "occurred": "When it happened",
          "engagements": "People reached", "member": "Member", "scheduled": "Date and time", "relevance": "Why it matters here",
          "published": "Publish on"}

# What the audit history calls each change. Anything else is named by the message people saw when it was saved.
HISTORY = {
    "assign": "Ambassador changed", "assignment-end": "Ambassador support ended", "support-status": "Support status changed",
    "case-new": "Support case opened", "case-update": "Support case updated", "follow-new": "Follow-up planned",
    "follow-edit": "Follow-up changed", "follow-outcome": "Follow-up outcome recorded", "member-edit": "Membership edited",
    "application": "Application decided", "appointment": "Role appointment changed", "export": "Member list downloaded",
    "onboarding_config": "Onboarding steps changed", "onboarding_progress": "Onboarding progress updated",
    "onboarding_completed": "Onboarding step confirmed", "requirement-review": "Onboarding review updated",
    "invitation_transmission_failed": "Invitation email not sent", "invitation_resent": "Invitation sent again",
    "invitation_transmission_uncertain": "Invitation email may not have been sent", "invitation_revoked": "Invitation cancelled",
    "ops_insights_export": "Insights report downloaded", "ops_task_review": "Work reviewed", "ops_task_progress": "Work progress updated",
    "ops_meeting_create": "Meeting created", "ops_meeting_register": "Attendance confirmed", "ops_meeting_respond": "Meeting invitation answered",
    "ops_meeting_invite": "Meeting invitations sent", "ops_meeting_attendance": "Attendance recorded",
    "ops_meeting_decision": "Meeting decision recorded", "ops_meeting_coordination": "Coordination note saved",
    "ops_cohort_coordination": "Coordination note saved", "ops_enrollment_progress": "Progress decision saved",
    "ops_idea_create": "Idea shared", "ops_idea_revise": "Idea revised", "ops_idea_evaluate": "Idea evaluated",
    "ops_idea_convert": "Idea turned into a project", "ops_project_project-update": "Project update saved",
    "ops_project_stage": "Project stage changed", "ops_project_milestone-review": "Milestone reviewed",
    "ops_publication_create": "Update posted", "ops_publication_edit": "Update edited", "ops_publication_acknowledge": "Update read",
}
DANGER = {("task", "cancel"), ("project", "end-team")}
SAVED = "Changes saved."


def form_words(kind, op):
    title, button, *done = FORMS.get((kind, op), (f"{op.replace('-', ' ').capitalize()} {kind}", "Save"))
    return title, button, done[0] if done else SAVED


def plain_form(form, kind=""):
    """Say labels and blank choices in plain words. Values and rules stay as they are."""
    for name, field in form.fields.items():
        label = LABELS.get((kind, name)) or LABELS.get(name)
        if label and (field.label is None or field.label.lower().replace(" ", "_") == name):
            field.label = label
        if isinstance(field, forms.ModelChoiceField) and not isinstance(field, forms.ModelMultipleChoiceField):
            if field.empty_label == "---------":
                field.empty_label = "Choose one" if field.required else "None"
        elif isinstance(field, forms.ChoiceField) and isinstance(field.widget, forms.Select):
            blank = "Choose one" if field.required else "None"
            field.choices = [(value, blank if label == "---------" else label) for value, label in field.choices]
    return form


def change_name(action):
    """The audit history in plain words: ops_task_review becomes Review saved, and ops_task_edit becomes Task edited."""
    known = action.removeprefix("ops_")
    kind, _, op = known.partition("_")
    if action in HISTORY:
        return HISTORY[action]
    if action.startswith("ops_") and (kind, op) in FORMS:
        title, _, *done = FORMS[kind, op]
        return done[0].rstrip(".") if done else f"{kind.capitalize()} edited" if op == "edit" else title
    return known.replace("_", " ").replace("-", " ").capitalize()
