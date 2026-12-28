# Web parity for the phone app: stage 5, phone alerts asked for at the right moment (28 Dec)

On 28 Dec, 6 members used the phone app and none had alerts on. The only way to turn them on was a button in
Account settings, so a reply or an answer to a join request never reached anyone's phone.

A new app build now asks right after a moment that matters, and says what the alert is for:

- after a post: "Want an alert when someone replies?"
- after asking to join a team: "Want an alert when Ada answers?"

The phone's own prompt opens only after the member says yes. The question never shows on first open. A member who
says "Not now" is asked once more at most, at least three days later. Nobody is asked whose phone has said no for
good, or who turned alerts off in Account settings.

This folder holds the server half. The app half is on DNExpo branch `feature/push-ask`, built on
`feature/projects-parity`.

## What changes on diginorth.net

Code only. No database change, no styles, no switch is changed, nothing is emailed or pushed, and no member record
is changed.

- **`GET me` says which phones this server can send alerts to** (`alerts: {android, ios}`):
  - Android: yes when the Firebase setting points at a key file and the Firebase library is installed. Both are true
    on diginorth.net.
  - iPhone: yes only when the four Apple settings (`APNS_TEAM_ID`, `APNS_KEY_ID`, `APNS_KEY_FILE`, `APNS_TOPIC`) are
    set and the key file exists. **None is set today**, so the app doesn't offer alerts on iPhones. Account settings
    says "Phone alerts aren't ready for this kind of phone yet." rather than a button that does nothing.

  Builds in the stores ignore the new field.
- **`POST alerts/ask`** (moment `post` or `join`; answer `shown`, `yes`, `later`, `allowed`, `refused` or `failed`)
  counts the question and its answers as behaviour events (`alert_ask`). Each answer counts at most once a day for
  each member and moment. It is a measurement only: nothing a member sees depends on it.
- **Behavioural Intelligence → Communication** gets a **Phone alerts** section:
  - members signed in on a phone, and how many have alerts on now;
  - in the period: how many were asked, said yes or not now, and what the phone's own prompt said;
  - alerts sent to phones.

The promises match what is actually sent. Phones get alerts for replies (`community:comment:`) and for project and
team notices (`engage:`), which include the answer to a join request. They get none between 9pm and 7am. A project
lead's "someone asked to join" notice is **not** sent to phones today, so the app doesn't promise it.

## Files

Changed: `mobile/activity.py`, `mobile/api.py`, `mobile/contract.py`, `mobile/openapi.json`,
`behaviour/measures.py`, `templates/behaviour/index.html`.
Added: `test_mobile_alerts.py` (listed in `added.txt`).

## Putting it live and undoing it

- `go-live.sh` stops without changing anything if:
  - the live code changed since this was built;
  - the service is down;
  - the new code doesn't start with the live settings;
  - a database change is waiting.

  Then it backs up the live code and switches it. It checks the pages, including Behavioural Intelligence, and the
  phone API: a POST to `alerts/ask` with no sign-in, which the old code doesn't know and the new code answers by
  asking for a sign-in. If a check fails, it puts the old version back by itself.
- `rollback.sh` puts the backed-up code back and removes the new test file. It refuses if someone changed live after
  this went live. Counts already made stay as ordinary records, and phones that turned alerts on keep them.

## For alerts to reach phones

- **Android:** the store build must include the app's `google-services.json`, from the same Firebase project as the
  server's key (`GOOGLE_SERVICES_JSON` file variable for a cloud build, or the file in `expo/` for a local build).
  Without it, the app gets no alert address and the question ends in "Alerts couldn't be turned on on this phone",
  counted as `failed`.
- **iPhone:** needs an Apple push key from the Apple developer account, and the four settings on the server, with
  `APNS_SANDBOX=0` for App Store and TestFlight builds. Once they are set, `me.alerts.ios` turns true by itself and
  the question starts showing on iPhones. No new app build is needed.

## Results (28 Dec)

- **Server:**
  - full suite **519 tests OK** (1 skipped);
  - `test_mobile_alerts`: 3 new tests;
  - `makemigrations --check` clean;
  - `mobile/openapi.json` regenerated, with the `alerts/ask` path and the longer description of `me`.
- **App** (DNExpo `feature/push-ask`):
  - `tsc` clean, `eslint` clean, `npm test` 15/15;
  - jest **71 passed** (21 skipped: they need a lab server);
  - new `tests/alerts.spec.tsx` with 9 tests: when it asks, its words, yes / not now / the phone says no, and the
    cases where it stays quiet;
  - the Community and Projects tests check that a post and Ask to join trigger it.
- **Rehearsal** on a throwaway copy (MySQL 8.0.46 in memory, made-up data only; `review/rehearsal/summary.log`):
  - go-live refused on a changed live file, and on a waiting database change;
  - it put the old version back by itself when a check failed;
  - it went live, with the new alerts route answering;
  - rollback refused after a later change, then undid, and the new file was gone;
  - it went live again.

  The script's final "exit 1" is its last search for failures finding none.
- **Not yet seen on a phone:** the phone's own prompt and a real alert can only be checked on a device with a store
  build.

## Live (28 Dec)

- `go-live.sh` ran on diginorth.net 20:16:54–20:19:17 UTC (21:17 WAT), exit 0; backup `backup-20261228-201701`, log
  `review/go-live-live.log`.
- The switch took about 2 minutes, against 20 seconds for stage 4. From 20:16:31 UTC, before it started, the site's
  workers timed out five times waiting for the database (one `/dashboard/` request failed), while other projects on
  the shared server were busy. It recovered by itself and answered normally afterwards (`/healthz/` in 0.02 s).
  Earlier timeouts in the service log: 24 Dec (1), 25 Dec (1), 26 Dec (5). Not caused by this update; to look into.
- Checked afterwards inside a rolled-back transaction:
  - `me.alerts` is `{"android": true, "ios": false}`;
  - the Phone alerts figures for the last 7 days: 7 members signed in on a phone, 0 with alerts on, nobody asked yet
    (no build has the question yet).
- App: DNExpo commit 4d2d5ad on `feature/push-ask` (after 9c79605). Not pushed: GitHub still refuses this server's
  DNExpo key.
