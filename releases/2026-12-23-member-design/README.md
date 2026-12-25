# Diginorth-member-design: member workspace to the approved design

**Status: LIVE since 2026-12-23 22:05 GMT (23:05 WAT).** John approved Checkpoint A and B on 2026-12-23, then said "make all update go live when done". `go-live.sh` ran after Checkpoint C passed; backup in `backup-20261223-220346` (`latest-backup`). Undo: `./rollback.sh` (code and styles list; members' work stays). Tour step undo: `UNDO=1 DRY=0`, then `tour-step.py` (see Live below).

**Since 2026-12-23 22:59 GMT the sign-in restyle (`../Diginorth-signin`) is live on top of this package.** To undo this package, run that package's `rollback.sh` first; this one refuses while live differs from `new/config`. John's own account also has a member workspace (ws 52, made with `member-view.py`; undo `UNDO=1`).

- Baseline: a copy of live `Diginorth/config` taken 2026-12-23 (git `c1c1db4` plus the uncommitted live tree; sha256 of all 440 files is in `baseline.sha256`). On 2026-12-23 at 19:40 WAT, live still matched `original/config` exactly.
- Approved design: `~/Desktop/DigiNorth_Django_Handoff/DigiNorth_Handoff/` (Design_Reference.html, 38 screens; DigiNorth_Django_Brief.md; Acceptance_Checklist.csv).
- Rules for this package: never touch the live directory, `/mnt/storage/static/diginorth/`, the live `.env`, timers or the mail queue. Make no live data or messaging changes. Send nothing externally.

## Folder

| Path | What it is |
|---|---|
| `original/config/` | The live code at the baseline, untouched (for diffs and rollback) |
| `new/` | The working copy (`manage.py`, `core/`, `config/`), with no `.env` |
| `env.sh` | Staging settings: SQLite `dev.sqlite3`, DEBUG on, no email keys, port 8110 |
| `dev.sqlite3` | Staging database, synthetic data only |
| `staging/seed.py`, `staging/reset.sh` | Rebuild staging with the four reference states. `seed.py` refuses any database except this package's `dev.sqlite3` |
| `staging/dev-base.sqlite3` | Clean migrated database that `reset.sh` starts from |
| `staging/photos/` | The kit's sample portraits, used only as staging profile photos |
| `staging/render.py`, `staging/shoot.sh`, `staging/reference_pages.py` | Render staging pages and reference screens to HTML, then screenshot both |
| `review/checkpoint-a/` | Comparison page (`index.html`), screenshots (`shots/`), rendered HTML, reference screens |
| `review/checkpoint-b/` | Comparison page (`index.html`), staging pictures (`shots/`), reference pictures (`shots-ref/`), rendered HTML (`html/`), the old pages before the change (`before/`, `shots-before/`) |
| `staging/pages_b.txt`, `staging/render_b.sh`, `staging/shoot_b.sh`, `staging/reference_all.py` | Checkpoint B: the page list (name, account, address), rebuild-render-shoot in one go, and the reference screens as standalone pages |
| `go-live.sh`, `rollback.sh`, `live-manage.py`, `added.txt`, `added-dirs.txt` | Checkpoint C release: switch with checks and automatic undo; undo; read-only checks with the live settings; the 67 files and 4 folders this release adds |
| `tour-step.py` | The one live content row (members' welcome tour stop "Projects"), with dry run and undo |
| `backup-20261223-220346/`, `latest-backup` | Live code and styles list from just before go-live |
| `review/checkpoint-c/` | Acceptance sheet (`acceptance.csv`), test log, screen-size results (`viewport.tsv`), rehearsal script and logs (`rehearsal/`), go-live, smoke test and tour step logs |
| `staging/viewport.sh`, `staging/viewport.js` | Measure every page at the checklist's nine screen sizes |

## Staging

```
cd ~/Documents/Apzs/Diginorth-member-design
./staging/reset.sh                       # clean database plus the four states (times count from now)
cd new && . ../env.sh && $PY manage.py runserver 127.0.0.1:8110
```

Sign in at http://127.0.0.1:8110/login/ (on the server itself). The password for every staging account is `member-design-review`.

| Account | Reference screen |
|---|---|
| amina.returning@example.com | 01 Returning member: one of three Week 1 sections drafted |
| amina.first@example.com | 02 First visit: nothing started, no earlier visit |
| amina.changes@example.com | 03 Changes requested |
| amina.used@example.com | 04 A project used my idea; 14 the team's change |
| amina.feedback@example.com | 05 notifications, 13 SmartAttend answer sent, 20–22 feedback step and Zainab's reply |
| amina.ready@example.com | 11 join request pending, 16 SmartAttend tried her answer, 23 review before submitting |
| amina.submitted@example.com | 24 submission receipt |
| amina.approved@example.com | 26 approved work, 36–37 portfolio and member preview |
| amina.replied@example.com | 15 replied to AFIT Nest's follow-up, 35 add to portfolio |
| tunde.ibrahim@example.com | AFIT Nest's lead: join requests, answers and weekly questions on the project page |
| daniel.okafor@example.com | Management (facilitator and reviewer) |

Every Amina is enrolled in the staging program "General Technology Foundations", Inaugural cohort (9 Jan – 5 Feb 2027).
`./staging/render_b.sh` rebuilds staging and renders and screenshots every Checkpoint B page.

Everyone in staging is fictional and has an example.com address.

## What changed (Checkpoint A)

Diff against `original/config`. No migrations, no settings changes and no data scripts.

| File | Change |
|---|---|
| `dashboard/member_home.py` | Next-step order and copy from the brief's table (View feedback → See what changed → Finish my work → Continue my draft / Review my work → Use my introduction → Share one problem → Add to portfolio → Help a teammate → Answer it → Explore projects). New: `activity()` (3 rows from the member's notices, open starter questions, Community posts and running challenges, with actor, photo or initials, icon and time), `progress_card()`, `meeting_card()`, `projects_for()`, `collaborators()` |
| `dashboards/member.html` | Rewritten as the approved two-column Home. No About-this-page strip |
| `templates/member/` (new) | Member shell (`sidebar.html`, `topbar.html`, `bottom.html`, `sheet.html`, `workspace_switch.html`) and reusable Home parts in `parts/`: next step, activity and activity row, progress, meeting, project card, collaborators, empty state |
| `engage/templatetags/member_shell.py` (new) | `member_menu`: one list for the sidebar, bottom bar and More sheet, with the active row and the My work count |
| `templates/layouts/base_dashboard.html` | Members get `body.m-ui`, the member shell and `member.css`. Other roles are unchanged. New `page_guide` and `body_class` blocks |
| `static/css/member.css` (new) | Port of the reference CSS, scoped to `body.m-ui`, `m-` classes, the reference breakpoints (1350, 1151–1349, 961–1150, ≤960, ≤370, ≤360) |
| `static/images/member/` (new) | `ideas.svg` and `kaduna.svg` from the kit; `cover-1..4.svg`: illustrated project covers |
| `static/images/icons.svg` | Four Lucide symbols added: bookmark, clock-3, pencil-line, message-circle |
| `static/js/dashboard.js` | A sheet row that opens Help closes the sheet first |
| `guide/templatetags/guide.py` | The first-login welcome no longer pops up over member Home (the tour is still in Help) |
| `test_member_design.py` (new) | 9 tests: shell and roles, next step and progress, review/submitted/returned/approved states, used-idea notice, honest activity heading, three-row limit and directory privacy, meeting card, project save/Not-for-me |
| `test_return.py`, `test_community.py`, `test_engage.py`, `test_guide.py` | 4 tests updated to the new Home (see below) |

### Tests

- `manage.py check`: no issues.
- `manage.py test config`: **231 tests, OK** (222 existing + 9 new). Run 2026-12-23 on the staging copy.
- Updated on purpose, because the approved design changes what Home shows:
  - `test_return`: the first task now comes before a live starter question (screen 02), and the copy is "Continue your problem map", "View feedback" and "You’re going".
  - `test_community`: the challenge and new posts appear in Home's activity list, not a "This week at DigiNorth" panel.
  - `test_engage`: an open project appears under "Projects for you", not "Projects looking for people".
  - `test_guide`: members get no welcome pop-up on Home and still have the tour; the pop-up is checked on an ambassador.

### Migration and rollback notes

- No schema change. No member-data script. No settings change.
- Go-live (Checkpoint C, after approval) will copy the files above and collect static, following the earlier packages' `go-live.sh` pattern. Rollback will put back the same files from `original/config` and remove the new ones.
- Guide content: the welcome tour's step 4 still names "Innovation" (it targets `nav-innovation`, which members no longer have in the sidebar, so the step is skipped). It's admin-editable text in Guide manager, so no code is needed. It's listed for John to approve at go-live.

## What changed (Checkpoint B)

Diff against `original/config` (on top of Checkpoint A). Still no migrations, no settings changes and no data scripts.

| File | Change |
|---|---|
| `engage/projects.py`, `engage/urls.py` | Members get the catalogue with tabs (All, For you, My teams, Saved) and a new project page (`/dashboard/projects/<pk>/`, name `project-page`). It opens only for a team the member can join, is on, has answered, or one with a live question; management sees all. Lead tools (waiting requests, answers to review, weekly questions, updates, openings) are on the same page. `act` honours a safe `next` |
| `engage/questions.py` | Member question page: the question, what changed using my answer, its sample and follow-up, portfolio link |
| `engage/drafts.py` | Week 1 wording and step titles from the design; member editor, review and feedback-request pages; "Save and exit" returns to My work; `due_long()` |
| `engage/community.py` | Feed (filters, composer, side column), post, challenge, People and a member's profile in the member design; `describe()` writes the line under each name |
| `engage/portfolio.py` | Member portfolio with Available evidence and dialogs; ticking "Visible to members" while adding shares the entry (the member's own choice, like the Share button); `next_points()` uses the real points rule |
| `dashboard/member_pages.py` (new) | My work, Meetings (focus meeting, RSVP dialog), Programs (enrollment, cohort, phases), and the welcome page (`/dashboard/welcome/`, goal and interests) |
| `operations/views.py` | Members: `/work/`, `/meetings/`, `/programs/` and a meeting record open the member pages when there's no query string (older filtered links keep the shared page); Notifications and Settings pages; the preferences form now returns members to Settings. `preference_rows()` is shared |
| `accounts/member_links.py`, `accounts/views.py`, `templates/accounts/login.html` | `project-page` and `member-welcome` are allowed sign-in destinations; `destination_label()` says where an email link goes without naming the record |
| `engage/templatetags/member_shell.py` | Saved → Projects' Saved tab, Opportunities → For you; `face_of` tag; `since` filter |
| `templates/member/page.html`, `member/about.html`, `member/messages.html`, `member/crumb.html`, `member/pages/*`, `member/parts/*` (new) | The member page frame (back link, title, `?` About button) and every member screen |
| `templates/layouts/base_dashboard.html`, `templates/guide/page.html`, `templates/guide/page_dialog.html` (new) | `crumbs` and `messages` blocks (members get toasts); the About dialog as its own part |
| `static/css/member.css`, `static/js/dashboard.js`, `static/images/icons.svg` | Page styles; a small `data-dialog` opener; one `save` icon |
| `test_member_pages.py` (new) | 11 tests (below) |

### Tests (Checkpoint B)

- `manage.py check`: no issues.
- `manage.py test config`: **242 tests, OK** (231 from Checkpoint A + 11 new). Run 2026-12-23 on the staging copy.
- The first full run found 10 failures. Three were real gaps, now fixed:
  - The meeting page for members now shows the published summary, decisions, follow-up tasks and your attendance, as the shared page did. Private minutes and unpublished decisions stay hidden.
  - My work's empty state uses the shared "nothing yet" text and its "Explore learning resources" link.
  - The question page's privacy line names the team: "Only the AFIT Nest team will see your answer."
- Seven tests were updated because the design moves things. What each test checks is unchanged:
  - `test_community`: the first task and team update are checked on the project page; "Show me in People".
  - `test_engage`: Ask to join, Request pending and the lead reading the note are on the project page.
  - `test_operations`: members' titles are "My work" and "My programs".
  - `test_return`: Follow updates and Withdraw are on the project page; "Available evidence"; notification preferences open inside Settings.
- Also changed while fixing those: catalogue cards show the roles the team needs (up to two), as in the design. People cards show up to three skills. The People intro reads "Meet other builders at DigiNorth", because the design's "in Kaduna" tripped the privacy check for a member's location.
- New in `test_member_pages.py`: project page access, catalogue tabs and the staff page, meetings page and RSVP (and old filtered links), programs with and without an enrollment, People line and directory privacy, portfolio evidence and sharing only when ticked, Settings shows every switch so saving changes only what the member changed, Notifications lists and Mark all read, welcome page saving interests and keeping other words, sign-in line that doesn't name the record, and `since`.

### Migration and rollback notes (Checkpoint B)

- No schema change, no member-data script, no settings change. The staging-only fixtures are in `staging/seed.py`.
- New addresses: `/dashboard/projects/<pk>/`, `/dashboard/welcome/`. Rollback removes them with the files.
- Go-live and rollback scripts come at Checkpoint C.

### Intentional differences (Checkpoint B)

1. "About this page" stays, as a `?` button beside the title; it opens by itself on a first visit only (John's 22 Dec request).
2. RSVP: Going / Maybe / Unable to attend. The design's in-person/online split needs a field (question for John).
3. Feedback on a team change is written text, not the design's made-up choices.
4. Feed side column: challenge, projects followed, people. Points and leaderboard stay on Challenges.
5. Illustrated project covers (no picture field).
6. Challenges show points and closing day; no minutes estimate.
7. Nothing simulated or pre-filled (no sample text, Next visit, pretend team responses). Screen 16's correction flow is the team's sample, read-only.
8. Real cheers, replies, people and times.
9. Phases have no opening date: "Not open yet".
10. Notifications is a full page (All / Needs you / Updates, Mark all read); opening a notice marks it read; no per-row Mark read.
11. Settings shows every switch (saving sets them all). Quiet hours fixed 9 pm–7 am WAT, shown as a note.
12. Sign-in keeps today's page (shared with staff) plus the destination line; no "Continue as Amina" (question for John).
13. Welcome (08) inside the member layout, reached from Settings → Interests; doesn't open by itself (question for John). The goal isn't stored.
14. Portfolio points line uses the real rule ("Hand in … to earn 10 points").
15. People line from records; search; members can hide themselves.
16. Meetings use the meeting's own title everywhere.
17. Saved / Opportunities open Projects' Saved / For you tabs.
18. Request feedback has its own page when JavaScript is off (21).

## Checkpoint C: regression and release

John approved Checkpoint B on 2026-12-23 ("yes, approved, go ahead with checkpoint C") and then asked for it to go live when done ("make all update go live when done").

### What changed (Checkpoint C)

The acceptance checks found two real problems, now fixed. No other behaviour changed.

| File | Change |
|---|---|
| `dashboard/member_pages.py` | Meetings: the member's replies for the listed meetings in one query; decisions and follow-up tasks only for the meeting shown in full |
| `templates/member/parts/meeting_side.html`, `templates/member/pages/meetings.html` | A cancelled meeting (opened from an older link) says "This meeting was cancelled" and offers no reply. Before, it offered a button the server refused |
| `engage/community.py` | Faces for every author and person on a page at once (`feed_rows`, People); `directory()` reads project leads in one query |
| `engage/questions.py`, `engage/projects.py`, `engage/recommend.py` | Who answers newcomers and how big each team is, worked out once for a list of projects (`recent_visitors`, `contact_visits`, `team_sizes`). Same decisions as before, including the backup when the lead is away |
| `test_acceptance.py` (new) | 5 tests named after the checklist rows DN-04, DN-07, DN-08, DN-19, DN-24 |

Before the fix, Home went from 87 to 105 database queries when 6 more people, projects, meetings and posts were added. People went from 46 to 70, and Projects from 41 to 71. Now every member page asks the same number of questions however many records there are (`test_dn24`).

### Tests (Checkpoint C)

- `manage.py test config`: **247 tests, OK** (242 + 5 new), 2026-12-23, log in `review/checkpoint-c/test-suite.log`.
- `manage.py check`: no issues. `check --deploy` in the rehearsal (debug off) reports W005, W021 (HSTS options live has never set) and W009 (the rehearsal's own short key). None come from this package.
- Screen sizes (`staging/viewport.sh`, results in `review/checkpoint-c/viewport.tsv`): 40 pages at 320×740, 360×800, 390×844, 768×1024, 960×900, 961×900, 1024×768, 1280×900 and 1440×960 in headless Chrome. No page scrolls sideways and nothing sticks out past the edge (0 of 360). The bottom bar shows through 960 and the sidebar from 961, never both. Home's main button is 322–345 px from the top on phones, above the bottom bar.
- Acceptance sheet: `review/checkpoint-c/acceptance.csv` (written by `write_acceptance.py` and `acceptance_rows.py` from the kit's checklist): **18 Pass, 7 Partly**. Each Partly row says what's left and who does it. Most need real phones or inboxes: links from Gmail and WhatsApp, the keyboard over a form, a screen reader, 200% text.

### Release

- `go-live.sh` does the following:
  - checks live still equals `original/config`, the service is running, the static list is writable, and the new code has the same migration files and passes `check` with the live settings
  - checks that `migrate --plan` has nothing to do (it only reads)
  - backs up the code and `staticfiles.json` to `backup-<time>` and points `latest-backup` at it
  - collects static beside the old files, then switches the code with one rsync and a graceful reload
  - checks the live site: the new sign-in line, health, the public pages, 13 member addresses sending signed-out visitors to sign-in, the new styles and pictures served, the live `check`, and that the code equals `new/config`
  - if any check fails, it runs `rollback.sh` by itself
  - sends nothing and changes no data
- `rollback.sh` does the following:
  - puts back the backed-up code and styles list
  - removes the 67 files in `added.txt`, and the folders in `added-dirs.txt` once empty
  - reloads
  - refuses (unless `FORCE=1`) when live was changed after go-live
  - has no database step, because this release has no database change. Members' work saved with the new pages stays, and the old pages show it
- Rehearsal (DN-25): `review/checkpoint-c/rehearsal/rehearse.sh` builds a throwaway copy of live in the scratchpad: its own SQLite `.env`, debug off, a copy of the static folder, and a stand-in for nginx. It runs six steps; their logs are in the same folder:
  1. drift refusal
  2. automatic undo
  3. go-live
  4. a member saves interests and a portfolio entry through the new pages
  5. rollback refusal, then rollback with the member's work kept
  6. going live again
- One live content row: `tour-step.py` (dry run by default, `UNDO=1` to put it back). It points the members' welcome tour stop "Projects" at the new Projects link and replaces "Innovation is where…" with "Projects is where you find a team to join and answer short questions from project leads." It's the same edit Guide manager makes.

### Defaults that stand (John approved A and B without answering their questions)

Welcome pop-up off member Home (the tour stays in Help); illustrated project covers, no picture field; onboarding checklist on My profile; RSVP keeps Going / Maybe / Unable; the welcome page (`/dashboard/welcome/`) doesn't open by itself; today's sign-in page stays, with the line saying where a link goes.

### Known limits

- People lists everyone on one page, as the old page did. That's fine for 34 members; add paging past about 200.
- The checklist rows marked Partly need a person on real phones and inboxes (Gmail and WhatsApp links, keyboard over forms, a screen reader, 200% text) or are earlier features not re-tested here. Owners are named in the sheet.

## Live (2026-12-23)

- 22:03–22:05 GMT: `go-live.sh` ran on live (log `review/checkpoint-c/go-live-live.log`). Before starting, live matched `original/config` exactly. After the switch: the new sign-in line, health, public pages, member addresses, `css/member.3a76575dd7fa.css` and the live `check` all passed, and live equals `new/config`. The public address https://diginorth.net serves the new code. The service log shows only the normal worker restarts.
- Smoke test on the live database (`review/checkpoint-c/live-smoke.py`, log `live-smoke.log`). It opened 14 member pages as each of the 38 member workspaces. Each member ran in a transaction that was always rolled back, so nothing was saved and nothing was sent.
  - The 34 active members got 200 on every page, all in the member design, with 0 errors.
  - The other 4 are inactive memberships (closed accounts). The site sends them to sign-in or their application page, as before.
- 22:11 GMT, one live content row (`tour-step.py`, log `review/checkpoint-c/tour-step-live.log`): the members' welcome tour stop 4, "Projects", now points at `[data-tour=nav-projects]` and reads "Projects is where you find a team to join and answer short questions from project leads." All 7 member tour stops find their target on the new Home. Undo: `cd ../Diginorth && UNDO=1 DRY=0 venv/bin/python manage.py shell < ../Diginorth-member-design/tour-step.py`.
- Nothing else changed: no database schema, settings, member data, mail queue, timers or nginx. No email was sent by any of this.

## Inventory (all member flows)

reuse = works as is · restyle = same behaviour, new look · connect = existing data, newly wired to the design · missing = built here or still to build

| Flow | Route / view | Service | Template / CSS / JS | Tests | Label |
|---|---|---|---|---|---|
| Member shell | every member page | `engage/templatetags/member_shell.member_menu` | `member/sidebar, topbar, bottom, sheet` · `member.css` · `dashboard.js` (drawer) | `test_member_design` | restyle + missing (Saved page, Opportunities page) |
| Next step | `/dashboard/` `dashboard.views.dashboard` | `member_home.pick` | `member/parts/next_step.html` | `test_return`, `test_member_design` | connect |
| Activity | same | `member_home.activity` (notices, `live_questions`, `posts_for`, `Challenge`) | `parts/activity.html`, `activity_row.html` | `test_member_design`, `test_community` | connect |
| Projects for you | same; save via `recommend-choose` | `engage.recommend.recommend` and open openings | `parts/project_card.html` | `test_member_design`, `test_engage` | connect; project photos missing (no image field) |
| My progress | same; links to `work-draft?step=n` | `member_home.progress_card`, `engage.drafts` | `parts/progress.html` | `test_member_design` | connect |
| Coming up | same; RSVP via `operations:action meeting register/respond` | `member_home.meeting_card` / `coming_up` | `parts/meeting.html` | `test_return`, `test_member_design` | connect |
| Find a collaborator | `members` | `member_home.collaborators` (directory privacy) | `parts/collaborators.html` | `test_member_design` | connect |
| Notifications (05) | `operations:inbox`, `notifications-read-all`, `operations:notice` | `operations.views.inbox`, `needs_you()` | `member/pages/notifications.html` | `test_member_pages` | restyle |
| Help & support, Ctrl K | `guide-help` | `guide` | `guide/shell.html`, `guide.js` | `test_guide` | reuse |
| Sign-in (07) | `login` | `accounts.views.sign_in`, `member_links.destination_label` | `accounts/login.html` (one line added) | `test_member_pages` | reuse + connect |
| Goal and interests (08) | `member-welcome` (new) | `member_pages.welcome` → `Profile.interests` | `member/pages/welcome.html` | `test_member_pages` | missing → built |
| Project catalogue (09) | `open-projects` | `projects.catalogue`, `recommend` | `member/pages/projects.html`, `parts/project_tile.html` | `test_member_pages`, `test_engage` | restyle + connect |
| Project page, join, lead tools (10, 11) | `project-page` (new), `open-projects` POST | `projects.project_page`, `visible_project`, `act` | `member/pages/project.html`, `parts/project_manage.html` | `test_member_pages`, `test_engage` | missing → built on existing actions |
| Questions and changes (12–16) | `question`, `question-review` | `questions.question` | `member/pages/question.html`, `parts/answer_form.html`, `reply_note.html` | `test_return`, `test_engage` | restyle + connect |
| My work and Week 1 (17–26) | `operations:index work`, `work-draft`, `work-draft-preview`, `work-draft-ask`, `feedback-add` | `member_pages.work`, `engage.drafts` | `member/pages/work.html`, `draft.html`, `draft_preview.html`, `draft_ask.html`, parts | `test_engage`, `test_return` | restyle + connect |
| Community (27–30) | `community-feed`, `community-post`, `challenge`, `community-act` | `engage.community` | `member/pages/feed.html`, `post.html`, `challenge.html`, parts | `test_community` | restyle |
| Meetings and RSVP (31, 32) | `operations:index meetings`, `operations:detail meeting`, `operations:action meeting register/respond` | `member_pages.meetings` | `member/pages/meetings.html`, `parts/meeting_side.html`, `rsvp_dialog.html` | `test_member_pages` | restyle + connect |
| Programs (33) | `operations:index programs` | `member_pages.programs` (Enrollment, Phase) | `member/pages/programs.html` | `test_member_pages` | restyle + connect |
| People (34) | `members`, `member-card` | `community.directory`, `describe` | `member/pages/members.html`, `member.html` | `test_member_pages`, `test_community` | restyle |
| Portfolio (35–37) | `portfolio` | `portfolio.evidence_rows`, `next_points`, `act` | `member/pages/portfolio.html`, `parts/portfolio_entry.html`, `entry_fields.html` | `test_member_pages`, `test_engage` | restyle + connect |
| Settings (38) | `operations:account`, `notification-preferences` | `operations.views.member_settings`, `preference_rows` | `member/pages/settings.html` | `test_member_pages` | restyle + connect |

## Intentional differences from the reference (Checkpoint A)

1. The greeting follows the member's local time ("Good evening"). Screen 04's "Welcome back" isn't used.
2. Projects have no picture field, so cards use one of four illustrated covers. Real photos need an upload field (Checkpoint B, a schema change to justify).
3. Activity rows come from real events, so times and the people named vary. The activity heading has three honest states: Explore DigiNorth (first visit), Since your last visit (something new) and Recent activity (nothing new; the last two weeks).
4. Returned work reads "Changes requested · 3 of 3 drafted". The reference showed "3 of 3 sections drafted", but the brief asks to tell returned work apart.
5. A project card shows the team's first task (for example 30 min) when the member has already answered that team's question.
6. The welcome pop-up no longer opens over member Home, because the brief keeps tours out of the first position. The tour is still in Help.
7. Removed from member Home: onboarding checklist, totals, quick links, banner photo, My tasks list, Community panel, Suggested list, My program and the application-form card. Each is in a new panel or one click away (My work, Programs, My profile).
8. "My ideas" moved from the sidebar to the avatar menu. "Insights" isn't in member navigation; the page still works at its address.
9. Saved and Opportunities open Projects (where the saved and suggested projects are listed) until a Saved page is built at Checkpoint B.
10. The bell shows a dot only when there are unread notices.
11. Phones keep a 48 px tap target on "View all" and "Explore members", as the brief asks.

## Next

- Checkpoint B: John reviews `review/checkpoint-b/index.html` (also a private page, owner-only until shared: https://claude.ai/artifact/Bp56ADHGQFtZzaVSi8sPYt, slug 578ddd1a-e9c0-4ffb-9b00-0943b7f21b71) and staging, approves or lists changes, and answers three questions (the RSVP in-person/online split, whether the welcome page opens by itself, and the sign-in style).
- Checkpoint A (approved 2026-12-23): John reviewed `review/checkpoint-a/index.html` (also a private page, owner-only until shared: https://claude.ai/artifact/51RheQTAcXJXKaABgn2QXK, slug 2073c6eb-a0e2-4a49-83ba-249427e47872) and staging.
- Checkpoint C (done 2026-12-23; release page `review/checkpoint-c/index.html`, also a private page, owner-only until shared: https://claude.ai/artifact/Kr34dFQQPw4EUn7D6f9qPN, slug 989d3630-05fc-4ad7-a8ed-1a87506a2a91): 247 tests, acceptance sheet (18 Pass, 7 Partly), rehearsal, then go-live on John's word. Still open from the sheet: the device checks on real phones (DN-02, 04, 05, 15) and the earlier features not re-tested here (DN-16, 17, 23).
