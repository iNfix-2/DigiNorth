# Diginorth-ideaskip: the application's idea step can be skipped

**Status: LIVE since 2026-12-24 13:28 GMT (14:28 WAT).** John: "yes, put it live and email them". Backup in `backup-20261224-132716` (`latest-backup`). Undo: `./rollback.sh`.

After go-live, checked on live without keeping anything: [member]'s idea step shows the skip box, and [member]'s last step shows the PDF as optional. The public stylesheet is the new one, and there are no errors. Then one personal email each went to the 8 people below (kind `personal`, key `personal:ideaskip:<registration>`). The four at the idea step got "You can skip the idea step now"; the four at the last step got "Your DigiNorth application is ready to send". Each button opens their checklist. All 8 were delivered at 13:40 GMT, with copies in Sent. The script is `staging/ideaskip-emails-24dec.py`.

## Why

John, 24 Dec: "not really everyone has an idea when setting up it might be later, so there should be an option to skip the idea phase".

On live, choosing "Idea development" adds a required idea step (12 fields), and the last step then requires a PDF idea proposal. On 24 Dec, 8 of the 27 unsent applications were stopped by it:
- **At the idea step:** [member], [member], [member], [member] (registered 24 Dec).
- **At the last step, idea filled in but no PDF:** [member], [member], [member], [member]. Everyone stuck at the last step had chosen Idea development.

## What changes

| File | Change |
|---|---|
| `config/people/portal.py` | "Skip for now" on the idea step saves `{"later": True}` as the idea and moves on. The PDF proposal is optional, and isn't asked for when the idea was skipped. An application sent without an idea gets no idea record, and its history notes "No idea yet". Staff see "Not yet. They chose to share one when they're ready." in place of the idea, and the idea scoring questions are left out. |
| `config/people/intake.py` | The onboarding checklist shows "Your project idea (skipped for now)". |
| `config/templates/portal/apply.html` | The idea step's intro text, and the "No idea yet? … Skip for now" box at the top. After skipping, it says "You chose to share your idea later". |
| `config/static/css/portal.css` | The skip box style. |
| `config/test_idea_later.py` (new) | Four tests: skip and send without an idea or a PDF, including the staff view; an idea sent without a PDF; skip, then add the idea and a PDF; a file that isn't a PDF is still refused. |

There's no database change, no settings change and no data script. Nothing is emailed. Drafts people have already saved keep working, and anyone with an idea can still give it, with or without a PDF.

## Checks

- **Tests:** 254 OK (`review/test-suite.log`). `check`: no issues.
- **Screenshots from staging** (`review/after/shots/`, 1440 and 390 wide): the idea step with the skip box, the checklist after skipping, the review step (no PDF field, "Not yet" under Your idea), and the idea step after skipping.
- **Rehearsal** on a throwaway copy (`review/rehearsal/rehearse.sh`, `summary.log` and step logs). Every step passed:
  1. A changed live file: go-live refused and changed nothing.
  2. A check that failed after the switch: the old version came back by itself.
  3. Go-live worked.
  4. Two applicants at the idea step each skipped it. One stopped at review (no PDF asked); the other sent, and the application was saved without an idea.
  5. Rollback first refused because of a later change, then undid. It reopened the idea step for the applicant who hadn't sent, and the old code sent them back to it. The sent application stayed.
  6. A second go-live worked. No app errors.

## Undo

`./rollback.sh` puts the old code and styles list back. It also reopens the idea step for anyone who skipped it and hasn't sent yet, because the old code needs an idea before it can send.

Tonight's releases, newest first: this one, `../Diginorth-signin`, `../Diginorth-member-design`. Undo them in that order.

## Folder

| Path | What it is |
|---|---|
| `original/config/` | The live code at the start (equal to `Diginorth-signin/new/config`) |
| `new/` | The working copy (`manage.py`, `core/`, `config/`), with no `.env` |
| `env.sh`, `dev.sqlite3` | Staging settings (SQLite, DEBUG on, no email keys, port 8112) and the staging database |
| `staging/render_idea.py` | Renders the application pages from staging, with a throwaway applicant that is rolled back |
| `go-live.sh`, `rollback.sh`, `live-manage.py`, `added.txt`, `added-dirs.txt` | Release with checks and automatic undo; undo (with the reopen step); read-only checks with the live settings; the one file this release adds |
| `review/` | Screenshots, test log, rehearsal |
