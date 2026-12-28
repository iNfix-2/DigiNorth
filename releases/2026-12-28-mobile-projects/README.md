# Web parity for the phone app: stage 4, Projects (28 Dec)

The phone app's Projects now works like the website's. It has the same tabs and tiles, and the same quick Start a
project. Each project has its own page with a team space, and asking to join takes one tap. Save for later and
Not for me work as on the website, with the same words. This folder holds the server half. The app half is on
DNExpo branch `feature/projects-parity`, which the other device builds for the stores.

## What changes on diginorth.net

Code only. No database change, no styles, no switch is changed, nothing is emailed, and no member record is changed.

**For a new app build** (one that lists `project_start` and `team_space` in `X-DN-Supports`):

- **The website's catalogue.** `GET projects` takes `tab` (All projects, For you, My teams, Saved). It still returns
  `items` for older builds and adds the website's view of the page, from the same code as the website
  (`engage/projects.py project_cards`, `catalogue_rows`):
  - `tabs` with counts;
  - `tiles`: title, one-line blurb, role tags, minutes for the first task, saved or not, and why it's suggested;
  - `empty`: the website's words when a tab is empty;
  - `lead`: the projects this member leads, each with requests waiting and whether it's open to new members;
  - `waiting`: requests waiting in total;
  - `canStart`: whether the `project_start` switch is on (it is);
  - `roles`: the website's roles for Start a project.
- **Start a project** (`POST projects/start`) uses the website's form and rules (`engage/teams.py start`):
  - fields: a name, one or two sentences, the roles they'd like, who else they need, and a link;
  - the same limit on how many projects one member can start in a day;
  - the team space works at once for the member and anyone they invite;
  - the project shows in Projects for everyone only after the DigiNorth team's quick look, as on the website.
- **A project's own page** (`GET projects/{id}`), from the same code as the website (`project_view`). It has:
  - the member's state: lead, on the team, invited, asked, declined, full, not taking new members, or open;
  - the first task, or "Your contribution" if they've answered one;
  - the latest update;
  - the sentence about who leads it and who replies to newcomers;
  - Save, and why it's suggested;
  - for the team, the team space: to-dos, team updates, the team, members who could be invited and who is
    still to answer, and the links;
  - for those who decide, the requests waiting.
- **The team space's actions** go through the website's own code (`POST projects/{id}/team`, `teams.team_action`):
  - add, tick, untick or remove a to-do;
  - invite a member by name, with an optional note;
  - answer an invitation;
  - save the links.

  The app shows the website's own message for each ("Added to the team's list.", "Invitation sent. … can say yes or
  no from the project page."), and the website's reason when it refuses.
- **Save for later and Not for me** (`POST projects/{id}/save`, `projects/{id}/dismiss`), as the website's bookmark
  and suggestion buttons (`recommend.choose_for`).
**For every build, including those in the stores:**

- **Ask to join** now answers with the website's message, for example "You've already asked to join …".
- When the website would refuse a request (already on the team, the team is full), the app gets the website's
  reason instead of "This team is unavailable.".
- Otherwise builds in the stores keep the same project list and details as today. The new routes answer only to a
  build that sends `team_space` or `project_start`; an older build that asked would get a 404 asking it to update.

**No change in behaviour on the website:** its Projects page, project page, Start a project, team space and Save /
Not for me now run through functions shared with the app (`project_cards`, `catalogue_rows`, `project_view`,
`teams.start`, `teams.team_action`, `recommend.choose_for`).

**Not in this stage:** editing a project's name, description or opening from the app (the lead uses the website);
the project studio screens, which the app already has.

## Files

Changed: `engage/projects.py`, `engage/teams.py`, `engage/recommend.py`, `mobile/contract.py`, `mobile/studio.py`,
`mobile/openapi.json`.
Added: `mobile/project_pages.py`, `test_mobile_projects.py` (listed in `added.txt`).

## Putting it live and undoing it

- `go-live.sh` stops without changing anything if:
  - the live code changed since this was built;
  - the service is down;
  - the new code doesn't start with the live settings;
  - a database change is waiting.

  Then it backs up the live code and switches it. It checks the pages, including Start a project and a project
  page, and the phone API: a POST to `projects/1/save` with no sign-in, which the old code doesn't know and the new
  code answers by asking for a sign-in. If a check fails, it puts the old version back by itself.
- `rollback.sh` puts the backed-up code back and removes the two new files. It refuses if someone changed live
  after this went live.

  Projects, to-dos, invitations, join requests, saves and Not for me choices made from the new screens are ordinary
  records. The old code already reads them and shows them on the website. Notices already sent stay in people's
  Notifications.

## Results (28 Dec)

- **Server:**
  - full suite **516 tests OK** (1 skipped);
  - `test_mobile_projects`: 5 new tests;
  - the 139 website Projects tests pass after the move to shared functions;
  - `makemigrations --check` clean;
  - `mobile/openapi.json` regenerated, with 5 new paths (`projects/start`, `projects/{id}`, `projects/{id}/team`,
    `projects/{id}/save`, `projects/{id}/dismiss`) and the `tab` query field.
- **App** (DNExpo `feature/projects-parity`, built on `feature/community-parity`):
  - `tsc` clean, `eslint` clean, `npm test` 15/15;
  - jest **62 passed** (21 skipped: they need a lab server);
  - new `tests/projects.spec.tsx` with 11 tests;
  - two older tests now expect the one extra request a new build makes to ask an older server for the website's
    Projects.
- **Rehearsal** on a throwaway copy (MySQL 8.0.46 in memory, made-up data only; `review/rehearsal/summary.log`):
  - go-live refused on a changed live file, and on a waiting database change;
  - it put the old version back by itself when a check failed;
  - it went live, with the new Projects routes answering;
  - rollback refused after a later change, then undid, and the two new files were gone;
  - it went live again.
- **Not yet seen on a phone:** there's no Android emulator here. The other device's build is the first visual check.

## Live (28 Dec)

- `go-live.sh` ran on diginorth.net 19:13:05–19:13:25 UTC (20:13 WAT), exit 0; backup `backup-20261228-191314`, log
  `review/go-live-live.log`. Only the normal worker swap in the service log.
- Checked afterwards for four accounts (two who lead projects, two who don't) inside a rolled-back transaction:
  - every tab answers, with counts that match: My teams lists only the member's own teams, and an empty tab has the
    website's words;
  - each project page has its state, first task and team space, and requests waiting only for the people who
    decide.
- App: DNExpo commit 9c79605 on `feature/projects-parity` (after Stage 3's 61efd18). Not pushed: GitHub still
  refuses this server's DNExpo key, and HTTPS has no sign-in.
