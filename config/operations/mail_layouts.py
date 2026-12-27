"""Starting layouts for a message, and the blocks a layout is made of.

Every layout is ordinary email HTML with styles written on each element, because many mail apps ignore style sheets.
Smart fields appear as chips, so each person's copy fills them in.
"""
from django.conf import settings
from django.templatetags.static import static

from .mail_fields import LABELS

NAVY, BLUE, GREEN, GREEN_WASH, NORTH, NORTH_TEXT, NORTH_WASH = "#081a38", "#0059dd", "#0b6e45", "#e0f4ea", "#ff7b30", "#9a3412", "#fff1e8"
GROUND, LINE, SOFT = "#f3f6fb", "#d8e1ed", "#475873"


def f(name):
    return f'<span class="dn-field" data-field="{name}">{LABELS[name]}</span>'


def tag(text, colour=GREEN, wash=GREEN_WASH):
    return (f'<p style="margin:0 0 16px"><span style="display:inline-block;padding:4px 10px;border-radius:6px;background:{wash};'
            f'color:{colour};font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase">{text}</span></p>')


def button(text, href, colour=BLUE):
    return (f'<p style="margin:22px 0"><a class="dn-button" href="{href}" style="display:inline-block;padding:12px 24px;border-radius:8px;'
            f'background:{colour};color:#ffffff;font-weight:700;text-decoration:none">{text}</a></p>')


def details(rows, wash=GROUND, colour=SOFT):
    cells = "".join(f'<tr><td style="padding:6px 18px 6px 0;color:{colour};font-weight:700;vertical-align:top;white-space:nowrap">{label}</td>'
                    f'<td style="padding:6px 0">{value}</td></tr>' for label, value in rows)
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:18px 0;background:{wash};border-radius:8px">'
            f'<tr><td style="padding:14px 18px"><table role="presentation" cellpadding="0" cellspacing="0">{cells}</table></td></tr></table>')


def banner(kicker, title):
    return (f'<table role="presentation" class="dn-banner" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 24px;background:{NAVY};border-radius:8px">'
            f'<tr><td style="padding:22px 24px;color:#ffffff"><p style="margin:0 0 6px;color:#9ec3ff;font-size:12px;font-weight:700;letter-spacing:.08em">{kicker}</p>'
            f'<h1 style="margin:0;color:#ffffff;font-size:26px">{title}</h1></td></tr></table>')


def rule(colour=NORTH):
    return f'<div data-block="rule" style="height:4px;margin:0 0 22px;background:{colour};border-radius:4px"></div>'


def logo():
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}{static('images/diginorth-logo.png')}"


def header():
    return (f'<table role="presentation" class="dn-header" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 22px;border-bottom:1px solid {LINE}">'
            f'<tr><td style="padding:0 0 14px"><img src="{logo()}" alt="DigiNorth" width="40" height="40" style="display:inline-block;vertical-align:middle;width:40px;height:40px">'
            f'<span style="display:inline-block;margin-left:10px;vertical-align:middle;font-size:18px;font-weight:700;color:{NAVY}">DigiNorth</span></td></tr></table>')


def footer():
    return (f'<p class="dn-footer" style="margin:28px 0 0;padding-top:16px;border-top:1px solid {LINE};color:{SOFT};font-size:13px">'
            f'DigiNorth Ecosystem · Northern Nigeria<br>You are receiving this because you are part of the DigiNorth community. '
            f'Reply to this email if you have any questions.</p>')


def sign_off(name="DigiNorth Management"):
    return f'<p style="margin:22px 0 0">Best regards,<br><strong>{name}</strong></p>'


def columns(*cells):
    width = 100 // len(cells)
    body = "".join(f'<td width="{width}%" valign="top" style="padding:0 10px;vertical-align:top">{cell}</td>' for cell in cells)
    return f'<table role="presentation" class="dn-columns" width="100%" cellpadding="0" cellspacing="0" style="margin:8px 0 18px"><tr>{body}</tr></table>'


def build_templates():
    return [
        {"id": "newsletter", "name": "Newsletter", "purpose": "Weekly and monthly updates and highlights", "category": "Updates",
         "subject": "This week at DigiNorth",
         "html": header() + banner("DIGINORTH / ISSUE 04", "This week at DigiNorth")
         + f'<p style="margin:0 0 6px;color:{BLUE};font-size:12px;font-weight:700;letter-spacing:.06em">COMMUNITY HIGHLIGHT</p>'
           '<h2 style="margin:0 0 8px">Meet the teams behind demo day</h2><p>Three project teams share what they built and what they learnt along the way.</p>'
           f'<hr style="border:0;border-top:1px solid {LINE};margin:22px 0">'
           '<h2 style="margin:0 0 8px">Coming up this week</h2><p>Join the next workshop or book a project review with your mentor.</p>'
         + button("View the calendar", "https://diginorth.net/meetings/") + footer()},
        {"id": "notice", "name": "Official notice", "purpose": "Formal communication, changes and deadlines", "category": "Notices",
         "subject": "New venue for Friday’s workshop",
         "html": rule() + tag("Venue update", NORTH_TEXT, NORTH_WASH) + '<h2 style="margin:0 0 10px">Our workshop has moved</h2>'
         '<p>Please go to the new venue for Friday’s workshop. The start time is unchanged.</p>'
         + details([("Venue", "Training Room 2"), ("Time", "4 pm WAT")], NORTH_WASH, NORTH_TEXT)
         + button("View meeting details", "{{meeting_link}}", NAVY) + sign_off()},
        {"id": "task-assignment", "name": "Task assignment", "purpose": "New assignments and instructions", "category": "Work",
         "subject": "New task: {{task_title}}",
         "html": tag("New task", BLUE, "#e6f0ff") + f"<p>Hi {f('first_name')},</p><p>You have a new task in DigiNorth.</p>"
         + details([("Task", f("task_title")), ("Due by", f("due_date")), ("Cohort", f("cohort_name"))])
         + "<h3>What to do</h3><p>Read the instructions in DigiNorth, then submit your work before the deadline.</p>"
         + button("Open task", "{{task_link}}") + sign_off()},
        {"id": "task-reminder", "name": "Task reminder", "purpose": "Pending and overdue tasks", "category": "Work",
         "subject": "Task reminder – {{task_title}}",
         "html": tag("Action required") + f"<p>Hi {f('first_name')},</p><p>Please complete the following task.</p>"
         + details([("Task", f("task_title")), ("Due by", f("due_date"))]) + "<p>Submit your work using the link below.</p>"
         + button("Open task", "{{task_link}}", GREEN) + sign_off()},
        {"id": "meeting-invitation", "name": "Meeting invitation", "purpose": "Meeting details and joining links", "category": "Meetings",
         "subject": "Invitation: {{meeting_title}}",
         "html": tag("You are invited", BLUE, "#e6f0ff") + f"<p>Hi {f('first_name')},</p><h2 style=\"margin:0 0 10px\">{f('meeting_title')}</h2>"
         "<p>We would like you to join us.</p>"
         + details([("Date", f("meeting_date")), ("Time", f("meeting_time")), ("Venue", f("meeting_venue"))])
         + button("Join the meeting", "{{meeting_link}}") + "<p>Please reply to let us know if you cannot attend.</p>" + sign_off()},
        {"id": "announcement", "name": "Announcement", "purpose": "General ecosystem updates", "category": "Updates",
         "subject": "{{announcement_title}}",
         "html": header() + tag("Announcement", NORTH_TEXT, NORTH_WASH) + f"<h1 style=\"margin:0 0 12px;font-size:26px\">{f('announcement_title')}</h1>"
         f"<p>{f('announcement_summary')}</p>" + button("Read more", "{{announcement_link}}") + footer()},
        {"id": "application-response", "name": "Application response", "purpose": "Acceptance, rejection and updates", "category": "Applications",
         "subject": "An update on your DigiNorth application",
         "html": header() + f"<p>Dear {f('first_name')},</p><p>Thank you for applying to DigiNorth. Here is the latest on your application.</p>"
         + details([("Reference", f("application_id")), ("Status", f("application_status"))])
         + f"<h3>What happens next</h3><p>{f('application_next_step')}</p>" + sign_off("DigiNorth Applications Team")},
        {"id": "welcome", "name": "Welcome email", "purpose": "New member onboarding", "category": "People",
         "subject": "Welcome to DigiNorth, {{first_name}}",
         "html": banner("WELCOME", "Welcome to DigiNorth") + f"<p>Hi {f('first_name')},</p>"
         "<p>We are glad you are here. DigiNorth brings together people building technology across Northern Nigeria.</p>"
         "<h3>Your first steps</h3><ol><li>Sign in and complete your profile.</li><li>Read the community guidelines.</li>"
         "<li>Join your first meeting and meet your cohort.</li></ol>"
         + button("Sign in to DigiNorth", "https://diginorth.net/login/") + sign_off() + footer()},
        {"id": "project-update", "name": "Project update", "purpose": "Progress and milestones", "category": "Projects",
         "subject": "{{project_name}}: progress update",
         "html": tag("Project update", BLUE, "#e6f0ff") + f"<h2 style=\"margin:0 0 10px\">{f('project_name')}</h2>"
         + details([("Stage", f("project_stage")), ("Lead", f("project_lead"))])
         + "<h3>Highlights</h3><ul><li>What the team finished this period.</li><li>What users and mentors said.</li></ul>"
         "<h3>Next milestone</h3><p>What comes next, and when.</p>" + button("View the project", "{{project_link}}") + sign_off()},
        {"id": "blank", "name": "Blank", "purpose": "Start from an empty message", "category": "Basic", "subject": "", "html": "<p><br></p>"},
    ]

# Blocks for the Blocks panel and the / menu: what each is called, how it looks in the list, and its HTML.
def build_blocks():
    return [
        ("heading", "Heading", "heading", "<h2>Heading</h2>"),
        ("text", "Text", "text", "<p>Write something here.</p>"),
        ("button", "Button", "button", button("Open", "https://diginorth.net/")),
        ("divider", "Divider", "divider", f'<hr style="border:0;border-top:1px solid {LINE};margin:22px 0">'),
        ("columns", "Two columns", "columns", columns("<h3>Left</h3><p>Text for the left column.</p>", "<h3>Right</h3><p>Text for the right column.</p>")),
        ("columns3", "Three columns", "columns", columns("<h3>One</h3><p>Text.</p>", "<h3>Two</h3><p>Text.</p>", "<h3>Three</h3><p>Text.</p>")),
        ("banner", "Banner", "banner", banner("DIGINORTH", "A clear headline")),
        ("header", "Header with logo", "header", header()),
        ("footer", "Footer", "footer", footer()),
        ("callout", "Details box", "callout", details([("Date", "Friday 18 December"), ("Venue", "Training Room 2")])),
        ("notice", "Highlighted note", "notice", f'<table role="presentation" class="dn-callout" width="100%" cellpadding="0" cellspacing="0" style="margin:18px 0;background:{NORTH_WASH};border-left:4px solid {NORTH};border-radius:6px"><tr><td style="padding:14px 18px">Something people must not miss.</td></tr></table>'),
        ("quote", "Quote", "quote", f'<blockquote style="margin:0 0 14px;padding:4px 0 4px 14px;border-left:3px solid {LINE};color:{SOFT}">A short quote.</blockquote>'),
        ("tag", "Label", "tag", tag("Action required")),
        ("signoff", "Sign-off", "signature", sign_off()),
        ("spacer", "Space", "spacer", '<div data-block="spacer" style="height:24px"></div>'),
    ]


def blocks():
    return [{"id": key, "name": name, "icon": icon, "html": html} for key, name, icon, html in build_blocks()]


def templates():
    """Built only when asked for, since the logo's address depends on the site's settings."""
    return [{**t, "id": f"builtin:{t['id']}", "builtin": True} for t in build_templates()]


def builtin(template_id):
    return next((t for t in templates() if t["id"] == template_id), None)
