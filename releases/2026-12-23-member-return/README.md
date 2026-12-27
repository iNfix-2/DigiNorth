# Member-return update (the developer brief's three releases)

Built from `/home/digihosting/Desktop/DigiNorth_Developer_Brief.md` ("yes, do them all", 23 December 2026).
Nothing in this folder is live until `go-live.sh` runs.

| Folder or file | What it is |
|---|---|
| `original/config` | Live code as it was when this was built (go-live refuses to start if live has changed since) |
| `new/` | The new code. `. ../env.sh` runs it on the private SQLite copy (`dev.sqlite3`, port 8100, no email) |
| `go-live.sh` | Puts it live: backup, new styles, two database changes (new tables and empty columns only), code switch, checks; undoes itself if a check fails |
| `rollback.sh` | Puts the old code back. Keeps the new tables (members' drafts) unless `UNDO_DATABASE=1` |
| `member-return-data.py` | Run after go-live. Report only by default; `DRY=0` writes. Week 1 wording, 7 draft starter questions, email switches |
| `added.txt` | Files the update adds (rollback removes them) |

## What members get

1. **Getting in**: "Email me a sign-in link" (20 minutes, one use), password reset, account-setup request, "Remember me"
   on by default, and links from emails survive signing in.
2. **Home shows one next step**, in this order: community guidelines, "Add what's missing" (returned work), an unread personal
   reply, something due in 48 hours, an unfinished draft, "Use my introduction", a starter question, "Help a teammate",
   then Explore projects. Plus Since your last visit, This week, Coming up (Confirm attendance), Suggested for you.
3. **Week 1 as a private draft**: three short steps, saves itself as they type (also offline), one-page preview with Edit,
   "Start from my introduction", ask a peer or facilitator for feedback (they see only the part shared), deliberate Submit.
   Task IDs, deadlines and feedback are unchanged.
4. **Projects**: starter questions answered in two minutes; the lead ticks the answers they used and publishes "what
   changed"; those members are told "{team} used your suggestion". Follow a project, join with a named contact and a
   backup when the lead is away, team capacity, Withdraw.
5. **Community**: For you / Needs an answer tabs, "This helped" on replies, mute a conversation, no points for very short posts.
6. **Portfolio**: add approved work, used ideas and project roles with one tap (verified), or self-reported entries; private
   until shared.
7. **Emails**: one grouped personal alert 15+ minutes after a reply or decision they haven't seen (never 9 pm to 7 am,
   never the same event twice, one click to stop). General news emails off.

## What staff get

- **Engagement → Follow-ups**: queues (finish setup, no return, access issue, feedback needed, project lead unavailable,
  needs review, orientation), log a call or message, review personal outreach before it is sent.
- **Engagement → Participation**: reach, contributors, contributed on 2+ days, answered within 24 hours, came back the next
  day, acted on feedback, and the email-to-coming-back funnel (people, not clicks).
- **Weekly questions** (project leads and managers): write, open and close questions; review answers; publish what changed.

## Checks done

- 222 tests (26 new in `config/test_return.py`); `manage.py check` and `makemigrations --check` clean.
- Sample journey rendered from the private copy: 20 screens, phone and desktop, in the session scratchpad (`return-shots/png`).
- Rehearsal on a throwaway copy of the site with production settings, its own server and a stand-in for nginx:
  go-live; manager and member pages (staff pages refuse members); data script; the 10-minute email job twice (one alert,
  not repeated); manual undo; old code writing posts and replies with the new columns present; a failed check that undid
  itself; going live again with the tables kept; undo refused after a later live change; full undo removing the tables.
  It found and fixed one bug (go-live stopped silently when the tables were already there).

## Order on the day

```
cd /home/digihosting/Documents/Apzs/Diginorth-return && ./go-live.sh
cd /home/digihosting/Documents/Apzs/Diginorth && venv/bin/python manage.py shell < ../Diginorth-return/member-return-data.py        # report
cd /home/digihosting/Documents/Apzs/Diginorth && DRY=0 venv/bin/python manage.py shell < ../Diginorth-return/member-return-data.py  # write
```

## Still with the team (code cannot do these)

- Confirm the AFIT Nest and SmartAttend leads and their backups for the 4–10 January pilot, then each lead opens their
  starter question (Weekly questions → Open). The Drone question needs the team's photo link added first.
- Mudi leads Drone and Traffic-light but is inactive: name a backup or a new lead.
- The online link for the hybrid meetings; [member]'s phone call; [member]'s reply.

## Status

Live since 16:52 GMT (17:52 WAT) on 23 December 2026, with the user's OK. Backup: `backup-20261223-165247`.
- Right after: a duplicate check for portfolio "Add" (MySQL cannot enforce that unique rule) went live in `engage/portfolio.py`;
  it is in `new/` too, so `rollback.sh` still matches.
- `member-return-data.py` ran at about 17:58 WAT: 34 Week 1 tasks reworded (IDs, statuses and the 15 Jan due date unchanged),
  7 starter questions saved as drafts, news OFF, alerts ON, rhythm ON, weekly ON.
- First personal alert went out on the 17:00 GMT run (Email #1642, delivered).
