# Web parity for the phone app: stages 1 and 2 (28 Dec)

The phone app can now draw the website's Home, and its bottom tabs match the website's phone bar. This folder holds the
server half. The app half is on DNExpo branch `feature/web-parity`, which the other device builds for the stores.

## What changes on diginorth.net

Code only. No database change, no styles, no switch is changed, nothing is emailed, and no member record is changed.

- **The app says what it can draw.** A new build sends a header, `X-DN-Supports: home_blocks,first_win,say_hello`.
  The server turns on the website's newer ways only for a build that lists them. Builds already in Google Play and the
  App Store send nothing, so they get exactly what they get today.
- **Home is the website's Home.** For a build that lists `home_blocks`, `GET home` also returns `blocks`: the next
  step, Waiting on, About you, Learn, recent activity, My progress with Your first steps, Coming up, Projects for you
  and people. They come in the order a phone shows them, built by the same code as the website's Home
  (`mobile/home.py` wraps `dashboard.member_home.home`). Each website link is turned into an app route.
- **Four new things a member can do from Home in the app**, with the same rules as the website:
  - `home/about` saves an About you answer, or Skip;
  - `home/first` saves the one-sentence first step, privately; `do=skip` is Not now, `do=keep` is Keep it private,
    `do=share` is Share part 1 in Community;
  - `home/hello` posts the hello in the member's own words (with `first_step=1`, it shares their private first step);
  - `home/hello-skip` is Not now on the hello.
- **`GET me`** also returns `supports` (what this server understood) and `features` (the switches this build may
  draw). A new build talking to an older server gets neither, so it keeps the earlier screens.
- **Website fix.** "Share part 1 in Community" refused a first step saved with the one-sentence card, because it
  still asked for a second answer. It now shares the sentence. Nobody had hit it: no first step was saved between
  the plan going live (16:12 UTC) and this package being built.
- **No change in behaviour:** About you on the website now saves through the same function as the app.

## Files

Changed: `behaviour/features.py`, `dashboard/member_pages.py`, `engage/first_step.py`, `mobile/api.py`,
`mobile/contract.py`, `mobile/member.py`, `mobile/openapi.json`. Added: `mobile/home.py`, `test_mobile_parity.py`
(listed in `added.txt`).

## Putting it live and undoing it

- `go-live.sh` stops without changing anything if the live code changed since this was built, the service is down,
  the new code doesn't start with the live settings, or a database change is waiting. Then it backs up the live
  code, switches it, and checks the pages and the phone API (a POST with no sign-in: the old code doesn't know the
  route, the new code asks for a sign-in). If a check fails, it puts the old version back by itself.
- `rollback.sh` puts the backed-up code back and removes the two new files. It refuses if someone changed live
  after this went live. Answers saved from the new app screens are ordinary records that the old code already reads.

## Results (28 Dec)

- Server: full suite **501 tests OK** (1 skipped); `test_mobile_parity` 10 new tests; `makemigrations --check` clean;
  `mobile/openapi.json` regenerated: 4 new paths and the `X-DN-Supports` header, nothing else changed.
- App (DNExpo `feature/web-parity`): `tsc` clean, `eslint` clean, `npm test` 15/15, jest 45 passed (21 skipped: they
  need a lab server). New `tests/home.spec.tsx`; one test updated for the new tab order.
- Rehearsal on a throwaway copy (`review/rehearsal/summary.log`): refuses on drift and on a waiting database change,
  undoes itself when a check fails, goes live, rollback refuses after a later change then undoes, goes live again.
- Not yet seen on a phone: there's no Android emulator here. The other device's build is the first visual check.

## Live (28 Dec)

- `go-live.sh` ran on diginorth.net 17:42:46–17:43:03 UTC, exit 0; backup `backup-20261228-174254`, log
  `review/go-live-live.log`. Only the normal worker swap in the service log.
- Checked afterwards for three members inside a rolled-back transaction: an old build gets the same
  Home as before (no blocks); a new build gets `supports` and the website's cards in phone order.
- App: DNExpo commit 3e32d66 on `feature/web-parity`. Not pushed yet: this server has no GitHub sign-in for DNExpo.
