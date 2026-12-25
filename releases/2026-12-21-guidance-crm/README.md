# DigiNorth guidance and Audience/Campaigns redesign

Two pieces of work for diginorth.net, built on a private copy on 21 December 2026:

1. **The Audience and Campaigns pages, redesigned** (the contact and campaign tracking added to the live site earlier that day).
2. **A guidance system across the whole dashboard**, from the brief "User Onboarding, Contextual Guidance and Workspace Navigation System".

**Status: live since 21 December 2026, 8:19 pm Nigerian time (19:19 GMT)**, with the user's approval. The backup from just before the switch is in `backup-20261221-191743` (`latest-backup` points to it), and `./rollback.sh` undoes the switch.

## What it does

- **Welcome and tours.** The first time someone signs in they get a short welcome with "Take a quick tour" or "Explore on my own". The tour highlights the real menu items, dims the rest and has Next, Previous, Skip and Finish. It works with the keyboard and on phones. Busy pages (Campaigns, Audience) have their own "Tour this page". Tours can be restarted from the account menu or the help panel.
- **What next.** The home page greets the person by time of day and shows one next step worked out from their records. For a member that is onboarding, then their profile, an urgent task, a meeting in the next 24 hours, their next task, then joining a program or a project.
- **Getting started list.** A list for each role that ticks itself off from the records (account, profile, onboarding, program, first meeting, first task, tour; or for management: cohort, invitation, task, meeting, campaign). It can be hidden, and that choice stays on any device.
- **About this page.** Every main page has a folding box: what the page is for, what you can do there and a button for the usual next step. Folding is remembered per page.
- **ⓘ explanations.** Words such as cohort, campaign, segment, placeholder and saved audience have an ⓘ that explains them in place.
- **Empty lists explain themselves.** For example "You don't have any assignments yet", with a button to the learning resources, or "Nothing is waiting for review".
- **Help button** at the bottom right on every page, apart from Mail, which has its own help button. It opens a side panel with search, an explanation of the current page, Getting started, questions people ask, video tutorials (once articles have a video link), "Report a problem" (it arrives in the shared inbox as an email) and the support address.
- **Management attention list.** "Your attention is needed" lists new applications, work to review, overdue tasks, unread mail and members not in a cohort. Every count comes from the database.
- **Step-by-step forms.** The new-campaign, new-task and new-meeting forms go one step at a time and end with a summary to check. Half-finished answers are kept with the account, so they can be finished later on any device.
- **Ctrl+K (⌘K on a Mac).** Ask in everyday words, such as "send a newsletter" or "where is my cohort". You get pages, actions and help answers, only those the person is allowed to use.
- **Breadcrumbs** on inner pages, and **success messages that suggest the next step**, such as "Cohort created. Enroll members". A link is only offered when that person can use it.
- **Guidance page** (Insights → Guidance, ecosystem management only). It lets you edit every page explanation, tour stop, help article, ⓘ term and next-step wording without code. It also shows where people leave the welcome tour, what they searched for without finding an answer, and problem reports.
- **Audience and Campaigns.** The Mail tabs are now Mail, Audience, Campaigns and Calendar. Contacts show their stage (new, invited, clicked, registered, opted out), and each contact has a plain-language history. Campaigns show a funnel where every step opens the people behind it. The public invitation and "stop these emails" pages are clearer.

## Put it live

    ./go-live.sh

It takes about a minute. The script:

1. checks that the live code has not changed since this was built, that the new code starts with the live settings, and that the database is waiting for exactly the two guidance changes
2. keeps a backup of the code and the list of styles in this folder
3. adds the new styles and scripts beside the old ones
4. **changes the database**: adds the guidance tables (new tables only, nothing existing is touched) with their starting words, then switches the code and restarts the app straight away
5. checks the live site, and puts everything back by itself if a check fails

If the script stops and lists files, the live code was edited in the meantime. This happened once already: another session added member follow-ups to the live site between 14:27 and 14:36 GMT, and those changes are merged in. Merge any new edits into `new/config`, copy the live files into `original/config`, run the tests, then run the script again.

## Undo

    ./rollback.sh

It puts the old code and styles back, then removes the guidance tables. Everything in them (edits made on the Guidance page, tour progress, saved drafts, help questions) is first written to `guidance.json` in the backup folder. It refuses to run if the live code was changed after going live, because undoing would remove that work too.

## Good to know

- **Everyone sees the welcome once**, existing users too, the first time they open the dashboard after this goes live. "Explore on my own" closes it for good.
- **Video tutorials** show only once a help article has a video link. None do yet.
- **Drafts** of step-by-step forms are kept per account, at most 20, and are cleared when the form is sent. Files chosen in a form are not kept.
- **Tracking**: tour steps, skips, help searches and problem reports are recorded for the Guidance page. Searches typed into Ctrl+K are not counted, only questions asked in the help panel.
- **Links** in page explanations and help articles must be a page on the site (starting with /) or a web address starting with https:// (or http://). Anything else is refused, so no link can run code.
- The wording "Clicked Join DigiNorth" became "Clicked the email's button", because member follow-up emails have a different button.

## Checks done

- 139 automated tests pass, including 10 new ones for the guidance (`config/test_guide.py`) and 5 for the Audience and Campaigns pages (`config/test_audience_pages.py`). Tests that expected the old heading "Welcome back, Name!" now expect the time-of-day greeting.
- In a browser on a computer and a phone, as a manager and as a member: the welcome, the tour, the help panel and its search, Ctrl+K, ⓘ explanations, folding, the stepped campaign and task forms with drafts across a reload, a "Send now?" question answered No keeps the draft, empty lists, next-step messages and the Guidance page.
- `go-live.sh` and `rollback.sh` were rehearsed on a throwaway copy of the live site in production mode (gunicorn behind nginx, hashed styles, HTTPS): put live, signed-in pages checked, undone by hand, a failed check undone by itself, put live again, and undo refused after a later change. The rehearsal used SQLite, so the settings check that allows SQLite only in debug mode was lifted in the throwaway copies only.

## What is in this folder

- `new/`: the site with these changes
- `original/`: the live code it was built from (matches live as of 15:57 GMT, 21 December)
- `go-live.sh`, `rollback.sh`, `live-manage.py` (runs a command with the new code and the live settings), `added.txt`, `removed.txt`
- `env.sh`, `dev.sqlite3`, `files/`, `seed-crm.py`: the private copy, with made-up people
