# Shared links (tracked WhatsApp link) · live since 25 Dec 2026

**LIVE since 25 Dec 2026, 20:23 WAT (19:23 UTC).** John approved, and `go-live.sh` ran with every check passing
(`review/go-live-live.log` in the release package). Backup: `backup-20261225-192236/`; undo with `./rollback.sh`.

John also approved creating the first link. It was dry-run first, then saved at 19:24 UTC: "WhatsApp group" at
`https://diginorth.net/j/whatsapp/`, made by the management workspace. A WhatsApp-style preview request then got the page
(200) with the "Join DigiNorth" preview card and picture, set no cookie and recorded 0 visits. Nothing was emailed.

(Before approval this section read: built in staging, not live.)


## What it adds

- **A link staff can share**, such as `https://diginorth.net/j/whatsapp/`. Anyone who opens it sees a short DigiNorth welcome page with two buttons: "I'm new: apply to join" and "I already have an account: sign in". A member who is already signed in goes straight to their dashboard.
- **A report under Engagement → Shared links.** For each link it shows how many browsers opened it, how many existing members came back through it (with their visits and minutes since), who started registering, who applied, who was approved and joined, and how many only looked.
- Staff can make a new link (a label and a short address) and stop or restart counting for a link.

## Privacy

- Someone who only opens the link is stored as a random browser code with the times it was opened. There's no name, IP address or device detail.
- A name appears only when that browser signs in or starts registering within 7 days of opening the link.
- Link previews (WhatsApp's own fetch, Facebook, Telegram, bots) and staff or test accounts aren't counted.
- The cookie is HttpOnly, SameSite Lax and secure on the live site. It lasts 180 days.
- Nothing is emailed or posted. No one is told they were counted.

## Why the database changes

Two new tables, `engage_sharelink` and `engage_sharevisit` (migration `engage.0008_share_links`). They are additive and change no existing table. The existing `Visit.source` field couldn't be reused because Engagement and the Behavioural Intelligence measures treat any non-empty source as "came from an email", so reusing it would have skewed those figures.

## Files

Changed: `engage/apps.py`, `engage/models.py`, `engage/urls.py`, `people/intake.py` (one call after a registration is queued; it can't fail registration), `templates/layouts/base_auth.html` (an empty head block), `templates/engage/engagement.html` (the Shared links button).

Added: see `added.txt`.

## Checks run

- 13 new tests in `config/test_shares.py`. The full suite ran 368 tests: OK (1 skipped).
- `manage.py check`: no issues. `makemigrations --check`: no changes.
- Rehearsal on a throwaway MySQL 8.0.46 copy of live (pseudonymised): 38 PASS, 0 FAIL. It covered:
  - drift refused;
  - a failed check undoing itself;
  - go-live and rollback, and rollback with `UNDO_DATABASE=1`;
  - go-live from scratch.
  - Emails queued stayed at 279, so nothing was sent.
- Screenshots in `review/shots/`, wide and phone, using made-up staging data.

## How it was put live

1. `./go-live.sh`. It refuses if live has changed since this copy was made. It backs up, applies the migration, copies the code and reloads gunicorn. It then checks the pages and undoes itself if a check fails.
2. A separate step after approval: create the link "WhatsApp group" with address `whatsapp`, from Engagement → Shared links.
3. Only then post the WhatsApp message.

## Undo

`./rollback.sh` restores the code and keeps the two tables (harmless if unused). `UNDO_DATABASE=1 ./rollback.sh` also removes them. It refuses if live has changed since go-live, unless `FORCE=1`.
