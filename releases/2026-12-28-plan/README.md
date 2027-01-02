# "What we can do" plan (28 Dec 2026)

Asked by John: "implement this" (the "What we can do" tab of the 28 Dec review doc). Every fix in the plan is built here,
each behind its own switch on the switches page (Behavioural Intelligence → Switches), so each can be turned on or off
without a release.

Not live yet. Waiting for John's approval to run go-live.sh.

## What changes, by fix

| Fix | Switch | When it goes live |
|---|---|---|
| 1. A first visit ends with a small saved win | first_win | on |
| 2. Week 1 part 3 is one sentence; feedback folded | week1_next | on |
| 2. Returned work reads "One change to make" | kind_review | off: management turns it on |
| 3. Requests: reminder at 2 days, the team at 4 days, "Waiting on" on Home | request_followup | off |
| 4. Reply starters under the reply box | reply_starters | off |
| 4. Rota invitation answered on Home; on-duty list in Community | rota_answer | off |
| 5. "For you today" on Home; phone fold; block taps recorded | for_you_today | off |
| 6a. Challenge pages start the challenge; no bell notice for everyone | challenge_start | on |
| 6b. "Pause my emails" link, and the fresh-start email script | (no switch; the script needs approval) | the link works; nothing is sent |
| 6c. Invite a coursemate to your project | invite_mate | off |

Always on, as a fix: when someone asked for feedback presses "I can't help", the facilitators are now told. Before, the
notice went back to the same person, so the request stopped there.

### 1. First win (first_win)
On Home, a first-time member's card is "What's one problem you've noticed?": tap an area, finish a started sentence,
"Save it, only for me". It becomes part 1 of Week 1, private. Then "Saved. That's the first part of your Week 1." with
"Post my hello" (their sentence added to the hello) or "Keep it private". "Not now" waits an hour, and the card stops
after two "Not now"s. A sentence start on its own is refused. The phone app keeps its own first step (web only).

### 2. Week 1 (week1_next, kind_review)
Part 3 is "Your next step": one sentence is enough to hand in. Feedback (asking for it, or what someone said) is
folded under "Add feedback you've had, or ask for it (optional)", open when there is already some. The first hand-in
says "Handed in. That's your first piece of work on DigiNorth." With kind_review, returned work reads "One change to
make" with "Everything else you wrote is saved."

### 3. Requests get an answer (request_followup)
Join requests, mentor matches and feedback requests made after the switch is turned on:
- after 2 days, one reminder to the person asked;
- after 4 days, the DigiNorth team (management) is told, and so is the person who asked. A feedback request becomes
  "Needs help" so a facilitator can answer;
- an invitation to join a project gets the reminder only.
The member sees "Waiting on {who} for {what} · asked {when}" under the main card on Home. Notices go under the bell, and
the alert emails carry them, with their quiet hours. Not built: answering "Say yes" straight from the email without
signing in. That needs signed one-time links, and the reminders open the request page instead.

### 4. Members welcome members (reply_starters, rota_answer)
- Reply starters: "Welcome! I'm also…", "I've seen this at…", "Have you tried…", "One question:…" under every reply
  box. A start alone is refused. A member's first reply to a post says "Thanks. {name} will get a notice that you replied."
- Rota on Home: someone whose rota place is "asked" sees "Would you welcome new members on {day}s?" with "Yes, {day}s",
  "Another day" (pick a day) and "No thanks". Only they can answer; it's audited as theirs, and management gets a notice.
  Agreed people see their day, "I'm away this {day}: pass it on" and "Stop". "No thanks" is final: nobody asks again.
- On duty: someone agreed and on duty today sees "Waiting for a first reply" at the top of Community, oldest first, or
  "Nobody's waiting. Thanks for being on today."

### 5. For you today (for_you_today)
Up to three real things that name the member, above the main card: a reply to their post, a join request, a feedback
request or a mentor match waiting for their answer, a meeting today, or Week 1 they started. Nothing is listed twice,
so a thing already in the main card is left out. With nothing new: "Nothing new for you since {day}. Here's one small
thing you could do." On a phone (640 px and narrower) everything after the main card folds under "More on DigiNorth";
without the script nothing is hidden. Tapping a link records only which Home block it was in (event home_tap), never what
is in it, at most 60 an hour.

### 6. Challenges, the quiet group, inviting a coursemate
- 6a (challenge_start): "About 2 minutes · points · closes", the true count ("Nobody has taken part yet. Yours can be
  the first."), and for "Map one problem" the first-step box on the page, with "Save it only for me". An entry becomes
  the member's first step and Week 1 part 1. New challenges no longer send a bell notice to everyone; the weekly email's
  "This week's challenge" and Home's activity list show them.
- 6b: scripts/fresh-start.py writes one personal email from John to the quiet first group (approved before 18 Dec, no
  visit since 21 Dec, reachable, no stopped emails): "A fresh start on DigiNorth, {first name}", "Take my first step"
  and "Pause my emails". DRY by default, rolled back; it refuses to keep anything while first_win is off. Pause stops
  everything except the weekly summary (and task and meeting reminders) until they turn it back on from the same page.
- 6c (invite_mate): "Invite a coursemate" on a project page, for its lead and team, once the project is listed. It makes
  the member's own shared link (the same kind as the team's group links, so it shows in Insights → Shared links), with
  words they can change, and Share (the phone's share sheet, or WhatsApp on a computer) or Copy. The person opening it
  sees "{first name} invited you to work on {project}". Members who are signed in go straight to the project. Nothing is
  sent for the member, and there are no rewards for inviting.

## Files

Changed: behaviour/features.py, behaviour/jobs.py, dashboard/member_home.py, dashboard/member_pages.py,
dashboards/member.html, engage/community.py, drafts.py, first_step.py, projects.py, responders.py, shares.py, urls.py,
views.py, templatetags/member_shell.py, static/css/member.css (new rules at the end), templates for share_landing, stop,
challenge, draft, feed, project, draft_asks, next_step and replies.
New (added.txt): engage/answers.py, static/js/first-step.js, home.js, invite.js, reply-starters.js, member/parts
draft_field.html, for_you.html, rota.html, waiting.html, and config/test_plan.py.
Older tests that check the switched-off behaviour now turn these switches off (test_release1, test_easystart,
test_week1_help, test_member_design, test_community, mobile/tests.py).

No database change: no migration. New URLs: /dashboard/rota/answer/, /dashboard/engage/home-tap/,
/dashboard/projects/<id>/invite/. A member's invite link is an ordinary shared link whose short name is
p<project>-<8 letters>. Note for account deletions: a member who made an invite link owns a shared link, which has to be
closed or removed before their account can be deleted.

## Checks

See the end of this file for the results of: config.test_plan (48 tests), the full suite, makemigrations --check,
screenshots (review/shots) and the rehearsal (review/rehearsal/summary.log).

## Go live / undo

    ./go-live.sh      # stops and changes nothing if live has drifted; undoes itself if a check fails
    ./rollback.sh     # puts back the code and the style list from the latest backup; removes the new files

Turning a switch on or off is done on the switches page and needs no release.

## Results (28 Dec)

- Full suite on the staging copy: 491 tests, OK (1 skipped). Log: plan-full-suite-2.log in the session scratchpad.
- After the last template edits: config.test_plan, config.test_visual and config.test_acceptance, 67 tests, OK.
- makemigrations --check: no changes. Django check: OK.
- Rehearsal (review/rehearsal/summary.log), on MySQL 8.0.46 with made-up data: drift stop, waiting-migration stop,
  undo after failed checks, go-live, rollback refusing after a later change then succeeding, and go-live again. All as expected.
- Screenshots: review/shots (30 before/after images). No JavaScript errors; nothing scrolls sideways.
