"""Release 1's changes (and later ones), each behind its own switch, so each can be measured on its own and turned off without a deploy.

A switch with no row in the database uses its default here. Management changes them on the Behavioural intelligence
page; every change is written to the audit log. The reply promise starts off and cannot be turned on until every day
of the next 14 has an agreed primary and backup responder (engage.responders.coverage).
"""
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


def set_feature(key, on, by=None):
    from config.engage.models import Switch
    Switch.objects.update_or_create(key=key, defaults={"on": bool(on), "changed_by": by})


def states():
    return [{"key": key, "on": feature(key), "default": default, "label": label, "help": help_text}
            for key, (default, label, help_text) in FEATURES.items()]
