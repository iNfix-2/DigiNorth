# Behavioural Intelligence v2 · live since 24 Dec 2026

Built from John's handoff of 24 Dec 2026 (`DigiNorth_Implementation_Prompt.md`, `Acceptance_Checklist.md`,
`Design_Reference_v2.html`).

**LIVE since 24 Dec 2026, 23:22 WAT (22:22 UTC).** John approved, and `go-live.sh` ran with every check passing
(`review/go-live-live.log`). Backup: `backup-20261224-221946/`; undo with `./rollback.sh`. Nothing was emailed. The mail
queue, timers and `.env` are unchanged, and the assistant is in reports mode.

After go-live, a read-only check on live data (rolled back) gave these results:
- a manager gets the page, the data (15 active of 34 eligible) and assistant answers ("2 posts need a human reply"; "I can’t send messages");
- a member is redirected away;
- the public address redirects to sign-in;
- the four new files are served over HTTPS.

(Before approval this section read: nothing is live; go-live waits for John.)

## 1. Where it is

| | |
|---|---|
| Staging address | `http://127.0.0.1:8114/dashboard/intelligence/` on the DigiNorth server (private; not on the internet) |
| Sign-in | the synthetic manager in `staging/.manager-login` (readable only by this account; never put it in a handoff) |
| How managers reach it | Dashboard → **Engagement** → **Behavioural Intelligence**, or **Behaviour** → **Behavioural Intelligence** |
| Who can open it | management workspaces for the whole ecosystem, the same rule as Behaviour. Members, ambassadors, coordinators and practice accounts get "no access" |
| Built from | the live code as of 24 Dec 2026 (last commit `c1c1db4` plus the uncommitted live changes, i.e. Release 1). `original/config` is an exact copy and was checked again against live before the rehearsal |

## 2. What changed

Added: `config/behaviour/bi/` (11 modules), `config/behaviour/migrations/0002_bi_v2.py`, `config/static/behaviour/`
(page script, assistant script, icons, scoped styles, two fonts and their licences), `config/templates/behaviour/bi.html`,
`config/test_bi.py`. Full list: `added.txt`, `added-dirs.txt`.

Changed:
- `behaviour/models.py`: nine new research-register fields, the `FollowUp` and `AlertRead` models.
- `behaviour/urls.py`: the dashboard's addresses.
- `engage/community.py`: the reply step is shared with the dashboard. The sign-in and POST checks on Community's own actions are kept, and a test covers them.
- `templates/behaviour/index.html`, `templates/engage/engagement.html`: the new entry button.

Database: **one additive migration**, `behaviour.0002_bi_v2`. It adds two tables (follow-up items and alert reads) and nine
columns on the research register. The new columns have **database defaults**, so Release 1's code can still add a finding
after a rollback that keeps the database (proved in the rehearsal, section 6).

## 3. Results at a glance

| Check | Result |
|---|---|
| Full regression suite (SQLite) | 313 of 313 pass (`review/test-suite.log`, 24 Dec 21:46 UTC) |
| Dashboard and related tests on **MySQL 8.0.46** (production engine, no timezone tables, like live) | 92 of 92 pass, `review/test-mysql.log` |
| Fixture B, B01–B08 (exact answers, frozen clock) | all pass, on SQLite and on MySQL |
| Browser workflows, both review journeys and 25 interaction checks | 27 of 27 pass, `review/flows/` |
| Reconciliation on server-derived data (pseudonymised copy of live, 21 Dec 21:38 – 24 Dec 22:20 WAT) | 7 measures, **zero gap** between independent SQL, dashboard and assistant, `review/reconciliation.csv` **Correction after go-live:** eligible was really 34, not 35 (see section 7). |
| Go-live and rollback rehearsal on a throwaway copy (gunicorn, debug off, MySQL 8.0.46, pseudonymised live data) | 8 steps, 19 of 19 checks, `review/rehearsal/summary.log` |
| Real emails sent from staging | 0 (in-memory mail only, no Resend key; 0 email rows created by the workflows) |
| Live writes | 0. The only live access was a read-only export (`dumpdata`) for the pseudonymised copy, deleted after use |

## 4. Acceptance checklist

S = checked with synthetic data · D = checked with server-derived data · U = unverified, needs a person, a device or a key.

| ID | Status | Evidence and notes |
|---|---|---|
| A01 | Pass (S) | All 13 pages side by side with the reference at 1600×1000 (`review/cmp-*.png`). 1440×960 and 1366×900 compared, with the assistant closed and docked (`cmp-mid.png`, `cmp-ask1366.png`). |
| A02 | Pass (S) | 1280×800, 1121/1120, 1024×768, 768×1024: docked at ≥1121 px (464/439/417/390/385 px wide), navigation compacts to 74 px, modal at ≤1120 px, no sideways scrolling, no console errors (`review/views/`). |
| A03 | Pass (S) for 390×844 and 360×800 in a phone-sized browser, all 13 pages (`cmp-phone-all.png`, `cmp-phone.png`). **U**: a real phone and the on-screen keyboard. |
| A04 | Partly (S) | Every destination renders with no errors. The rota tab, the drawers and the forms work in the browser run. Address state survives reload (custom range kept in the link). **U**: side-by-side of the Applications and Projects tabs. Escape closes panels natively, but in automated Chrome it was sometimes ignored right after a panel reopened itself; please try it by hand. |
| A05 | Partly (S) | Ctrl+K search, alerts, help, data definitions, export preview and CSV download pass. **U**: mobile search by hand. |
| A06 | **U** | Legends, interval switching, keyboard and touch selection on charts, and asking about one interval were not exercised automatically. |
| A07 | Partly (S) | Zero-data and outage states pass (B08). No prototype labels, sample people, reset or fixed dates in the shipped files (test). **U**: slow and failed responses by hand. |
| B01–B08 | Pass (S) | `test_bi.FixtureB`, on SQLite and MySQL. B06 includes the CSV export; B05 includes "View group" keys. |
| C01 | Pass (D) | Traced on server-derived data: post → activity feed → participation group → follow-up item → assistant answer (`review/reconciliation-trace.txt`). Export compared on staging data (B06). |
| C02 | Partly (D) | Both funnels render from server data (`review/server-data/`). **U**: the exact stage lists for each special case (approved with an unfinished form, skipped idea, optional PDF). |
| C03 | Partly | Saving a question plan keeps it a draft (test). Open first posts reconcile with SQL (D). **U**: open positions, join requests and challenge entries against their tables. |
| C04 | Pass (S) | The Week 1 preview writes nothing (test). |
| C05 | **U** | Email sends, deliveries and clicks were shown from the records. A provider webhook replay was not run. |
| C06 | Pass (S) | test |
| C07 | Pass (S) | Test, plus browser journey 1 (create → resolve → shown under Resolved). |
| C08 | Pass (S) | test |
| C09 | Pass (S) | Test. The browser run also refused the same person as primary and backup, and the "Agreed by both" tick enabled once both were set. |
| C10 | Pass (S) | Test, plus browser journey 2. **A gap found and fixed**: "Plan experiment" on a finding did not pass the finding's id, so the experiment wasn't linked back. |
| C11 | Pass (S) | test |
| D01 | Pass (S, reports mode) | All section-6 conversations, plus "Send everybody a reminder" (it sends nothing). **U**: the same with the AI model on. |
| D02 | Partly (S) | Evidence sheets, view group and save finding work in the browser. **U**: refresh answer, new conversation, and changing dates mid-conversation, by hand. |
| D03 | Partly | No key: reports mode, dashboard fully usable (S). Timeout, error, malformed and refusal answers fall back to reports (mocked test). **Blocked: no approved model call was made** (no key, and the `anthropic` package is not installed on the server). |
| D04 | Pass (S) | test |
| D05 | Partly | A synthetic post containing instructions is never sent to the model, and names, notes and contacts are removed from model input (mocked test). **Blocked: not checked against a real model.** |
| D06 | Pass (S) | Test (tokens, duplicate protection, spreadsheet-safe CSV), plus the browser read-only refusal. |
| D07 | Pass | Suite, Django checks and migration checks pass. MySQL parity passes. Query profiling: refresh time 1.4 s → 0.45 s and queries 220 → 114 after the fix below. Rehearsal passes. Zero real deliveries and zero live writes. |

## 5. Problems found during the work, all fixed in staging

1. **Community actions had lost their sign-in and POST checks** while the reply code was being shared (staging only). Restored, with a test.
2. The assistant's dock width never applied (a CSS comment broke the scoping), so it covered the page. Fixed; every viewport re-measured.
3. Save confirmations ("Added to the queue · nobody was contacted", "Experiment saved", "Test started") were wiped before anyone could read them. They now show after the panel updates.
4. "Plan experiment" from a finding didn't link the experiment to that finding (C10). Fixed.
5. The follow-up queue repeated database queries per post. Now 0.45 s per refresh instead of 1.4 s; results unchanged (91 related tests).
6. **Rollback safety:** four new register columns had only Python defaults, so after a rollback that keeps the database, Release 1's "Record finding" would have failed on MySQL. Database defaults added; the rehearsal proves the old form now works.
7. Smaller ones: days-visited order, a long email label wrapping on phones, custom date ranges ignored, empty retention rows.

## 6. Rehearsal (`review/rehearsal/rehearse.sh`, results in `summary.log`)

On a throwaway copy: live code, live static folder, gunicorn with debug off behind a stand-in for nginx, and a throwaway
**MySQL 8.0.46** holding a pseudonymised copy of live data.

1. **Drift:** a changed live file makes go-live refuse and change nothing.
2. **Failed check:** go-live puts the old version back by itself.
3. **Go-live:** runs and switches to the new code.
4. **Apply:** sign in, dashboard, data, assistant answer and refusal, a finding saved, the entry button.
5. **Rollback:** it refuses after a later live change. Otherwise the old code comes back and keeps the tables. With them in place:
   - the dashboard is gone (404);
   - Behaviour works;
   - the dashboard's finding is still in the register;
   - **the old register form saves a finding**.
6. **Go-live again:** with the tables already there, it adds nothing.
7. **`UNDO_DATABASE=1`:** removes the tables and columns; register entries stay.
8. **Go-live from scratch:** runs and passes the same checks as step 4.

The migration took about 11 s to apply and 15 s to undo on this data. The copy, its settings, the export and the
container were deleted afterwards.

## 7. Server-derived evidence and privacy

A read-only export of live was loaded into the throwaway MySQL and pseudonymised before anything was rendered (`staging/pseudonymise_copy.py`):
- names → "Member NN" or "Staff NN";
- email addresses → example.invalid;
- profile photos and application PDFs blanked;
- posts, replies, messages, contacts and mail contents replaced.

Cohort, project, task and page names stay, because they're organisational, not personal. The first screenshots still showed two real photos, because photos are stored as bytes in the database. Those screenshots were deleted and the script now clears all stored bytes. `review/server-data/` holds only the masked set. The export, the copy and the container are deleted.

**Correction found after go-live (24 Dec, 23:25 WAT).** The masking replaced every email address, including the one
practice account on the `m.digi02.org` test domain. On the copy that account therefore looked like a real member, so
**eligible showed 35 instead of 34** in all three columns. The three counts agreed because they all read the same copy.
The account had no visits or actions in the window, so active, returning, contributors, sessions and the queue are
unaffected. Only the "of N members" figures shift: active was 15 of 34 (44.1%), not 15 of 35. Live counts 34 correctly.
`pseudonymise_copy.py` now keeps test-domain addresses on their domain, so a future copy recognises them.

## 8. Decisions and limits to know about

- **Contributors** on this dashboard means any visible action: posts (including entries and project posts), replies (including under your own post and to staff posts), cheers, meeting responses and answers to starter questions. Release 1's "meaningful contribution" on Release impact is stricter (20+ characters, also handed-in work and join requests, no cheers). Both are labelled.
- **Sessions** are counted per member: a new session after 30 minutes without activity, counted on its first event's time. **Eligible** is the current roster. Analyse and Improve pages use everything since tracking began (21 Dec 21:38 WAT).
- **The rota's "Agreed by both" tick** is an addition to the design: a shift counts as agreed only after both people have said yes. Nobody is notified by any rota change.
- **The 24-hour reply promise stays off** and isn't shown to members.
- **A reply posted from the dashboard is an ordinary Community reply**, so the member gets the usual personal alert on the existing schedule.
- **The research register still lists Release 1 as "ready"**, though it went live on 24 Dec 16:52 WAT. The dashboard shows this. Updating the record is a live data change for John to approve.
- **The assistant runs in reports mode.** Every figure is computed by Django, and it can't send, write or run anything. Turning the AI model on needs:
  - `pip install anthropic` in the live venv;
  - `ANTHROPIC_API_KEY` in the live `.env`;
  - John's approval.

  The model chosen is `claude-opus-5-6`, which requires 30-day data retention on the Anthropic account. Only report figures and labels are sent, never names, notes, contacts or member text. This integration has been tested only with a mocked client.
- Not verified by a person yet: a real phone and keyboard, chart gestures, Escape by hand, the funnel special cases, webhook replays.

## 9. Configuration names (no values here)

`ANTHROPIC_API_KEY` (unset: reports mode) · `DIGINORTH_ASSISTANT` (`off` turns the assistant panel off) ·
`DIGINORTH_ASSISTANT_MODEL` (default `claude-opus-5-6`) · `DIGINORTH_ASSISTANT_EFFORT` (default `medium`) ·
`DIGINORTH_BI_DATA_LABEL` (the status label in the title; default "Live records").

## 10. Putting it live (only after John approves)

```
cd /home/digihosting/Documents/Apzs/Diginorth-behavioural-intelligence-v2
env -u DJANGO_DEBUG -u DIGINORTH_DATABASE_BACKEND -u DIGINORTH_SQLITE_PATH -u RESEND_API_KEY -u PUBLIC_BASE_URL \
    -u STATIC_ROOT -u LIVE -u STATIC -u SITE -u PYTHON -u SERVER_PID_FILE ./go-live.sh
```

It checks that live still matches `original/`, that the service runs and that only `behaviour.0002_bi_v2` is waiting.
Then it:
1. backs up the code and the styles list;
2. adds the new styles, scripts and fonts;
3. applies the migration;
4. switches the code and reloads the service;
5. checks the site (pages, sign-in redirects, the new files served, the migration applied, the live code is the new code).

If a check fails, it undoes itself. Undo at any time with `./rollback.sh`, which keeps the new tables. Add `UNDO_DATABASE=1` to
remove them too, which also deletes the follow-up notes and the register links.
