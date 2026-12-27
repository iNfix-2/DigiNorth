# Find Shared links (Insights button and search) · live since 25 Dec 2026

**LIVE since 25 Dec 2026, 20:57 WAT (19:57 UTC).** John approved, and `go-live.sh` ran with every check passing
(`review/go-live-live.log` in the release package). Backup: `backup-20261225-195707/`; undo with `./rollback.sh`.
A read-only check on live afterwards (rolled back) found:
- the management Insights page has the Shared links button;
- the search offers "Shared links" and "Make a shared link";
- a member is offered neither.

(Before approval this section read: built in staging, not live.)


## What it adds

John asked for an easier way to reach Shared links.
- **Insights page:** a "Shared links" button between Engagement and Guidance.
- **Search (Ctrl K):** two entries.
  - "Shared links" opens the page.
  - "Make a shared link" opens it at the form, using the new `#new-link` anchor.
  - Typing whatsapp, group, invite, link or track finds them.
- Both show only for ecosystem management that isn't a development-only account. That's the same rule as the Shared links page itself, so nobody is offered a page they can't open.

No database change, no styles, no email, no member data. No link is touched.

## Files

Changed: `guide/palette.py`, `templates/operations/insights.html`, `templates/engage/share_links.html` (the anchor only).
Added: `test_find_links.py`.

## Checks run

- 4 new tests in `config/test_find_links.py`: the search for a manager, not for academy management, a member or a development-only account; the Insights button for a manager and not a member; the anchor.
- The 13 Shared links tests still pass. Full suite: 372 tests OK (1 skipped), in `review/full-tests.log`.
- `manage.py check`: no issues. `makemigrations --check`: no changes.
- Rehearsal in `review/rehearsal/summary.log`, on a throwaway copy of the live code and static folder with made-up data under gunicorn. The settings allow SQLite only with debug on, and this update has no database change. It covered:
  - drift refused;
  - a failed check undoing itself;
  - go-live with signed-in checks;
  - rollback refused after a later change, then undone, with the old pages back;
  - go-live again, with all checks passing.
  - No emails were queued.
  - In step 3, one member sign-in hit the copy's 30-second worker limit while the server was under heavy load (load average about 14). The same check passed in step 5.

## How it was put live

`./go-live.sh`. It refuses if live has changed since this copy was made. It backs up the code, copies the new code and reloads gunicorn. It waits until every old worker has been replaced and the site answers, then checks the pages. If any check fails it undoes itself.

## Undo

`./rollback.sh` puts the old code back. Shared links itself stays live. It refuses if live has changed since go-live, unless `FORCE=1`.
