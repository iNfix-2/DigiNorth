"""Writes review/checkpoint-c/acceptance.csv: the kit's Acceptance_Checklist.csv with Result, Evidence and Owner filled in.

Result words: Pass (checked and passed), Partly (the automated part passed; the rest needs the person named under Owner),
Not in DigiNorth (the checklist names something DigiNorth doesn't have; nothing was invented to satisfy it)."""
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = Path.home() / "Desktop/DigiNorth_Django_Handoff/DigiNorth_Handoff/Acceptance_Checklist.csv"

T = "new/config/"
RESULTS = {
    "DN-01": ("Pass", "Checkpoint A side-by-side at 1440 and 1280 (review/checkpoint-a/index.html), 11 differences listed and approved. "
              "Home unchanged since: Checkpoint B pictures differ only in where Help & support falls on a taller window. "
              "No extra banner, totals or duplicate controls. Sizes re-measured in viewport.tsv.", "Done"),
    "DN-02": None,  # filled from viewport.tsv
    "DN-03": None,  # filled from viewport.tsv
    "DN-04": ("Partly", f"{T}test_acceptance.py test_dn04: on 14 member pages every field has a label, every button and link has a name, "
              "every picture has alt text, one page heading, no demo tools. Focus outline in member.css; skip link in base.css. "
              "Still to do by a person: contrast check, 200% text, a screen reader pass, iPhone safe areas.", "John or the team, on real devices"),
    "DN-05": ("Partly", "test_return: sign-in keeps the page asked for (55), a sign-in link works once and opens that page (93), "
              "a reset link is not a sign-in link (123); test_invitations 125 (activation through member sign-in); "
              "test_member_pages: the sign-in page says where the link goes without naming the record. "
              "Rehearsal step 4 signed in with debug off. Still to do by a person: tap a real link in Gmail and WhatsApp on Android "
              "Chrome and iPhone Safari, including DigiMail.", "John, on two phones"),
    "DN-06": ("Pass", "test_return 46 (only DigiNorth member pages kept as destinations), 93 (link works once), 123; "
              "test_invitations 245 and 299 (missing, invalid, expired and revoked links); test_member_pages (external next "
              "rejected; a hidden member's page is 404; a project page is 404 to someone who can't join it).", "Done"),
    "DN-07": ("Pass", f"{T}test_acceptance.py test_dn07 (enrolled member sees Continue my program, no Apply; a direct repeat request "
              "changes no enrolment, membership or task count); test_operations 352 and 485.", "Done"),
    "DN-08": ("Pass", f"{T}test_acceptance.py test_dn08 (management and ambassadors get their own pages at all 14 member addresses; "
              "one person with a member and an ambassador workspace sees the design only in the member one, and back); "
              "test_member_design shell test.", "Done"),
    "DN-09": ("Pass", "test_return 187 (Home offers one action in the brief's order: changes asked for, then a reply to you, then due work); "
              "test_member_design 100 (returned work says so).", "Done"),
    "DN-10": ("Pass", "test_return 225 (first visit), test_member_design 132 (activity heading honest when nothing is new), "
              "86 (submitted work is not reopened), 100 (approved work offers the portfolio); test_member_pages "
              "(programs empty state, notifications empty). DigiNorth has no mentor booking, so 'unavailable mentor' does not apply.", "Done"),
    "DN-11": ("Pass", "test_return 339: answering twice keeps one answer and one contribution; only the AFIT Nest team sees it; "
              "answering never hands in an assignment or joins a team; another member can't open the review (403).", "Done"),
    "DN-12": ("Pass", "test_return 339: nothing is said to the member until the lead records a change; the member's next Home shows "
              "it first; the answer, the change and the follow-up stay on one question page; a reply posted twice is kept once.", "Done"),
    "DN-13": ("Pass", "test_engage 240 (ask to join, lead answers), test_return 503 (requests go to the backup when the lead is away; "
              "full teams take no more), 520 (not for me); test_member_pages project page; withdraw and pending states in test_return "
              "and test_engage. The prototype's sample attendance correction is Not in DigiNorth.", "Done"),
    "DN-14": ("Pass", "test_return 248 (a draft saves privately, resumes on another device and refuses to overwrite newer words), "
              "272 (Week 1 reuses the introduction once); test_member_design 70 (resume at the first unwritten section).", "Done"),
    "DN-15": ("Partly", "test_return 248: an older tab can't overwrite newer words (version check). draft.js shows Saving…, Saved at …, "
              "Not saved yet, Couldn't save. Retry, and Saved on another device. Choose a version. Still to do by a person: interrupt a save on a slow phone connection and watch the status.",
              "John or the team, on a phone"),
    "DN-16": ("Partly", "test_return 317: the reader sees only the extract, someone not asked gets 404, and a reply can be added to the "
              "draft. Not tested: withdrawing a request and a late reply.", "Team, before more feedback features"),
    "DN-17": ("Partly", "test_member_design 86 (review before submitting; submitted work is not reopened), 100; test_return 304 "
              "(returned task opens the feedback); test_operations 134 (review by version). Not re-tested here: the receipt's "
              "time, reviewer and version line on a second resubmission.", "Team"),
    "DN-18": ("Pass", "test_community 64 (post, reply, cheer), 96 (author deletes, management pins and hides), 185 and 208 "
              "(challenges), 219 (weekly caps, no repeated points), 160 (directory); test_return 272 (intro reused without changing "
              "the post), 460. Mute is built; reporting a post is Not in DigiNorth (management hides posts).", "Done"),
    "DN-19": ("Pass", f"{T}test_acceptance.py test_dn19 (one reply per member, changes replace it, a cancelled meeting offers no reply "
              "and no join link); test_member_pages meetings; test_followup_queue 81 (orientation needs someone to confirm it).", "Done"),
    "DN-20": ("Pass", "test_return 541 (entries start private, need confirmation to share, lapse if approval is withdrawn); "
              "test_member_pages portfolio (shared only when ticked); test_community 160 (leaving the directory).", "Done"),
    "DN-21": ("Pass", "All tests use captured mail, never real delivery. test_return 414 (alerts wait, group, skip read ones, quiet hours, "
              "never repeat), 445, 486; test_news 68, 87, 211 (no pile of emails), 145 (preview); test_engage 171 (each email once); "
              "test_member_pages (notifications, mark all read).", "Done"),
    "DN-22": ("Pass", "test_followup_queue 10, 35, 61 (only a real reply on the thread resolves the follow-up); test_return 572 "
              "(follow-up queues and outreach need a preview and confirmation). Queues unchanged by this release.", "Done"),
    "DN-23": ("Partly", "This release adds no counting. test_engage 51 (visits recorded per person, time never runs ahead), "
              "test_community 219 (weekly caps). Not re-checked here: manual counts across midnight WAT.", "Team, with the Engagement page"),
    "DN-24": None,  # filled from the suite run
    "DN-25": ("Pass", "review/checkpoint-c/rehearsal/: drift stops go-live and changes nothing (1); a failed check puts the old version "
              "back by itself (2); go-live (3); a member's interests and portfolio entry saved with the new pages (4) are still there "
              "after rollback, and the old pages show them (5); rollback refuses when live changed after go-live (5a); go-live again (6). "
              "README, file lists (added.txt, added-dirs.txt, baseline.sha256) and this sheet recorded. John approved go-live on "
              "23 Dec 2026 (\"make all update go live when done\").", "Done"),
}


def write(extra):
    RESULTS.update(extra)
    missing = [key for key, value in RESULTS.items() if value is None]
    if missing:
        sys.exit(f"missing results: {missing}")
    with KIT.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row["Result"], row["Evidence link / issue"], row["Owner"] = RESULTS[row["ID"]]
    with (HERE / "acceptance.csv").open("w", encoding="utf-8", newline="") as handle:
        out = csv.DictWriter(handle, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)
    return rows
