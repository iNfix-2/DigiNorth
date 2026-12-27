"""The research register's first entries: what the 21 to 24 December review found, and the Release 1 entry.

Report-only by default: prints what it would add. --apply writes the entries that don't exist yet (by reference) and
never changes an existing one, so it is safe to run twice.
"""
from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction

from config.behaviour.models import Finding

AS_OF = "Read on 24 Dec 2026, 14:46 WAT. Visits are recorded from 21 Dec 2026 21:38, so there is no earlier baseline."
D = date(2026, 12, 24)

ENTRIES = [
    dict(reference="REL-1", kind="release", title="Release 1: a first contribution that someone answers", release="Release 1",
         status="ready", priority="P0",
         observation="Members arrive, look around and leave without doing anything another person can see or answer.",
         evidence="Of 36 members, 15 visited since tracking began, 9 on two or more days. Posts by 6 members, replies by 2. Week 1: 29 assigned, 4 in progress, 1 revision.",
         population="Members (36), especially the 29 with Week 1 not started.",
         hypothesis="A small first step that someone answers within a day gives a reason to come back (to read the reply) and a start on Week 1.",
         intervention="Six switchable changes: guide_once, first_share, tour_short, menu_lite, app_settled, reply_queue (reply_notify and reply_promise start off).",
         baseline=AS_OF + " Automatic pop-ups to members: 107, 0 folded. Tour: 12 starts, 9 finishes. Median session 102 active seconds; 15 of 44 sessions under 60 seconds.",
         success="Reviewed at 24 h, 72 h, 7 days and 14 days after going live. A success needs: at least a third of members shown the card save a first step; "
                 "first posts replied within 24 hours in at least 8 of 10 cases; automatic pop-ups per session below 0.2; no rise in sign-in problems. "
                 "Holiday absence (24 Dec to 3 Jan) is not counted as failure.",
         next_action="John: approve going live, agree who answers posts (rota), and decide whether to turn on reply_notify."),
    dict(reference="RR-001", title="About pop-ups open by themselves until people stop reading them", switch="guide_once", status="ready", priority="P1",
         observation="The About this page pop-up opened by itself once per browser session on every page with a guide.",
         evidence="107 automatic pop-ups for members in three days; 0 people chose Don't show again.",
         population="Members who open more than one page.", hypothesis="Repeated pop-ups are dismissed unread (habituation) and cost the first seconds of each visit.",
         intervention="Open by itself once per page per person, then only from the About button.",
         baseline=AS_OF + " 107 automatic, 0 folds.", success="Automatic pop-ups per session below 0.2, with About opened by choice at least sometimes."),
    dict(reference="RR-002", title="Members' posts get few replies, so there is nothing to come back for", switch="reply_queue", status="ready", priority="P0",
         observation="Members who post rarely hear back from anyone but John, and some first posts get no reply.",
         evidence="Posts by 6 members and replies by 2 members since 21 Dec. 0 answers to starter questions (all 7 are drafts).",
         population="Members who post.", hypothesis="A reply within a day is the reward that brings a member back; silence teaches them not to post.",
         intervention="A first-reply queue with a rota, escalation to a backup after 12 hours, and response-time reporting. No reply is ever written for anyone.",
         baseline=AS_OF, success="First posts replied within 24 hours in at least 8 of 10 cases; members who come back to read the reply."),
    dict(reference="RR-003", title="Approved members still see an unfinished application", switch="app_settled", status="ready", priority="P1",
         observation="27 applications are unsent. Only 3 belong to people not yet approved; the other 24 are approved.",
         evidence="15 approved, active and enrolled members; 8 approved with no member account (17 and 21 Dec); 1 closed account. "
                  "6 of the 8 people emailed about skipping the idea step on 24 Dec were already members.",
         population="The 24 approved people with an unsent form.", hypothesis="An unfinished form reads as an unfinished joining process and blocks the next step.",
         intervention="Approved, active members see that the form is optional; their answers are kept; nothing is closed and no reminder is sent.",
         baseline=AS_OF, success="No approved member is sent to the application after signing in; no reminders about forms to members.",
         lessons="Check whether someone is already approved before emailing about their application."),
    dict(reference="RR-004", title="Reports used three different member counts", status="done", priority="P1",
         observation="Reports from 21 to 24 Dec said 34, 36 or 39 members.",
         evidence="40 active member workspaces; 39 without John's member view (still including 3 test accounts); 36 real; 34 real and enrolled.",
         population="Every report.", intervention="One definition of each population (behaviour/populations.py), shown on the Behaviour overview.",
         baseline=AS_OF, success="Every figure on the Behaviour pages names its population.", results="Reconciled: members = 36 on 24 Dec."),
    dict(reference="RR-005", title="Only one person can answer members", status="investigating", priority="P0",
         observation="There is one staff account (John) and no ambassadors or cohort coordinators.",
         evidence="Management workspaces 1 and 2 are both John's. Cohort coordinators: none. Project leads who are members: 5.",
         population="Every member who posts.", hypothesis="A promise of replies cannot be kept by one person every day, including holidays.",
         intervention="A proposed 14-day rota of John plus member project leads, all marked Proposed until each one agrees.",
         next_action="John: decide who else may answer posts, and whether to create staff or coordinator accounts."),
    dict(reference="RR-006", title="Week 1 starts with a blank page", switch="first_share", status="ready", priority="P0",
         observation="Most members with Week 1 have not written anything in it.", evidence="29 assigned, 4 in progress, 1 revision of 34 enrolled.",
         population="Members with Week 1 not started.", hypothesis="Two short questions on Home are easier to begin than a three-part form.",
         intervention="Two-minute first step on Home, saved as part 1 of the Week 1 draft, shared or private by the member's own choice.",
         baseline=AS_OF, success="At least a third of members shown the card save a first step; more members draft all three parts."),
    dict(reference="RR-007", title="The member welcome tour was long and pointed at a missing menu item", switch="tour_short", status="ready", priority="P2",
         observation="The member tour had 7 stops, one of them (Innovation) not in the member menu.", evidence="12 tour starts, 9 finishes.",
         population="Members who take the tour.", intervention="Three stops: next step, Community, Help.", baseline=AS_OF, success="Finish rate above 9 of 12."),
    dict(reference="RR-008", title="The member menu lists some places twice", switch="menu_lite", status="ready", priority="P2",
         observation="7 main and 3 personal items; on phones the More sheet also listed Opportunities, which is a tab inside Projects.",
         population="Members, mostly on phones.", intervention="Six main items; Programs becomes My program under Personal; Opportunities leaves More.",
         success="No rise in Help searches for programs; no drop in Projects visits."),
    dict(reference="RR-009", title="Many emails, few clicks", status="open", priority="P1",
         observation="Members received 193 emails in four days.", evidence="What's new: 155 sent, 10 clicked (now off). Weekly: 29 sent, 8 clicked. Alerts: 3 sent, 2 clicked.",
         population="Members.", hypothesis="Volume trains people to ignore DigiNorth emails; personal ones (a reply to you) are the ones read.",
         next_action="Keep What's new off. Watch clicks per email kind on the Emails page before adding any new email."),
    dict(reference="RR-010", title="Most visits are on phones", status="open", priority="P1",
         observation="DigiNorth is used mostly on phones.", evidence="313 of 368 matched member visits came from phones.",
         population="Members.", intervention="Every Release 1 screen checked at 390 px wide. Visits now record phone, tablet or computer.",
         next_action="Compare phone and computer sessions once a week of device data exists."),
    dict(reference="RR-011", title="Approved people who never set up an account", status="investigating", priority="P1",
         observation="8 people approved on 17 and 21 Dec have no member account and never signed in.",
         population="Approved without an account.", hypothesis="The approval email didn't arrive, went to spam, or its link expired after seven days.",
         next_action="John: decide whether to send these 8 a new setup link. Nothing is sent automatically."),
]


class Command(BaseCommand):
    help = "Add the first research register entries (report-only unless --apply)."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Write the entries that don't exist yet.")

    def handle(self, *args, **options):
        existing = set(Finding.objects.values_list("reference", flat=True))
        new = [entry for entry in ENTRIES if entry["reference"] not in existing]
        for entry in ENTRIES:
            state = "exists, unchanged" if entry["reference"] in existing else ("adding" if options["apply"] else "would add")
            self.stdout.write(f"{entry['reference']:7} {state:18} {entry['title']}")
        if not options["apply"]:
            self.stdout.write(f"Report only: {len(new)} would be added. Run with --apply to write them.")
            return
        with transaction.atomic():
            for entry in new:
                Finding.objects.create(discovered=D, **{"kind": "discovery", **entry})
        self.stdout.write(f"Added {len(new)}.")
