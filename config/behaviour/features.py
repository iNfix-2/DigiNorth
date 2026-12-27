"""Release 1's changes (and later ones), each behind its own switch, so each can be measured on its own and turned off without a deploy.

A switch with no row in the database uses its default here. Management changes them on the Behavioural intelligence
page; every change is written to the audit log. The reply promise starts off and cannot be turned on until every day
of the next 14 has an agreed primary and backup responder (engage.responders.coverage).
"""
from contextvars import ContextVar

# Set while the mobile API handles a request (mobile.api.endpoint), so changes the phone app can't show yet stay web-only.
NATIVE_CLIENT = ContextVar("diginorth_native_client", default=False)

FEATURES = {
    "guide_once": (True, "About pop-ups open once per page per person",
                   "The About this page pop-up opens by itself the first time a person reaches a page, on any device, "
                   "then never again unless they press the About button. Off: it opens once per browser session, as before."),
    "first_share": (True, "Two-minute first step on Home",
                    "Members who haven't started Week 1 get two short fields on Home. They choose to share it in Community or "
                    "keep it private, and it becomes part 1 of their Week 1 draft. Off: the button opens the Week 1 draft."),
    "tour_short": (True, "Three-step welcome tour for members",
                   "Members' welcome tour shows their next step, Community and search. Off: the tour rows set in Guidance."),
    "menu_lite": (True, "Simpler member menu",
                  "Programs becomes My program under Personal, and Opportunities leaves the More menu (it is a tab of "
                  "Projects). Every page stays reachable. Off: the menu as before."),
    "app_settled": (True, "Approved members aren't asked to finish an application",
                    "Approved, active members see that their application form is optional. Their answers "
                    "are kept and nothing is closed. Off: their application shows as unfinished, as before."),
    "reply_queue": (True, "First-reply queue for staff",
                    "Members' posts waiting for a reply, oldest first, with the responder on duty. Staff only."),
    "learning": (True, "Learn and mentors for members",
                 "Members see Learn in their menu and a learning card on Home: their path, asking for a mentor and "
                 "asking for help. Off: both are hidden; pages already open, and mentorships under way, keep working."),
    "short_join": (True, "Short registration",
                   "After the Join page and the account email, people choose their interests, then check and submit. "
                   "Skills, idea and availability are asked after joining, by tapping, on Home. Answers anyone already saved "
                   "on the longer form are kept and sent. Off: the longer form, as before."),
    "say_hello": (True, "Say hello first",
                  "Members who have never posted see a one-line hello on Home, already filled in from what they told us, "
                  "to change and post or skip. The problem step comes after. Off: Home starts with the problem step, as before."),
    "about_you": (True, "About you, by tapping",
                  "A small card on Home asks one question at a time (your level, what you can already do, what you'd like "
                  "to learn), answered by tapping and saved on the member's profile. Each can be skipped. Off: no card."),
    "post_starters": (True, "Sentence starters in the post box",
                      "Taps above the post box (Say hello, Ask a question, What I'm learning, Looking for a teammate) fill in "
                      "a sentence to finish, with 'One sentence is enough' beside it. Off: an empty box, as before."),
    "week1_light": (True, "Lighter Week 1",
                    "Week 1 part 1 starts by tapping a problem area and needs one sentence; part 3 needs only your next "
                    "step, and feedback can be added when someone replies. Saved answers are kept. Off: as before."),
    "week1_starters": (True, "Week 1 sentence starters",
                       "Taps under each Week 1 box put the first words of a sentence in it (\"Students who\", \"It matters "
                       "because\", \"This week I'll ask\") for the member to finish. The starts for who faces the problem follow "
                       "the area they tapped. A box holding only those first words doesn't count as written. Off: empty boxes, as before."),
    "work_links": (True, "Task links open the writing page",
                   "A member's task notice (from the bell, Home or an alert email) and the task links in their weekly email "
                   "open their writing page, at the feedback when work was sent back, instead of the task's record page. "
                   "Staff links don't change. Off: the record page, as before."),
    "illustrations": (True, "Pictures, icons and gentle motion on member pages",
                      "Member pages show drawings on Home and on empty pages, an icon beside each page title, icons on the Week 1 "
                      "areas, and small movements when something is saved, cheered or handed in. Motion is left out for anyone "
                      "whose device asks for less motion. Off: the member pages look as they did before."),
    "project_start": (True, "Members can start a project",
                      "A Start a project button on Projects: a name, one or two sentences, who they need. The team's space "
                      "works at once; it shows in Projects after the DigiNorth team's quick look (Insights, New projects). "
                      "Off: the button goes, and projects already started keep working."),
    "team_space": (True, "Working together on a project",
                   "On a project page: the team's to-do list, team updates with replies, inviting a member by name (they "
                   "say yes or no) and the project's links. Off: the project page as before; to-dos are kept."),
    "reply_notify": (False, "Tell responders when a post waits",
                     "A notice under the bell (which the alert emails also pick up) for the responder on duty, and for the backup after 12 hours. "
                     "Off until responders have agreed to the rota."),
    "reply_promise": (False, "Tell members when to expect a reply",
                      "Members see 'Someone usually replies within a day' when they post. Can only be turned on when the next "
                      "14 days all have an agreed primary and backup responder."),
}


def feature(key):
    """Is this change on? A missing row means its default. One small query, so a change shows on the next page."""
    from config.engage.models import Switch
    row = Switch.objects.filter(key=key).values_list("on", flat=True).first()
    return bool(FEATURES[key][0] if row is None else row)


def for_web(key):
    """A switch for a change the phone app can't show yet: it applies to the website only, and the app keeps the older way."""
    return not NATIVE_CLIENT.get() and feature(key)


def set_feature(key, on, by=None):
    from config.engage.models import Switch
    Switch.objects.update_or_create(key=key, defaults={"on": bool(on), "changed_by": by})


def states():
    return [{"key": key, "on": feature(key), "default": default, "label": label, "help": help_text}
            for key, (default, label, help_text) in FEATURES.items()]
