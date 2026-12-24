# DigiNorth community update

**Status:** LIVE since 22 December 2026 at 09:29 GMT, released with `go-live.sh`. The backup is `backup-20261222-092936`, and `rollback.sh` undoes it.
After the release:
- The three challenges were posted, and the first one was announced to all 31 people in DigiNorth.
- The replies email was switched on.
- The lead drafts #265–267 are still waiting to be sent.

## What it adds

- **Community feed** (`/dashboard/community/`), the new destination of **Community** in the menu.
  - Members post updates, questions, "show and tell" posts and project updates, with an optional picture or link.
  - Others reply and cheer.
  - Authors get a notice in DigiNorth (the bell and Notifications) when someone replies or cheers.
  - Management can pin posts, and can hide posts or replies. Hidden items stay visible to management.
  - Pictures are made smaller in the browser before upload, because the live nginx accepts about 1 MB per request. The server then re-saves them as JPEG at no more than 1600 px.
- **Member directory** (`/dashboard/community/members/`).
  - Shows name, photo, institution, skills, interests, projects, cohort, "active this week" and points.
  - Never shows email, phone, location or biography.
  - Anyone can leave it and come back.
  - **Note:** the three John Okojere accounts appear in it like everyone else. Each can be hidden by signing in as it and choosing *Leave the directory*.
- **Weekly challenges** (`/dashboard/community/challenges/`).
  - Management sets them. Members take part with one post, and everyone gets a notice on the start day.
  - Points, streaks and badges are worked out from what people actually did: posts, replies, challenge entries, task hand-ins and joining project teams. There are weekly caps on posts and replies.
  - The rules are on the Challenges page.
- **"This week at DigiNorth"** on all three home pages: the current challenge, recent activity and how many people visited.
- **Projects to join**:
  - Leads and management can say which roles the team needs and give a first task for newcomers.
  - Each card shows the project's latest update from the feed, with a *Post an update* button.
- **Emails**:
  - The weekly summary and the away email now include:
    - replies to the person
    - the challenge, if they haven't taken part yet
    - new posts by others
    - for project leads, a nudge when a project has had no update for 7 days
  - New **"Replies on the community feed"** email: at most one a day, between 9 am and 8 pm, and only for replies the person hasn't been back to see. It starts **switched off**; turn it on in Insights → Engagement.
- **Guidance**:
  - page explanations and 5 help articles
  - Ctrl+K entries
  - email links allowed to land on community pages after sign-in
  - the member welcome-tour step about Community reworded

## Files

- `new/config` holds the code to go live; `original/config` is live as it was when this was built.
- `go-live.sh` releases it:
  - checks that live equals `original/config`
  - checks that the database is waiting for exactly `engage.0003_community` and `engage.0004_community_guidance`
  - backs up the code
  - adds the styles
  - migrates
  - switches the code and reloads gunicorn
  - checks the site, and undoes itself if a check fails
- `rollback.sh` undoes the release:
  - puts the old code back
  - writes the community records to `community.json` in the backup folder
  - migrates the database back to `engage 0002`
  - refuses to run if live was changed after the release
- `first-challenges.py` posts the first three challenges after go-live (see below).
- `added.txt` lists the new files, which the undo removes.

## Tested

- **Tests:** all 172 pass. That is the 158 that existed before and 14 new ones in `config/test_community.py`.
  - One older test in `test_engage.py` was updated: project leads' weekly email now nudges them to post an update on their own project.
- **Screenshots** on the private copy, desktop and phone:
  - pages: feed, directory, member card, challenges, a challenge, Projects to join, and the member and management home pages
  - three layout faults were found and fixed
- **Production-mode rehearsal** on a throwaway copy of the live site (gunicorn behind nginx, hashed styles, the 1 MB upload limit):
  - `go-live.sh` worked.
  - Signed-in clicks as a manager and a member:
    - set a challenge
    - post, pin and reply
    - post a 15 MB photo from a phone layout (it arrived as about 0.8 MB)
    - take part in the challenge
    - set a project's roles and first task
  - With every email switched on, the job wrote weekly summaries that mention the challenge, plus one replies email.
  - `rollback.sh` brought the old site back.

## After go-live

1. Post the challenges. From the live folder:
   - `DRY=1 venv/bin/python manage.py shell < ../Diginorth-community/first-challenges.py`
   - then the same with `DRY=0`

   The challenges:
   - Introduce yourself (22–27 Dec): announced at once
   - Pick a project and ask to join (28 Dec – 3 Jan)
   - Map one problem in your community (4–10 Jan)
2. Send the three drafts in DigiNorth Mail → Drafts, saved 22 Dec as #265, #266 and #267. They go to the project leads [member], [member] and Mudi Bello [member], asking them to add roles, a first task and weekly updates. They describe the new features, so send them only after go-live.
3. Turn on **Replies on the community feed** in Insights → Engagement.
4. Write a welcome post on the feed and pin it. Reply to the first introductions the same day.
