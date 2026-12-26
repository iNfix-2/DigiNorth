# DigiNorth "what's new" update

Built 22 December 2026 on a copy (`new/`). `original/` is the live code it was built from.

## What changes

- **About this page is a popup.** Pages show one small "About this page" button instead of the large box. The popup
  opens by itself when someone arrives on a page (once per visit) until they choose **Don't show again**. It never opens
  while the welcome or a tour is showing. The button opens it any time.
- **Shorter home page.** Getting started shows the next three steps, with "Show all 7 steps". The second "Onboarding
  steps" box is hidden while Getting started is showing.
- **Phones.** Help is a button in the top bar, so nothing floats over the page. Number tiles no longer cut off words. On
  the community pages, the tabs fit (Feed, Members, Challenges, News), the filter chips are one sliding row, and the post
  box is one line until someone starts writing.
- **Browser alerts.** While DigiNorth is open in a tab, the page checks every minute or two for new notices (replies,
  tasks, meetings, announcements, challenges) and posts by others. If the tab is in the background and the person turned
  alerts on, each new thing shows as a browser alert that opens the right page. The tab title and the bell show the
  unread count. People are offered alerts in a small note (at most once a week) and in the bell menu. Phones use a tiny
  background script (`/dashboard/engage/alerts-worker.js`) that only shows alerts and opens links.
- **Activity emails, up to three a day** (switch "What's new, up to three times a day" on the Engagement page). At 8 am,
  1 pm and 6 pm (Lagos time), everyone gets one email with what's new since they last looked. Nobody gets an empty email,
  more than three a day or two within three hours. People approved without an account get counts rather than members'
  posts, and a "Set up my account" button. Every email has a one-click stop link. While it is on, the reply email waits,
  because these carry the replies.
- **Today's email** (`send-whats-new.py`): one "DigiNorth has a new community space" email to everyone with an account
  and everyone approved without one. Written once per person.

## Files

- `go-live.sh`: checks, backup, static files, the database note (no table changes: it only adds the "news" choice),
  code switch, live checks. Undoes itself if a check fails.
- `rollback.sh`: puts back the backed-up code, the static list and the database note. Removes the files in `added.txt`.
- `send-whats-new.py`: run after go-live. With `DRY=1` it only counts.
- Tests: `new/config/test_news.py` (13); all 185 pass.

## What happened

- Live on 22 December 2026 at 10:29 GMT. Backup: `backup-20261222-102916`.
- Today's email went to 39 people: 38 delivered at once, and all 39 are in Mail's Sent. [member] was left out because mail
  to his address bounced before. Activity emails are switched on.
- Live the same morning: the one-click stop header ("List-Unsubscribe") on activity emails. The previous two files are in
  `hotfix-stop-header/`. rollback.sh still undoes everything, because it puts back the code from before go-live.
- 22 December afternoon: two new members got a pile of emails in their first minutes (approval, cohort place, weekly
  summary, activity email). Fix: the activity email leaves out notices that had their own email; weekly, away and activity
  emails wait while someone has had any DigiNorth email in the last 3 hours; no weekly summary in the first 3 days after
  approval. Files: `engage/delivery.py`, `engage/jobs.py`, `engage/news.py`, and the tests `test_news.py` and
  `test_community.py` (a reply test that failed after 1:30 pm now uses fixed times). 187 tests pass. Live on
  22 December afternoon; previous files are kept in `hotfix-no-pileup/`.
- 22 December evening, from the follow-ups PDF: three dashboard fixes, ready in `new/config` and tested (190 tests pass).
  1. Home shows "Active members" (linked to People, filtered to active) and "Accepted invitations", not "Total members".
  2. Settings: orientation text can't be saved without choosing who confirms it; until then members see "Not open yet".
  3. Replies: a "Re:" answer to something DigiNorth sent counts as a reply even when the mail program dropped the thread
     ([member]'s case), and Home lists messages from members that have no answer yet until they're answered or archived.
     Follow-ups gets a "Waiting for an answer" filter.
  Files: `dashboard/live.py`, `people/followup_queue.py`, `people/forms.py`, `test_dashboard.py`, `test_followup_queue.py`.
  `hotfix-pdf-fixes.sh` puts them live: it keeps the live versions in `hotfix-pdf-fixes/`, and puts them back by itself
  if a check fails. Live since 23:18 GMT on 22 December, with the user's OK; the previous files are in `hotfix-pdf-fixes/`.
- The account checks from the same PDF (read-only): [member] and [member] each have their own DigiMail account connected
  (connecting needs the DigiNorth password and a DigiMail sign-in), so their "link conflict" flags are stale. [member] has
  none: the DigiMail account he tried is already connected to another DigiNorth account. Of the six connected DigiMail
  accounts, the only possible match is [address removed] ([member]). Replies, flag updates and John's challenge
  introduction: scratchpad `followups-22dec.py` (DRY=1 by default).
- Done 23:20 GMT on 22 December, with the user's OK. The flags for [member] and [member] were cleared, and [member]'s note was updated.
  The replies went to [member], [member] and [member] (Mail #386–388, all delivered and in Sent). John's introduction went up as post #9.
  John replied to [member]'s first intro (post #6) and cheered it. [member] was enrolled in Foundations with the Week 1 task
  (task 61), and the cohort email was delivered. Foundations now has 32 members. The machine had restarted at about
  22:52 GMT, which cleared the scratchpad, so the two scripts were recreated as tested and dry-run again first.
- 23 December, from the daily review: three more fixes in `new/config`, 194 tests pass. `hotfix-23dec.sh` puts them live and
  keeps the live versions in `hotfix-23dec/`. Live at about 13:00 WAT on 23 December, with the user's OK; the data step ran too (Mail #452 delivered).
  1. DigiMail false conflicts. The web log shows phones loading the "connecting" page twice (nginx 499, then a repeat).
     The first load connected the account, and the repeat flagged a "link conflict" and showed "already linked" ([member] on 21 Dec,
     [member] at 07:29 GMT on 23 Dec). A repeat that finds the account already connected to the same person now says
     "DigiMail connected." [member]'s case is a real conflict: both of his tries failed before anything was connected.
  2. Programs: members already in a cohort of a program see "You're enrolled" instead of "Apply for program", and can't
     apply. This is how [member]'s empty APP-1 came about. Management moved APP-1 to Under review at 12:33 WAT; it
     was left alone.
  3. Activity emails start with "Your next step" for members who haven't finished getting started. On live data, 22
     get Complete your profile, 8 Finish your onboarding steps and 4 Hand in your first task. The meeting step is
     skipped until a meeting is scheduled. It never makes an extra email.
  Data (scratchpad `followups-23dec.py`, DRY by default): [member]'s stale flag cleared plus a short "it worked" note,
  and John's welcome replies and cheers on the intros from [member] (#10), Divine (#11) and [member] (#12).
- 23 December afternoon: the user asked for the quantum project, the project introductions, hybrid meetings at AFIT Hall A1,
  and an Audience category in Mail's group picker.
  1. Mail To/Cc/Bcc groups get an "Audience" category: All contacts, each stage (Registered / Clicked / Invited / Not
     contacted yet), By source and Saved audiences. It includes people with no account. Contacts who asked to stop DigiNorth
     emails are never in these groups. On live data: 162 contacts, 38 registered, 124 not contacted yet, 122 from Afit Outreach.
  2. Names typed all small or all capitals ("[member]", "[member]") show as "Divine" and "Mudi" in personal fields and activity
     emails. Names with their own mix of capitals are left as typed ("Ukpono-abasi" stays as typed).
  Files: `operations/mail_audience.py`, `operations/mail_fields.py`, `engage/emails.py`, `test_shared_mail.py`.
  `hotfix-audience.sh` puts them live and keeps the live versions in `hotfix-audience/`.
  Data (scratchpad `project-meetings-intros.py`, DRY by default; dry run on new code passed):
  - project "Quantum Random Number Generator", lead [member], open on Projects to join
  - meetings 1–4 (9/16/23/30 Jan, 10:00–11:30 WAT) scheduled, hybrid, at AFIT Kaduna Hall A1, members can confirm participation
  - one invitation email to all 34 members, sent individually
  - six introductions: [member] ↔ Mudi (traffic light), Divine ↔ [member] [member] (AFIT Nest), [member] ↔ [member] (quantum)
  The online meeting link is still to come.
  DONE at about 14:05 WAT on 23 December, with the user's OK: hotfix-audience is live (previous files in `hotfix-audience/`).
  Project #10 Quantum Random Number Generator was created (lead [member]). Meetings 1–4 are scheduled at AFIT Hall A1.
  The invitation (Mail #511) was delivered to all 34. The six introductions (Mail #512–517) were delivered, and all are in Sent.
