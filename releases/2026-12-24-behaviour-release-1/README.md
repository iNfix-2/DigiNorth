# DigiNorth Release 1: a first contribution that someone answers

Built and tested in this isolated package on 24 December 2026. **Not live.** Nothing here has touched the live site, its
database, its emails or its timers. Putting it live needs John's approval.

Live today is the idea-skip release (`../Diginorth-ideaskip`). This package was copied from it, and `original/config`
still matches the live code exactly (checked again before the rehearsal).

## What changes

Each change has its own switch under **Insights → Engagement → Behaviour → Switches**. A switch changes the site on the
next page anyone opens, with no deploy, and each change is written to the audit log.

| Switch | Default | What members or staff see |
|---|---|---|
| `first_share` | on | A member who hasn't started Week 1 sees two short fields on Home ("Who faces it?", "Why does it matter to them?") and chooses who sees them: **Share it in Community** or **Keep it private for now**. Neither choice is selected in advance. Either way the answers become part 1 of their Week 1 draft. The card never overwrites words already in the draft, never changes a deadline, and saves once only, so a double tap can't post twice. A private first step can be shared later from Home. |
| `guide_once` | on | The About this page pop-up opens by itself the first time a person reaches a page, then never again unless they press About. This applies to every role. Its "Don't show again" button is replaced by a note that it opens once. |
| `tour_short` | on | The members' welcome tour has three stops (next step, Community, Help) instead of seven. One of the seven pointed at a menu item members don't have. |
| `menu_lite` | on | The member menu has six main items. Programs becomes **My program** under Personal, and Opportunities leaves the phone's More sheet (it is the For you tab inside Projects). Every page is still reachable. |
| `app_settled` | on | Approved, active members whose application form was never sent see "You're already a DigiNorth member. You don't need to finish or send this form." Their answers stay; nothing is closed or sent. After an approval sign-in they land in their workspace, not on the next form section. Approval emails written from now on say the form is optional. |
| `reply_queue` | on | Staff only: **First replies**. It lists members' posts with no reply from anyone else, oldest first, with how long each has waited and who should answer. The backup is added after 12 hours and a post is overdue after 24. There is a rota of primary and backup responders by weekday and cohort, time away, handing a post to someone, and response-time figures. Nothing replies for anyone. |
| `reply_notify` | **off** | A notice under the bell for the responder on duty, and for the backup after 12 hours. These notices also go out as alert emails. Leave it off until responders have agreed. |
| `reply_promise` | **off** | Members see "Someone usually replies within a day." when they post. The switch refuses to turn on until each of the next 14 days has an agreed primary and backup. |

There is also a new management-only section, **Behaviour**, with these tabs:

- **Overview:** what needs attention, with the evidence, who it affects, what to look into and what to do; the population definitions; the funnel.
- **Release 1:** the measures that decide whether this release worked.
- **Community:** staff-to-member and member-to-member help.
- **Emails:** sent, delivered, failed and clicked.
- **Friction:** short sessions, the tour, pop-ups and untouched drafts.
- **Journeys:** members who contributed compared with members who haven't yet, plus coming back by the week of the first visit.
- **Research register:** add and edit entries.
- **Reports:** the daily and weekly reports.
- **Switches.**

It shows aggregates only. Named people appear only on the existing Follow-ups and First replies pages, which management already sees.

The engagement job (already running every few minutes) now also does the following. No timer is changed.

- It writes a daily report after 7 am and a weekly one on Mondays.
- It raises in-app alerts for management, at most once per problem: 5 or more failed emails in 24 hours, or a member's first post unanswered for a day. These notices never become emails.
- If `reply_notify` is on, it sends the reply-queue notices.
- It deletes behaviour events and reports older than 400 days.

Visits now record phone, tablet or computer. The browser's description is read and thrown away; it is never stored.

## Why the database changes

The release has two migrations. Each only adds tables, plus one column:

- `engage.0007_release1`:
  - `FirstStep` (one row per member, which is what stops duplicate posts);
  - `Responder` and `ResponderAway` (the rota);
  - `ReplyAssignment` (a post handed to someone by hand);
  - `Visit.device`, which has a database default so the old code can still record visits after an undo.
- `behaviour.0001_initial`:
  - `Event`: moments nothing else records, such as a member seeing the card or reading the replies to their post;
  - `Finding`: the research register;
  - `Report`: the daily and weekly reports.

No existing row is changed by either migration.

## Test results

- **Full suite:** 284 tests, all passing (`review/test-suite.log`).
- **`config/test_release1.py`** (30 tests) covers each change with its switch on and off. It also covers:
  - who can see what;
  - duplicate and overwrite protection;
  - the reply queue's escalation and away handling;
  - the promise refusal;
  - the report job (once a day, nothing before 7 am, alerts in-app only);
  - the register seed, which is report-only until `--apply` and never edits an entry.
- **Three older tests** asserted the behaviour before Release 1. Each now turns its switch off first, so the switch-off path stays tested:
  - `test_member_design` (the menu);
  - `test_news` ("Don't show again");
  - `test_return` (Home's first action).

Passing tests do not make the release a success. The measures below decide that.

## Rehearsal

`review/rehearsal/rehearse.sh` rehearses the release on a throwaway copy of live in the scratchpad: live code, live static folder, a SQLite snapshot of staging taken back to before Release 1, no email keys. Results are in `review/rehearsal/summary.log`:

1. **Drift:** a changed live file makes go-live refuse and change nothing.
2. **Undo:** a failed check puts the old version back by itself.
3. **Go-live:** runs and adds the tables.
4. **Apply:** a member sees the card, shares twice and gets one post. A phone visit is recorded. Management opens Behaviour and First replies. The reply promise is refused without cover. The register seed and a daily report run, and the report's notices are in-app only.
5. **Rollback:**
   - it refuses after a later live change;
   - otherwise it undoes the code and keeps the tables;
   - the old code then serves Home without the card, keeps the member's shared post in Community, and still records visits with the new column in place.
6. **Go-live again:** with the tables already there, it adds nothing.
7. **`UNDO_DATABASE=1`:** removes the tables and the column. Members' posts and drafts stay.
8. **Go-live from scratch** once more.

**A fault the rehearsal found in the release tooling, now fixed.** `live-manage.py` runs the new code with the live
site's `.env`. It used to let a value already set in the calling shell win over the `.env`. One rehearsal was started
from a shell that still had the staging settings, so its database steps ran on the staging database rather than the
copy. The live database was never involved, because both paths were SQLite files. On the real site this would have been
avoided only by the `env -u …` list in the go-live command. `live-manage.py` now:

- clears every setting the site reads from the calling shell;
- takes them from the `.env` alone, as the service does;
- refuses to run if there is no `.env`.

The final rehearsal was run on purpose from a shell with the staging settings still set. The rehearsal also now prints
the copy's database before step 1.

## Putting it live (after approval)

```
cd /home/digihosting/Documents/Apzs/Diginorth-release1
env -u DJANGO_DEBUG -u DIGINORTH_DATABASE_BACKEND -u DIGINORTH_SQLITE_PATH -u RESEND_API_KEY -u PUBLIC_BASE_URL \
    -u STATIC_ROOT -u LIVE -u STATIC -u SITE -u PYTHON -u SERVER_PID_FILE ./go-live.sh
```

What `go-live.sh` does:

1. **Checks before changing anything.** It stops if any of these fails:
   - the live code still matches `original/config`;
   - the service is running;
   - the new code starts with the live settings;
   - the database is waiting for exactly these two migrations, or already has them.
2. **Backs up** the code and the styles list.
3. **Adds** the styles.
4. **Migrates** the database.
5. **Switches the code** and restarts gracefully.
6. **Checks the live site.** If any check fails, it undoes everything by itself.

It sends nothing and changes no member record.

Separate steps, each needing its own approval:

- **Research register entries** (writes only to the new register table):
  `cd /home/digihosting/Documents/Apzs/Diginorth && venv/bin/python manage.py seed_research_register` shows what it would add, and `--apply` writes it.
- **The proposed rota** (`staging/propose-rota.py`; plan in `review/proposed-rota.txt`). With `DRY=0` it adds six rows as *Proposed, not asked yet*. Proposed rows cover no day, notify nobody and keep the promise impossible.

## Undo

- `./rollback.sh` puts back the code and keeps the new tables. The old code works with them, and members' posts and Week 1 drafts are never removed.
- `UNDO_DATABASE=1 ./rollback.sh` also removes the tables and the column. This deletes the rota, the register, the reports and the events.
- To turn off one change without an undo, use its switch.

**Caveat while the tables are kept after an undo:** deleting a post or an account that a new row points at would be refused by the database. Run `UNDO_DATABASE=1` first if that is ever needed.

## Reviews after going live

The checkpoints are at 24 hours, 72 hours, 7 days and 14 days. **Behaviour → Release 1** shows each window's figures once it has passed. The success criteria are in register entry REL-1:

- at least a third of the members shown the card save a first step;
- first posts are replied to within 24 hours in at least 8 of 10 cases;
- fewer than 0.2 automatic pop-ups per session;
- no rise in sign-in problems.

The holiday (24 Dec to 3 Jan) is reported as absence, never as failure. Return within 7 days is counted only for members observed for 7 days.

## Measurement rules (`config/behaviour/populations.py`, `measures.py`)

- **Members** means real members: an active member workspace and an active membership, not staff, not test accounts (`@m.digi02.org` or practice identities).
- **The counts reconciled** (live, read-only, 24 Dec 16:30 WAT):
  - 40 active member workspaces;
  - 37 after the 3 test accounts;
  - 35 after the 2 closed memberships (one is John's old account);
  - **34 real members** after John's own member view, which counts as staff;
  - all 34 are enrolled in a cohort.
  - The behavioural review doc said 36 at first because it counted the 2 closed memberships. It now says 34.
- **There is no baseline before 21 Dec 2026 21:38**, when visit tracking began. Periods that start earlier are marked partial.
- **Signals are kept apart:**
  - time counts only while the page is in front and was used in the last minute;
  - delivered is not read; a click is the only sign of reading;
  - a private draft is not a visible contribution.
- **Small groups:** below 5 people no percentage is shown. Comparisons between groups are associations, not causes.

## The application investigation

The read-only investigation is saved in `review/applications-investigation.txt`. It names people, so it is for authorised staff only. Of the 27 unsent application forms:

| Group | Count | What it means |
|---|---|---|
| Not approved yet | 3 | The form is how they are reviewed (intakes 50, 51, 52). |
| Approved, no member account | 8 | They need account setup, not a form. None has signed in. 7 were approved on 17 Dec, 1 on 21 Dec. |
| Approved, account closed | 1 | John's old account. |
| Approved, active, enrolled | 15 | Membership doesn't depend on the form. |

Six of the eight people sent the idea-skip email on 24 Dec were already members. This is recorded as a lesson in register entry RR-003. Release 1 marks the form optional only for the 15 active members. It sends no reminders and closes nothing.

## What runs by itself, what needs a session, what needs a person

| | |
|---|---|
| **Automated** (once live) | Daily and weekly reports; management alerts in-app; the reply queue and its escalation; the coverage check; removing old events. |
| **Needs a development session** | Reading the 24 h, 72 h, 7 day and 14 day reviews into the register; new analysis; changes to measures. |
| **Needs a person** | Replying to members (nothing ever replies for anyone); asking people to join the rota and marking them Agreed; deciding on the 8 approved people with no account; turning on `reply_notify` and `reply_promise`. |

## Phase 0: proposed responsibilities (for John to decide; nobody has been asked)

1. **Reply owner (daily):** answers or hands on every post in First replies; marks people away.
2. **Rota keeper (weekly):** asks the proposed responders, marks Agreed, keeps 14 days covered.
3. **Release reviewer (at 24 h, 72 h, 7 days and 14 days):** reads Behaviour → Release 1 and records results in REL-1.
4. **Member follow-up (weekly, after the holiday):** works the Follow-ups queues; decides on account setup for the 8.
5. **Register owner (weekly):** keeps each register entry's status, results and next action current.

John is the only staff account today, so all five are his until others agree. The proposed backups are the five members who lead projects.

## Decisions for John

1. Approve putting Release 1 live (`go-live.sh`).
2. Approve adding the register entries (`seed_research_register --apply`).
3. Approve adding the proposed rota as *Proposed*, then ask each person yourself.
4. Decide who besides you may answer posts, and whether to create staff or coordinator accounts.
5. Decide whether the 8 approved people with no account get a new setup link. Nothing is sent automatically.
6. Later: turn on `reply_notify` once responders agree, and `reply_promise` once the 14 days are covered.
