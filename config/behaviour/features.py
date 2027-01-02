"""Release 1's changes (and later ones), each behind its own switch, so each can be measured on its own and turned off without a deploy.

A switch with no row in the database uses its default here. Management changes them on the Behavioural intelligence
page; every change is written to the audit log. The reply promise starts off and cannot be turned on until every day
of the next 14 has an agreed primary and backup responder (engage.responders.coverage).
"""
from contextvars import ContextVar
from functools import wraps

# Set while the mobile API handles a request (mobile.api.endpoint), so changes the phone app can't show yet stay web-only.
NATIVE_CLIENT = ContextVar("diginorth_native_client", default=False)
# What this phone app build says it can draw (its X-DN-Supports header). Builds already in the stores send nothing, so
# they keep the older way until people update.
APP_SUPPORTS = ContextVar("diginorth_app_supports", default=frozenset())
# The names a build may declare: website-only switches it can now show, and newer reply shapes (home_blocks).
APP_CAPABILITIES = frozenset({
    "home_blocks", "first_win", "say_hello", "week1_next", "short_join", "post_starters", "reply_starters", "feed_filters",
    "project_start", "team_space", "challenge_start", "rota_answer", "for_you_today", "invite_mate", "first_pick",
    # Brain Break in the app: library, level map, play and result (config/mobile/brainbreak.py).
    "brain_break",
})
# Set while one page that checks many switches is made (remembering): every switch is read in one query, once.
READ = ContextVar("diginorth_switches_read", default=None)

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
                   "A member opening their own task's record page from an older link (a welcome email, My work) goes to "
                   "the writing page too. Staff links don't change. Off: the record page, as before."),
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
    # The "What we can do" plan (28 Dec). The first three go live on; the rest wait for management to turn them on in order.
    "first_win": (True, "First visit ends with a saved win",
                  "Website. A new member's first card on Home is the private first step: tap an area, finish one sentence, "
                  "save it only for them. Then they're offered to share it as their hello, with a preview they can change. "
                  "The progress line starts with 'You joined DigiNorth'. Off: the hello card comes first, as before."),
    "week1_next": (True, "Week 1 part 3 is just the next step",
                   "Website. Part 3 of the lighter Week 1 is 'Your next step': one sentence to hand in, with feedback folded "
                   "under 'Add feedback you've had (optional)'. Home says 'One sentence left'. Off: part 3 as before."),
    "challenge_start": (True, "Challenges start on their own page",
                        "Website. A challenge page leads with one Start button and the real count of who has taken part. "
                        "'Map one problem' opens the same one-sentence box as the first step. Off: the page as before."),
    "kind_review": (True, "Reviews show 'One change to make'",
                    "Members see 'One change to make' and their reviewer's words, instead of 'Changes requested', when work "
                    "comes back. Reviewers are asked the same things. Off: 'Changes requested'."),
    "request_followup": (False, "Every request gets an answer or a next step",
                         "A join request, mentor match or feedback request with no answer gets one reminder after 2 days. "
                         "After 4 days it goes to the DigiNorth team, and the person who asked is told. Members see "
                         "'Waiting on …' on Home. Off: none of this."),
    "for_you_today": (False, "'For you today' on Home",
                      "Website. Up to three real things that name the member (a reply, a request, a meeting today, work they "
                      "started) at the top of Home. On a phone the other blocks fold under 'More on DigiNorth'. Off: Home as before."),
    "reply_starters": (False, "Reply starters in Community",
                       "Website. Tap-to-start sentences under the reply box, like Week 1's. Off: an empty reply box, as before."),
    "rota_answer": (False, "Members answer the reply rota themselves",
                    "Someone asked to join the reply rota sees a card on Home: Yes, Another day, or No thanks. Yes marks them "
                    "agreed; the other two tell the team. Off: staff set every rota status by hand."),
    "invite_mate": (False, "Invite a coursemate",
                    "Website. An 'Invite a coursemate' button on a member's projects makes a personal link they send "
                    "themselves; Insights counts who joined through it. Off: no button."),
    "first_pick": (False, "Week 1 examples to tap",
                   "Website, and phone app builds that can show them. On Home's first step and Week 1 part 1, tapping an "
                   "area shows three example problems: one tap puts the sentence in the box, for the member to keep or "
                   "change. On phones the areas sit on one row you can swipe. Off: the sentence starts only, as before."),
    "brain_break": (False, "Brain Break puzzles",
                    "Members (or only the pilot cohorts, if any are named) get Brain Break: short daily puzzles in the menu "
                    "and on Home, with progress saved on every device. Off: it's hidden and saved progress is kept."),
    "bb_remind": (False, "Brain Break daily reminder",
                  "At most one reminder a day, by email or phone notification, leading to that member's daily puzzle. "
                  "Never on a day they've already played it, and never to anyone who opted out. Off: none are sent."),
    "bb_suggest": (False, "Week 1 suggestions from Brain Break",
                   "After a puzzle, the member's real next Week 1 step, suggestions in Week 1 that follow the game's topic, "
                   "and up to three matching teams. Suggestions fill a box only when tapped. Off: no suggestions."),
    "hand_in_here": (False, "Hand in Week 1 from part 3",
                     "Website. When the other parts are done, the last part has a Hand in button that saves and hands the "
                     "work in at once, with Preview first beside it. Off: the last part's button opens the preview, and "
                     "the work is handed in from there, as before."),
    "from_application": (False, "Start Week 1 from my application",
                         "Website. A member who described a problem in their application, and hasn't written part 1 of "
                         "Week 1, gets their own application words to copy into part 1 (they can change them first), and "
                         "a Home card pointing to it. Nothing is copied until they press Add. Off: no card."),
    "team_first": (False, "A first team task on joining",
                   "When a lead accepts a request, the new member gets the team's first task as a to-do with the lead as "
                   "their reviewer, and a place to answer it that only the team sees. Off: the notice only, as before."),
    # The 1 January audit's three quick fixes (P0). Website only: the phone app keeps its own screens until it's updated.
    "week1_names": (False, "One name for each Week 1 part",
                    "Website. Home, My work and the writing page call the three parts of Week 1 by the same names "
                    "(Problem, What I bring, Next step) and show one progress line: parts written and which part is next. "
                    "“Your first steps” shows only once Week 1 is handed in. Off: the older headings and counters, as before."),
    "week1_pin": (False, "Keep the Week 1 button in view on phones",
                  "Website, phone-size screens. On the Week 1 writing page the main button (Continue, Preview or Hand in) "
                  "stays at the bottom of the screen in place of the bottom bar, so nobody has to scroll past the form to "
                  "find it. Every other page keeps the bottom bar. Off: the buttons sit under the form, as before."),
    "home_one_step": (False, "Home leads with one step",
                      "Website. Until part 1 of Week 1 is saved, Home shows the next step on its own at the top, and "
                      "Brain Break, About you and Learn become short rows below it. A mentor request or a question waiting "
                      "for the member still shows in full. Off: Home shows every card, as before."),
}


def feature(key):
    """Is this change on? A missing row means its default. One small query, so a change shows on the next page."""
    from config.engage.models import Switch
    read = READ.get()
    if read is None:
        row = Switch.objects.filter(key=key).values_list("on", flat=True).first()
    else:
        if "" not in read:
            read.update(Switch.objects.values_list("key", "on"))
            read[""] = True
        row = read.get(key)
    return bool(FEATURES[key][0] if row is None else row)


def remembering(view):
    """For a page that checks many switches (member Home): all of them are read in one query, once for the page."""
    @wraps(view)
    def page(*args, **kwargs):
        token = READ.set({})
        try:
            return view(*args, **kwargs)
        finally:
            READ.reset(token)
    return page


def for_web(key):
    """A switch for a change the phone app may not show yet: it applies to the website, and to an app build that says it
    can show it (APP_SUPPORTS). Other builds keep the older way."""
    return (not NATIVE_CLIENT.get() or key in APP_SUPPORTS.get()) and feature(key)


def app_can(name):
    """Is this request from a phone app build that can draw this? Always False on the website."""
    return NATIVE_CLIENT.get() and name in APP_SUPPORTS.get()


# The switches an app build reads from GET me to choose what it draws. For a website-only switch the answer is whether it
# applies to this build (for_web), so an older build is never told to draw something it can't.
APP_SWITCHES = ("about_you", "first_share", "illustrations", "learning", "post_starters", "project_start", "reply_queue",
                "team_space", "week1_light", "week1_starters", "work_links", "first_win", "say_hello", "week1_next",
                "reply_starters", "challenge_start", "rota_answer", "for_you_today", "invite_mate", "first_pick")


def app_switches():
    token = READ.set({}) if READ.get() is None else None
    try:
        return {key: (for_web(key) if key in APP_CAPABILITIES else feature(key)) for key in APP_SWITCHES}
    finally:
        if token is not None:
            READ.reset(token)


def supported(header):
    """The capabilities in an X-DN-Supports header that this server knows, e.g. 'home_blocks, first_win'."""
    return frozenset(part.strip() for part in (header or "")[:500].split(",")) & APP_CAPABILITIES


def set_feature(key, on, by=None):
    from config.engage.models import Switch
    Switch.objects.update_or_create(key=key, defaults={"on": bool(on), "changed_by": by})
    read = READ.get()
    if read is not None and "" in read:
        read[key] = bool(on)


def states():
    return [{"key": key, "on": feature(key), "default": default, "label": label, "help": help_text}
            for key, (default, label, help_text) in FEATURES.items()]
