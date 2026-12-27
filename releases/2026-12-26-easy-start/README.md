# Easy start · live since 26 Dec 2026

**LIVE since 26 Dec 2026, 12:03 WAT (11:03 UTC).** John approved, and `go-live.sh` ran with every check passing
(`review/go-live-live.log` in the release package). The database change `engage.0009_projects_together` was applied.
Backup: `backup-20261226-105418/`; undo with `./rollback.sh` (or `UNDO_DATABASE=1 ./rollback.sh` to remove the database
change too). Nothing was emailed or posted by this release.

(Before approval this section read: built in staging, not live.)

## What changes

| Switch | What members see |
|---|---|
| Short registration (`short_join`) | After the Join page and the account email, two screens: **Your interests**, then **Check and submit** with the two agreements and the news choice. Skills, idea and availability are no longer asked before joining. Staff see the application as before, with "Agreements" and an "After joining" note. Sections already saved on the longer form are kept. |
| Say hello first (`say_hello`) | A member who has never posted gets one card on Home: **Say hello to the community**, pre-filled from what they told us ("Hi everyone, I'm Zara. I study Computer science at KASU."). They can change it, add one thing they'd like to learn or build, post it, or choose Not now. Unread notices, reviewer changes and work due soon still come first. |
| About you, by tapping (`about_you`) | One question at a time on Home: level (only staff see it), what they can already do, what they'd like to learn or build. Tap and save, or skip. Nothing to type. |
| Sentence starters (`post_starters`) | In the post box: Say hello, Ask a question ("I'm stuck on…"), What I'm learning, Looking for a teammate. Each fills the first words and the post type. "One sentence is enough. Write the way you talk." |
| Lighter Week 1 (`week1_light`) | Each section asks for less. Step 1 starts with a tap ("Which area is it in?") and one sentence is enough to count. Existing drafts, answers and deadlines are not changed. |
| Members can start a project (`project_start`) | **Start a project** on Projects: a name, one or two sentences, tap the roles needed, an optional link. About a minute. At most 3 a day per member. The team space works at once. Every member can find it in Projects only after staff choose **List it in Projects** under Insights → **New projects (n)**, also in search as "New projects to look at". Staff can also choose **Don't list it**, with a reason the lead is told. |
| Working together (`team_space`) | On a project page, for the team: a **To-do** list (anyone on the team adds one, names who's on it, ticks it off), **Team updates**, **Invite someone** (the lead invites a member, who answers Join the team or Not now), and **Links** (repository, demo). |

A project that is waiting for the staff check, or that staff chose not to list, gets no Community updates. Community is seen by everyone, so posts would get round the check. The team uses the to-do list until the project is listed, and the lead can't open it to requests on their own.

## The phone app

The phone app's own code isn't in this repository, only the server it talks to. The app gets its screens from the server, but it shows its review step without fields, and its Home handles the first-step card. So the **short registration** and the **hello card** stay **website-only** for now (`behaviour.features.for_web`). The app keeps today's longer registration, its Home is unchanged, and its own tests pass unchanged. People who sign up in the app get today's account email wording. Once the app's review screen shows the agreements, the short form can be offered to it too.

The lighter Week 1 also reaches the app: it uses the same answer boxes with friendlier guidance. The app doesn't show the area tap yet.

## Why the database changes

Migration `engage.0009_projects_together`. It is additive:

- `engage_opening.waiting_check`: true while a member-started project waits for the staff check. It has a database default (false), so the old code can still add openings after an undo. The rehearsal checks this.
- `engage_joinrequest.invited_by_id`: set when the lead invited the person rather than the person asking. Can be empty.
- A new table `engage_projecttodo` for the team's to-dos.

No existing data is changed. No member-data script is needed: everything starts empty.

## What it doesn't do

- No voice notes. John left those out.
- Nothing is emailed or posted by this release. No one is told about the changes. A "say hi in one line" post from John is a separate decision.
- No replies, cheers or activity are generated.
- Existing Week 1 work and deadlines are untouched.

## Files

Changed: `behaviour/features.py`, `dashboard/member_home.py`, `dashboard/member_pages.py`, `engage/community.py`, `engage/drafts.py`, `engage/models.py`, `engage/projects.py`, `engage/urls.py`, `guide/palette.py`, `mobile/api.py` (marks app requests, nothing else), `operations/reporting.py`, `people/intake.py`, `people/portal.py`, `static/css/member.css`, `static/js/community.js`, and the templates `dashboards/member.html`, `member/pages/draft.html`, `member/pages/project.html`, `member/pages/projects.html`, `member/parts/composer.html`, `member/parts/next_step.html`, `member/parts/project_manage.html`, `operations/insights.html`, `portal/apply.html`. Five older test files turn the new switches off, so they keep testing the switched-off behaviour.

Added: see `added.txt`.

## Checks run

- 28 new tests: 17 in `config/test_easystart.py` (including the phone app staying on the longer form) and 11 in `config/test_projects_together.py`. Full suite: 400 tests, OK (1 skipped). Log: `review/full-tests-2.log`.
- `manage.py check`: no issues. `makemigrations --check`: no changes.
- Rehearsal on a throwaway MySQL 8.0.46 copy of live (names removed): 45 PASS, 0 FAIL (`review/rehearsal/summary.log`). It covered:
  - a changed live file refused;
  - a failed check undoing itself;
  - go-live;
  - a member starting a project, adding a to-do and not reaching Community before listing; another member unable to open it until staff list it;
  - rollback refused after a later change, then rollback keeping the database change;
  - the old code adding an opening and a join request with the new columns present;
  - go-live again; rollback with `UNDO_DATABASE=1`; go-live from scratch.
  - Emails queued stayed at 284 throughout, so nothing was sent.
- Screenshots in `review/shots/`, wide and phone, using made-up staging data: 18 pages, no errors, no sideways scrolling.

## Undo

- `./rollback.sh` puts the old code and styles back and keeps the database change (to-dos and invitations stay).
- `UNDO_DATABASE=1 ./rollback.sh` also removes it (to-dos and invitation marks are lost).
- It refuses if the live site was changed after this went live, unless `FORCE=1`.
- Any single change can instead be switched off on the Behavioural intelligence page.
