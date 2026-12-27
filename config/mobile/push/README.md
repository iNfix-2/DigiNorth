# Phone notifications: turning them on

Runs `manage.py mobile_push` every minute under the `digihosting` account, like the other DigiNorth timers.
Each notification says only "You have a new update." Nothing is sent between 9 pm and 7 am, Lagos time.

## Before you start

- The Firebase key is on the server, outside the site folder, readable only by `digihosting`. This repository is public: never put the key or its location here.
- The current `main` is live, including `config/mobile`, and its migrations have run. This folder does not deploy code.
- The live folder is `/home/digihosting/Documents/Apzs/Diginorth`. If it has moved, edit both paths in `systemd/diginorth-push.service` and set `LIVE` when you run the script.

## Turn on

1. Back up the package list, then install the sending libraries in the site's own environment:

   ```bash
   cd /home/digihosting/Documents/Apzs/Diginorth
   venv/bin/pip freeze > ~/diginorth-packages-before-push.txt
   venv/bin/pip install -r config/mobile/requirements-push.txt
   venv/bin/pip check
   ```

2. Add these lines to the site's `.env`, replacing any that are already there:

   ```env
   GOOGLE_APPLICATION_CREDENTIALS=<full path of the key on the server>
   DIGINORTH_PUSH_ENABLED=1
   ```

3. Test Firebase. This notifies nobody:

   ```bash
   venv/bin/python manage.py mobile_push --check
   ```

   It should say "Firebase accepted the key for diginorth-digi02."

4. From this folder, run `bash turn-on.sh`. It repeats the checks, then starts the timer. The site is not restarted.

## Test on a phone

Use the signed production app, built with `DIGINORTH_PUSH=1` and `google-services.json`. In the app, open the notification settings and
tap Allow notifications. Close the app, then have someone reply to that person's post. The notification should arrive within about a
minute, between 7 am and 9 pm.

## If something goes wrong

- Recent runs: `journalctl --user -u diginorth-push -n 50`
- `PermissionDeniedError` in the check: turn on the Firebase Cloud Messaging API (V1) for `diginorth-digi02`.
- "Uncertain deliveries": Firebase did not confirm those notifications, so they are not sent again. An unread reply is still emailed if alert emails are on.
- Turn off: `bash turn-off.sh`. The bell and the emails keep working.

iPhones are not covered yet. They need an Apple key and the `APNS_` settings.
