# Diginorth-signin: sign-in pages as the approved design's centred card

**Status: LIVE since 2026-12-23 22:59 GMT (23:59 WAT).** On 2026-12-23 John chose "Restyle it, put it live" for the sign-in page. Backup in `backup-20261223-225902` (`latest-backup`). Undo: `./rollback.sh`.

**To undo both of tonight's updates:** run this package's `rollback.sh` first, then `../Diginorth-member-design/rollback.sh`. The member-design undo refuses while this package is live, because the live code is no longer its own.

## What changed

Every page built on `layouts/base_auth.html` now shows one centred white card with the DigiNorth mark at the top, on the design's pale blue background. That covers sign-in, forgot password, email me a sign-in link, setup link, activation, DigiMail, recovery, the member hub, no workspace, password change, appointment pages, the email stop page and the error pages. This follows Design_Reference screen 07. The members photo and the two-column layout are gone. Staff and members see the same pages.

Every way in stays: email and password, Show password, Keep me signed in, Forgot password, Sign in with DigiMail, Create account with DigiMail, Email me a sign-in link, Get a setup link and Apply to join. The design's demo parts were not brought over: the sample person, "Continue as Amina" and the project invitation line.

| File | Change |
|---|---|
| `config/templates/layouts/base_auth.html` | Card layout with `data-layout="card"`, the mark inside the card, no photo; stylesheet tag `?v=signin-card-20261223` |
| `config/templates/accounts/login.html` | DigiMail buttons are outlined (the design), not black; one "or" divider; the email link has the mail icon |
| `config/static/css/auth.css` | The card, colours, button styles and phone spacing |
| `config/test_invitations.py` | Expects the new stylesheet tag |
| `config/test_signin_card.py` (new) | Every signed-out page is the card, with DigiMail on and off; labels, names, alt text and one heading; every way in present; an email destination carried through password, DigiMail and the email link |

No database change, no settings change, no data script, nothing emailed. The mail queue, application mail and engagement timers were not touched.

## Checks

- Tests: 250 OK (`review/test-suite.log`). `check`: no issues.
- Screenshots before and after, at 1440 and 390 wide: `review/before/shots/`, `review/after/shots/`. The public site after go-live: `review/public/`.
- Rehearsal on a throwaway copy (`review/rehearsal/rehearse.sh`, logs and `summary.log`). It refused on drift and changed nothing. When a check failed after the switch, it put the old version back by itself. The go-live run, the rollback (after first refusing a later change) and a second go-live all worked. The new card was tested with password sign-in, plain and from an email link to Projects, and with a wrong password. No app errors.
- Live go-live (`review/go-live-live.log`): every check passed. Public https://diginorth.net/login/ returns 200 as the card with every option, `css/auth.5be2e221fd23.css` returns 200, and reset, link and setup return 200. The service log shows no errors.

## Folder

| Path | What it is |
|---|---|
| `original/config/` | The live code just before this update (equal to `Diginorth-member-design/new/config`) |
| `new/` | The working copy (`manage.py`, `core/`, `config/`), with no `.env` |
| `env.sh`, `dev.sqlite3` | Staging settings (SQLite, DEBUG on, no email keys, port 8111) and a copy of the member-design staging database |
| `staging/render_auth.py`, `staging/shoot_auth.sh` | Render the five signed-out pages from staging and screenshot them (`./staging/shoot_auth.sh after`) |
| `go-live.sh`, `rollback.sh`, `live-manage.py`, `added.txt`, `added-dirs.txt` | Release with checks and automatic undo; undo; read-only checks with the live settings; the one file this release adds |
| `backup-20261223-225902/`, `latest-backup` | Live code and styles list from just before go-live |
| `review/` | Screenshots, test log, rehearsal, go-live log |
