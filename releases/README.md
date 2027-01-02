# DigiNorth release records

One folder per update that went live on diginorth.net, oldest first. The site's code is in `config/` and `core/`; each
release's code changes are part of that code and of this repository's history. These folders keep what surrounded each
release: what it changed and why, how it was tested, and the scripts that put it live and could undo it.

| Folder | Live since (WAT) | What it was |
|---|---|---|
| `2026-12-17-redesign` | 17 Dec | Site redesign |
| `2026-12-21-mail-workspace` | 21 Dec | DigiNorth Mail workspace, sending queue |
| `2026-12-21-guidance-crm` | 21 Dec | Page guidance and CRM reports |
| `2026-12-21-engagement` | 21 Dec 21:37 | Engagement emails, Sent copies, Projects to join |
| `2026-12-22-community` | 22 Dec 10:29 | Community feed, directory, challenges |
| `2026-12-22-whats-new-and-hotfixes` | 22 Dec 11:29 | "What's new" pop-up, browser alerts, activity emails, and the hotfixes of 22–23 Dec |
| `2026-12-23-member-return` | 23 Dec 17:52 | Sign-in links, Week 1 drafts, starter questions |
| `2026-12-23-member-design` | 23 Dec 23:05 | The approved member workspace design |
| `2026-12-23-signin-card` | 23 Dec 23:59 | Centred sign-in card |
| `2026-12-24-idea-skip` | 24 Dec 14:28 | Skippable idea step, optional proposal PDF |
| `2026-12-24-behaviour-release-1` | 24 Dec 16:52 | First step card, first-reply queue and rota, Behaviour dashboard |
| `2026-12-24-behavioural-intelligence-v2` | 24 Dec 23:22 | Behavioural Intelligence dashboard and read-only assistant |
| `2026-12-25-learning` | 25 Dec 03:33 | Learn with a mentor: learning paths, mentor requests, shared mentorship spaces, staff Learning page |
| `2026-12-25-share-links` | 25 Dec 20:23 | Shared links: trackable links for WhatsApp groups, with a report under Engagement |
| `2026-12-25-find-share-links` | 25 Dec 20:57 | Shared links button on Insights and in search |
| `2026-12-26-easy-start` | 26 Dec 12:03 | Two-screen registration, hello card, tap-to-answer questions, sentence starters, lighter Week 1, member-started projects with to-dos and invitations |
| `2026-12-28-plan` | 28 Dec 17:12 | The "What we can do" plan: one-sentence first step, one-sentence Week 1 part 3, challenges start on their page; six more changes behind switches that start off. `scripts/fresh-start.py` has **not** been sent |
| `2026-12-28-mobile-parity` | 28 Dec 18:43 | The phone app can draw the website's Home (for new app builds only), and the one-sentence first step can be shared later |
| `2026-12-28-mobile-community` | 28 Dec 19:27 | Phone app: the website's Community (filters, pinned posts, starters, This helped) |
| `2026-12-28-mobile-projects` | 28 Dec 20:13 | Phone app: the website's Projects (tabs, Start a project, project page with team space, one-tap Ask to join, Save / Not for me) |
| `2026-12-28-mobile-push-ask` | 28 Dec 21:17 | Phone app: ask for alerts right after a post or Ask to join; the server says which phones it can reach; Phone alerts in Behavioural Intelligence |

## Read before using anything here

- **These are records. The scripts don't run from here.** Each `go-live.sh` and `rollback.sh` expected its release folder
  beside the live site, with snapshots of the code before and after and a backup, none of which are kept in git. Each
  `rollback.sh` also refuses once a later release has changed the site.
- **Never rerun a data or email script** (for example `member-return-data.py`, `send-whats-new.py`,
  `ideaskip-emails-24dec.py`, `propose-rota.py`, the `hotfix-*.sh` scripts). They changed live records or sent emails
  once, for the people and the state of that day.
- **Members' names are replaced with `[member]`** and private addresses are removed, because this repository is public.
  Staging passwords in seed scripts were for throwaway local copies that no longer exist.
- The polish folder's `hotfix-*/` subfolders are copies of the files each hotfix changed at the time. The current versions
  are in `config/`.
- Not kept in git: code snapshots and backups, staging databases and sign-ins, review screenshots and recordings, and
  logs. They stay on the server in `release-packages/` (one folder per release), which git ignores. The newest
  release's `rollback.sh` there is the working undo.
