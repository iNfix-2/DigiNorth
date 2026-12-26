# DigiNorth Mail workspace

The new shared mailbox at diginorth.net/dashboard/mail/, built from the developer brief of 21 December 2026.

**Status: live since 21 December 2026, 12:28 pm Nigerian time**, with the user's approval. The backup from just before the switch is in `backup-20261221-112603` (`latest-backup` points to it), and `./rollback.sh` undoes the switch.

## What it does

- **One page, no reloads.** Folders, messages, writing and sending all happen in place. Drafts save themselves every few seconds, survive a reload or a closed tab, and stay open while you read other mail. Compose can be minimised, docked or made full screen.
- **Recipients from DigiNorth.** To, Cc and Bcc find people, all members, members by status, staff, programmes, cohorts and tracks, people with unfinished work, task assignees (still to submit, submitted, overdue), project teams, meeting invitees by answer, announcement audiences and applicants by status. "Groups" browses them all. Each person is counted once; people can be left out; bad addresses are marked.
- **Editor.** File, Edit, View, Insert, Format, Tools and Help menus and a toolbar: fonts, sizes, colours, highlight, headings, alignment, indents, spacing, lists, checklists, tables, pictures, links, buttons, columns, borders, lines, charts, drawings, symbols (including ɓ ɗ ƙ ƴ and ₦), equations, signatures, saved blocks, find and replace, undo and keyboard shortcuts. Document view sets page size, orientation, margins, header, footer and page numbers, and makes a PDF to download or attach.
- **Layouts.** Ten ready layouts (newsletter, official notice, task assignment, task reminder, meeting invitation, announcement, application response, welcome, project update, blank). They can be previewed, used, copied, changed and saved for yourself or the whole team. Sections can be dragged into a new order.
- **Smart fields.** `{{first_name}}`, `{{task_title}}`, `{{due_date}}`, `{{meeting_link}}` and others, in the subject and the message. Type `@` for fields and DigiNorth records, `/` for blocks.
- **Personal emails to many people.** When a group or a personal field is used, everyone gets their own email with their own details, and nobody sees anyone else's address. Small everyday messages still go as one email with To, Cc and Bcc.
- **Before sending.** A check lists anything missing (for example a person without a task) and offers to leave them out or use a fallback. It shows the email as any chosen person will get it, on a computer or a phone. "Send a test to me", scheduling, and a clear yes for messages to all members or 100+ people.
- **After sending.** Each address shows Sent, Delivered, Bounced, Failed or Skipped. "Retry failed" sends only those again. Pressing Send twice sends once. Scheduled messages check their groups again at sending time: someone who has submitted their task by then is skipped.

## Put it live

    ./go-live.sh

It takes about a minute. The script:

1. checks that the live code has not changed since this was built, that the new code starts with the live settings, and that the database is waiting for this change and nothing else
2. keeps a backup in this folder: the code, the list of styles, and every mailbox message, folder, rule, contact and calendar entry (`mailbox.json`)
3. adds the new styles and scripts beside the old ones
4. **changes the database**: adds the new mail tables and a few columns to the messages table, then switches the code and restarts the app straight away
5. opens the site's pages, and puts everything back by itself if one fails
6. starts a timer (`diginorth-mail-queue`) that sends scheduled messages and retries every minute

If the script stops and lists files, the live code was edited in the meantime. Copy those edits into `new/config` and `original/config`, then run it again.

## Undo

    ./rollback.sh

**No longer safe to use as it stands.** Between 11:42 and 12:46 GMT on 21 December the live site gained more work on top of the mail (contacts, campaigns, member sign-in links, migrations 0017 to 0019), so `rollback.sh` now refuses to run. Undoing the mail would mean undoing that work too.

When it was safe, it stopped the timer, put the old code back, then removed the new tables and columns. Messages are kept. Saved templates and signatures are first written to `templates-and-signatures.json` in the backup folder. What is lost: the designed version of messages written in the new workspace (their words stay), and the per-address delivery records.

## Good to know before going live

- **Sending allowance.** A message to 500 people is 500 emails on the Resend account, and they go out at about two a second, so 500 take about five minutes. Check that the Resend plan's daily allowance covers the largest groups you plan to write to.
- **Uploads.** Files go up in pieces of 512 KB, so the 1 MB limit in the server settings (see the redesign README) does not affect mail. Limits: 10 MB a file, 20 MB of attachments a message, 5 MB a picture.
- **Pictures in emails** are served from diginorth.net/mail/image/… so mail apps can show them. Each link is long and unguessable.
- **PDFs** with letters outside basic English (ɓ, ɗ, ₦ and so on) carry their font with them, so they are about 0.7 MB larger.
- **New messages arrive** by checking every 30 seconds and whenever the window comes back into view.
- **Spelling** is checked by the browser.
- The old Outbox: messages that could not be confirmed as sent before this change can still be sent from their page with "Try sending again".

## Checks done

- 21 automated tests of the mailbox (`config/test_shared_mail.py`), covering the brief's acceptance list apart from the phone layout. The rest of the site's tests pass as before; two folders outside `config` (`hub`, `pages`) cannot be loaded as tests, before and after this change.
- The whole flow in a browser, on a computer and a phone: choosing groups, the count of 8 with a duplicate, a bad address, fields, layouts, autosave and reload, the check before sending, the preview person by person, sending, a failed address and its retry, scheduling and stopping a schedule, every insert dialog, PDF attachment, find, full screen and the dock. On a phone: extra tools under More, full-width pickers, and arrow keys, Enter and Escape in them.
- `go-live.sh` and `rollback.sh` run against a copy of the live site in production mode (gunicorn behind nginx, hashed styles, HTTPS): put live, failed check undone by itself, put live again, undone by hand.

## What is in this folder

- `new/`: the site with the new mail
- `original/`: the live code it was built from
- `go-live.sh`, `rollback.sh`, `live-manage.py`: switching over and back
- `added.txt`, `removed.txt`: the files the switch adds and removes
- `systemd/`: the timer
- `seed.py`, `env.sh`, `dev.sqlite3`, `files/`: the private copy with made-up data (sign in as member.one@example.com, password Mail-preview-2026)
- `backup-…/`, `latest-backup`: made by `go-live.sh`
