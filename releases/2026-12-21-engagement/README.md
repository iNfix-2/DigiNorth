# DigiNorth engagement update

**Status: live since 21 December 2026, about 20:37 GMT** (`go-live.sh`, backup in `backup-20261221-203553/`).
The "every email in Sent" update followed at 21:01 GMT (`update-sent.sh`, backup in `backup-sent-20261221-210130/`).
Reminders, the weekly summary and the away email were switched on the same evening.
The "incoming mail keeps its design" update followed on 22 December at 08:03 GMT (`update-inbox.sh`, backup in `backup-inbox-20261222-080350/`).

This update is meant to bring members back to diginorth.net more often and give them more to do while they are there.

## What it adds

| Part | Where | What it does |
|---|---|---|
| Visit times | Every dashboard page | Records which page a signed-in person opened. It also counts the seconds they were actively using it: the page was in front of them and they used it in the last minute. |
| Engagement page | Insights → Engagement (`/dashboard/engagement/`) | Shows members who visited, members who came back on two or more days, active minutes, members away for 7 days or more, and where time goes. It is for ecosystem management only. |
| Reminders | Ten-minute timer | Reminds a member two days before a task is due. For meetings, it reminds them the day before and an hour before, if they haven't declined. Reminders appear in DigiNorth and arrive by email in the DigiNorth look. |
| Weekly summary | Ten-minute timer, Monday from 8 am | Sends one email per member listing their tasks, meetings in the next 14 days, new posts and projects looking for people. Members with nothing waiting get nothing. |
| While you were away | Ten-minute timer, 9 am to 7 pm | A member away for 7 days or more gets one email per absence. They never get it within 3 days of another of these emails. |
| Setup reminders | Engagement page button | Sends a reminder to approved people who never set up their account. Each reminder has a new 7-day link. Bounced addresses are skipped. |
| Projects to join | Innovation → Projects to join (`/dashboard/projects/join/`) | The project lead or management opens a project. Members ask to join, and the lead or management says yes or no. |

**Every kind of email starts switched OFF.** Management turns each one on and off on the Engagement page, and can preview exactly what one person would get first.

A weekly summary switched on during Monday or Tuesday goes out for that week straight away.

Every email button goes through `/go/…`, which records the click. Weekly and away emails have a one-click link that stops that kind of email, and it works without signing in.

The platform's existing notification emails also change: they now use the DigiNorth look, with the logo and a button. Their wording is unchanged.

## Every email in Sent

Every email DigiNorth sends by itself now gets a copy in DigiNorth Mail's **Sent** folder: weekly and away emails, reminders, setup reminders, notification emails, application updates and membership approvals. Each copy is one message "To" the person, with the design, the words and a delivery report that the mail service keeps up to date.

- **Private links are taken out of the copies.** That covers account set-up, invitations, the stop link and the links that count clicks. Reading Sent can never set up someone's account, accept their invitation or count as their click.
- **Filing a copy never stops or delays the email.** If filing fails, the problem is logged and the email still goes.
- **Emails sent before this update** were filed with `manage.py engage_fill_sent`. Use `--dry-run` to count first. Running it again files nothing twice. 91 were filed on 21 December.
- **Not filed:** 40 approval emails and 40 applicant account links sent before this update. Their words were not stored, and rebuilding them now would not match what was sent.

`./update-sent.sh` put this live. `./undo-sent.sh` puts back the code from just before it. The copies already filed stay in Sent.

## Incoming mail keeps its design

Email that reaches admin@diginorth.net now shows in DigiNorth Mail the way its sender designed it, instead of as plain words.

- **Safe to open.** The sender's design passes through the same cleaner as everything written in Compose, so scripts, forms, frames and unsafe links are removed. It then shows in a frame that runs no scripts, under a policy that only lets it load pictures and fonts.
- **Shown as the sender made it.** It isn't placed inside the DigiNorth frame. Plain-text email still shows its words.
- **Older mail.** `manage.py fill_inbox_designs` (use `--dry-run` to count first) fetched the design of mail that arrived before this update. On 22 December it filled in 8 of the 9 inbox messages. The ninth was plain text.
- **Undo.** `./update-inbox.sh` put this live. `./undo-inbox.sh` puts back the code from just before it.

Emails the old Compose sent, such as the 18 December "DigiNorth Tech Workshop: Behind the Click", went out as plain text, so Sent shows them as words. That is how they arrived.

## Putting it live

```
./go-live.sh
```

1. **Checks first.** It stops, changing nothing, if the live code has changed since this copy was taken. If that happens, merge those changes into `new/config` and copy them into `original/config` first.
2. **Backup.** It keeps a backup of the code in `backup-<time>/`.
3. **Database.** It adds the `engage` tables (migrations 0001–0002). It also adds page explanations and three help articles for the new pages.
4. **Code and timer.** It switches the code and installs `diginorth-engage.timer` under this account's user timers. The timer runs `manage.py engage_tick` every ten minutes.
5. **Live checks.** It checks the live site. If a check fails, it undoes everything by itself.

## Undoing it

```
./rollback.sh
```

1. **Timer.** It stops and removes the timer.
2. **Code.** It puts the old code back.
3. **Records.** It saves everything in the engagement tables to `engage.json` in the backup folder.
4. **Tables.** It removes the engagement tables.

It refuses to run if the live code was changed after go-live, because undoing would also remove that later work.

## Tested

- **Tests:** all 158 pass. That is the 139 existing tests, 15 new ones in `config/test_engage.py` (two of them for the Sent folder) and 4 in `config/test_mail_incoming.py`.
- **Production-mode rehearsal:** done on a throwaway copy of the live site. It covered:
  - the switch-over and the signed-in pages, as a manager and as a member
  - the timer's job with everything off and then on (nothing written twice)
  - a manual undo
  - a deliberately failed check that undid itself
  - a refused undo after a later change

The rehearsal skipped installing the real timer, because that timer runs against the live folder.
