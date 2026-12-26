# DigiNorth redesign

Live on diginorth.net since 17 December 2026, 6:22 pm Nigerian time.

## Undo

    ./rollback.sh

This puts back the site as it was just before the switch, from the backup in this folder, and takes a few seconds. It overwrites any edits made to those files since, so copy such edits first. The database was not changed, and nothing was committed to git.

## Put it live again after an undo

    ./go-live.sh

The script:

1. checks that the live code has not changed since the redesign was built, and that the new code starts with the live settings
2. keeps a full backup in this folder
3. adds the new styles and pictures, switches the code and restarts the app
4. opens the main pages, and puts the old version back by itself if any of them fails

If the script stops and lists files, the live code was edited in the meantime. Copy those edits into `new/config` and `original/config`, then run it again.

## Sign-up and sign-in limits

Everyone reaches the site through the Cloudflare tunnel, so the old site counted all visitors as one person: 10 new applications, 10 final submissions and 30 sign-in attempts in 15 minutes for everybody together.

The new site counts each internet address separately: 60 applications, 60 final submissions and 120 sign-in attempts per address in 15 minutes, because a whole hall can share one address. One email address can get at most 5 account links in that time. The numbers are at the top of `config/accounts/throttle.py`. `limits.patch` shows exactly what changed.

## Server settings that need the administrator password

**Uploads over 1 MB are refused**, although the pages promise up to 5 MB, and 20 MB for resources. In `/etc/nginx/conf.d/local-django-apps.conf`, inside the `server` block that has `server_name diginorth.net`, add:

    client_max_body_size 25m;

Then run:

    sudo nginx -t && sudo systemctl reload nginx

Profile photos work without this, because the new pages shrink them before sending.

**The whole server sometimes freezes.** On 17 December the apps of several sites stopped responding in the same second, nine times that day. DigiNorth's code is not the cause. Ask whoever hosts the server to look at its disk.

## What works differently

- Mail: opening a message marks it as read. Designed emails show as plain words with clickable links. Drafts open ready to edit. A message that could not be confirmed as sent stays in the Outbox.
- A broken or expired account link now offers a new link instead of a blank page.
- When the sign-up limit is reached, the form keeps what the person typed.

## What is in this folder

- `before-after/`: pictures of the old and new pages, with made-up people and data
- `new/`: the redesigned site
- `original/`: the live code the redesign was built from
- `added.txt`, `removed.txt`: file lists the two scripts use
- `limits.patch`: the change to the limits, already included in `new/`
- `backup-…/`: the site as it was just before the switch
