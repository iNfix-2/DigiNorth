# Web parity for the phone app: stage 3, Community (28 Dec)

The phone app's Community now works like the website's: the same filters, pinned posts first, the same post box
with starters, and the same words. This folder holds the server half. The app half is on DNExpo branch
`feature/community-parity`, which the other device builds for the stores.

## What changes on diginorth.net

Code only. No database change, no styles, no switch is changed, nothing is emailed, and no member record is changed.

**For a new app build** (one that lists `feed_filters` in `X-DN-Supports`):

- **The website's feed.** `GET posts` takes `show` (For you, Needs an answer, Projects, Challenges, Everything,
  My posts; an old email's `questions` still means Needs an answer) and `page` (15 a page). The posts come in the
  website's order, pinned first, from the same code as the website (`engage/community.py feed_query`). It also
  returns:
  - `thin`: For you had fewer than 3 posts, so it shows everything and says so;
  - `starter`: a real question from a staffed project or the next meeting, when the feed is quiet or empty;
  - `starters`: the post starters (switch `post_starters`, on);
  - `projects`: the projects this member can post an update for.
- **Each post has the website's words:** when ("3 hr ago", "Yesterday"), the post type in words, Pinned, the
  project (with Follow/Following), the challenge, the link and the author's role.
- **The post box** accepts Show and tell, a project, and the starter's name. The starter's name is only recorded,
  to see which starters help people post, as on the website. If the website would refuse a post, the app gets the
  website's reason (for example "You can post updates only for projects you're part of.") instead of a general one.
- **A conversation** returns `replyStarters` (switch `reply_starters`, still **off**, so none for now). Each reply has
  its time and whether the person who asked marked it useful. When the author opens their own post and someone
  else has replied, the website's measure `reply_seen` is recorded, the same as on the website.
- **Four new actions, with the website's rules:**
  - `posts/{id}/useful`: This helped / Undo useful, only for the person who asked. The replier is told once.
  - `posts/{id}/mute`: Mute this conversation / Tell me about replies again.
  - `posts/{id}/delete`: delete your own post.
  - `posts/{id}/delete-reply`: delete your own reply.

**For every build, including those in the stores:**

- **A cheer from the app tells the author**, once, as a cheer on the website always has: a notice in DigiNorth,
  never an email. Until now a cheer from the app told nobody.
- **A reply from the app** gets the website's message back. A reply that is only a reply starter is refused with the
  website's words, but only when the app shows reply starters, so not yet.
- Builds in the stores keep their newest-first list and their earlier fields. The new actions are only for a build
  that shows them.

**No change in behaviour on the website:** its feed filters, cheer and This helped now run through functions shared
with the app (`pick_filter`, `feed_query`, `cheer`, `mark_useful`).

**Not in this stage:** pictures in the app's post box (the earlier app had none either); pin and hide (management
uses the website; the app's member routes refuse staff accounts); the "Waiting for a first reply" card for the people on
today's rota.

## Files

Changed: `engage/community.py`, `mobile/contract.py`, `mobile/member.py`, `mobile/openapi.json`.
Added: `mobile/feed.py`, `test_mobile_community.py` (listed in `added.txt`).

## Putting it live and undoing it

- `go-live.sh` stops without changing anything if the live code changed since this was built, the service is down,
  the new code doesn't start with the live settings, or a database change is waiting. Then it backs up the live
  code, switches it, and checks the pages and the phone API (a POST to `posts/1/mute` with no sign-in: the old code
  doesn't know the route, the new code asks for a sign-in). If a check fails, it puts the old version back by itself.
- `rollback.sh` puts the backed-up code back and removes the two new files. It refuses if someone changed live
  after this went live. Posts, replies, cheers, mutes and This helped marks made from the new screens are ordinary
  records the old code already reads; notices already sent stay in people's Notifications.

## Results (28 Dec)

- Server: full suite **511 tests OK** (1 skipped); `test_mobile_community` 10 new tests; `makemigrations --check`
  clean; `mobile/openapi.json` regenerated: 4 new paths (`useful`, `mute`, `delete`, `delete-reply`), the `show` and
  `page` query fields, and the longer descriptions. Nothing else changed.
- App (DNExpo `feature/community-parity`): `tsc` clean, `eslint` clean, `npm test` 15/15, jest **51 passed** (21
  skipped: they need a lab server). New `tests/community.spec.tsx` (6 tests). Two older tests now expect the one
  extra request a new build makes to ask an older server for the website's feed.
- Rehearsal on a throwaway copy: see `review/rehearsal/summary.log`.
- Not yet seen on a phone: there's no Android emulator here. The other device's build is the first visual check.

## Live (28 Dec)

- `go-live.sh` ran on diginorth.net 18:27:14–18:27:44 UTC (19:27 WAT), exit 0; backup `backup-20261228-182723`, log
  `review/go-live-live.log`. Only the normal worker swap in the service log.
- Rehearsal before it (`review/rehearsal/summary.log`): refused on drift and on a waiting database change, undid
  itself when a check failed, went live, rollback refused after a later change then undid, went live again.
- Checked afterwards for three members inside a rolled-back transaction: an old build gets the same 13-post list as
  before, with no new fields; a new build gets For you with the pinned post first, the starters (Say hello only for
  the two who haven't posted) and Needs an answer.
- App: DNExpo commit 61efd18 on `feature/community-parity`. Not pushed: GitHub still refuses this server's DNExpo key.
