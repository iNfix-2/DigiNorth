# Release 2: Learn with a mentor · live since 25 Dec 2026

**LIVE since 25 Dec 2026, 03:33 WAT (02:33 UTC).** John approved, and `go-live.sh` ran with every check passing
(`review/go-live-live.log`). Backup: `backup-20261225-022250/`; undo with `./rollback.sh`. The database step took about
6 minutes because the disk was busy (other programs' video work); the site kept serving the old code until the switch.

John also approved loading the starter steps: `load_learning_steps` reported 31 to add, then saved **31 drafts**
(`review/load-steps-live.log`). Members see none of them until staff approve a track. Nothing was emailed; the queue
had 0 waiting before and after. Nobody has been invited to mentor yet.

After go-live, a read-only check on live (rolled back) gave these results:
- a manager gets Learning, the paths tab with all 31 drafts and the mentors tab with 6 "Ask to mentor" buttons;
- a member gets Home, Learn, the plan, ask-for-a-mentor and help pages, with Learn in the menu and no draft shown anywhere;
- a member gets 404 for a draft step and 403 for the staff page.

(Before approval this section read: built in staging, not live.)

## What it adds

**Members: Learn** (menu, and the fourth place in the phone bar; Projects moves to the top of More)
- **Learning plan.** Track, starting level, goal and hours a week. The page is prefilled from the member's application (topics, level, "in six months", hours), but nothing is saved until the member saves it.
- **Learning path.** Approved steps for their track: a free resource, what they'll be able to do, and a small thing to make. They mark a step "done" with a one-line note and optional link, or "I already know this".
- **Ask for a mentor.** A goal, a topic, the kinds of help wanted, when they're free and how they'd like to meet. The request goes to staff.
- **Shared mentorship space.** Notes, questions, plans and check-ins, plus the next time to talk. Only the pair write in it. Staff can read it, and both people are told so on the page. Phone numbers are never shown.
- **Ask for help.** Posts a Community question, and active mentors on that track are told under the bell. When asked from a step, the step's name is added to the post.
- **Mentoring.** Someone invited to mentor sees what they wrote in their application and answers yes or no. Saying yes means choosing topics, how many people (1–5), availability and a line about themselves. They can pause.
- **Home card.** "Learn with DigiNorth" (start), or "Keep learning" (next step, progress, mentor, next talk). Mentor requests and invitations also show here.

**Staff: Learning** (management menu, same rule as Mail)
- **Figures:** waiting requests, active mentorships and how many talked this week, mentors, plans, members who finished a step this week, approved steps, drafts to review.
- **Requests:** suggested mentors, best match first, with how many places each has free. Staff can take a request themselves, which starts the mentorship at once; anyone else is asked first. Each request has a staff-only note and a close button. Closing sends nothing.
- **Mentorships:** each pair, with message count, last message and next talk, and a link to read their space.
- **Mentors:** people mentoring now, and the members who offered to mentor in their application, with "Ask to mentor".
- **Learning paths:** steps per track, which staff can approve, send back to draft, retire, edit or add (one at a time or a whole track's drafts).
- **Help questions:** questions asked from Learn, how many mentors were told, and replies.

## Decisions taken (John, 25 Dec)
1. Mentors are peer mentors plus staff. The 6 who offered in their application are invited with John's approval, and nobody is listed until they agree. Staff cover the rest. Professionals can join through the same profile later.
2. Pairs talk on DigiNorth, and the team can read it if there's a concern.
3. Claude drafts the starter steps from free resources and John (or the team) approves them. Members see nothing until a step is approved.

## Safety and the standing rules
- **Drafts stay hidden.** Draft and retired steps never reach members; the page for a draft step returns 404.
- **No assumed responsibility.** An invitation creates an "invited" profile. Only the member's own "yes" makes them a mentor. A mentor who said no can't be re-invited from the button.
- **No surprises for learners.** A learner never sees who was asked or who said no. A mentor's reason for saying no goes to staff only.
- **No email from this code.** Notices use keys starting `engage:learn:`, so they show under the bell. The existing alert email job may then send one: not between 21:00 and 07:00 Lagos time, at most one per 30 minutes. Checked: no email was queued in the tests or in the rehearsal.
- **Nothing private shared by default.** A finished step's note goes to the mentor only if the member leaves "Share this with my mentor" ticked.
- **No promises.** There is no reply-time promise; members are told that "Mentors are volunteers, so it can take a few days".
- **Nothing made up.** No fabricated activity. The only automatic lines in a space are labelled "DigiNorth" (the start, the end, a meeting time someone set).

## Schema (justified)
One additive migration, `learning.0001_initial`: nine new tables. No existing table changes. It's needed because plans, steps, progress, mentor profiles, requests, mentorships, entries and help questions have nowhere to live today. On MySQL the two "only one at a time" rules (one waiting request per member, one open mentorship per pair) are not enforced by the database (W036), so the code checks them.

## Existing files changed
- `settings.py` and `urls.py`: the app and its URLs.
- `behaviour/features.py`: the new switch `learning`. It's on by default, and turning it off hides the menu item and the Home card without a deploy; open spaces keep working.
- `engage/templatetags/member_shell.py`: member menu and phone bar.
- `dashboard/demo.py`, `dashboard/layout.py`, `components/navigation.html`: staff menu.
- `dashboard/member_home.py`, `dashboards/member.html`: the Home card.

New: `learning/` (models, services, views, urls, migration, `load_learning_steps` command), 10 templates, `static/css/learning.css`, `test_learning.py`.

Participation figures: finishing a step with a note counts as a contribution (`learn`), and so do asking for a mentor (`mentor_ask`) and writing in a space (`mentoring`). "I already know this" counts as nothing.

## Checks
- **Tests.** The full suite passes: 336 tests (313 earlier plus 23 new). After the last fixes, the learning, member design, dashboard, Release 1 and acceptance tests pass again (84).
- **Screenshots.** 42 screens on a 1366 px laptop and a 390 px phone (`review/shots/`). None show page errors or sideways scrolling, and all were reviewed by eye; the four issues found were fixed.
- **Links.** All 31 starter links opened on 25 Dec. Three sites that block or rate-limit automated checks (CISA, Canva, TryHackMe) were replaced.
- **Rehearsal.** `review/rehearsal/summary.log`: 45 checks pass and none fail. It ran on a throwaway MySQL 8.0.46 copy of live data with names removed, in these stages:
  1. A changed live file makes go-live refuse.
  2. A failed check makes go-live undo itself.
  3. The real go-live. The loader reports 31 steps, and the live track names match.
  4. A member and a manager use Learn end to end, and 6 candidates are found.
  5. Undo refuses after a later change, then works with the tables kept; the old pages work.
  6. Going live again uses the kept tables.
  7. `UNDO_DATABASE=1` removes the tables.
  8. Going live from scratch works.

  The emails-queued count stayed at 256 throughout. The copy and its container were deleted afterwards.

## Putting it live (needs John's approval)
```
cd ~/Documents/Apzs/Diginorth/release-packages/Diginorth-learning && ./go-live.sh
```
Undo: `./rollback.sh`. This keeps the tables. While they stay, deleting a member with learning records (or a Community question asked from Learn) is refused by the database. `UNDO_DATABASE=1 ./rollback.sh` removes the tables and all learning data. If the live code changes after go-live, copy those changes into `new/config` so the undo still matches.

## After go-live: each step needs its own approval
1. **Done 25 Dec 03:40 WAT.** Load the drafted starter steps (31 drafts across 6 tracks; members see none of them):
   `"$PY" live-manage.py load_learning_steps "$PWD/staging/starter_paths.json"` (give the full path) (report only), then with `--save`. Approve them on Learning → Learning paths, a track at a time.
2. **Invite the 6 mentor candidates.** Use "Ask to mentor" on Learning → Mentors. This puts an invitation under each person's bell, and the alert email follows within the quiet-hours rules.
3. Optional: About pop-up rows (PageGuide) for the Learn pages.

## Staging
`env.sh`, then `$PY manage.py runserver 127.0.0.1:8116`. The made-up data is in `dev.sqlite3` (`staging/seed_learning.py`). Sign-ins are in `staging/.logins`, private (file mode 600). `staging/shots.js` retakes the screenshots.
