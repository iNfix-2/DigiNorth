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

3. Test the keys. This notifies nobody:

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

## iPhone

Android works without this part. Until the settings below exist, the check says "iPhone is not set up".

1. An Apple developer account holder makes a key with Apple Push Notifications service (APNs) turned on, for both Sandbox and
   Production. Apple lets the `.p8` file be downloaded once.
2. Put the file in the same private folder as the Firebase key, with permissions `600`. The folder must be writable by the site's
   account, because the job keeps Apple's short-lived sign-in token there.
3. Add to the site's `.env`:

   ```env
   APNS_KEY_FILE=<full path of the .p8 file on the server>
   APNS_KEY_ID=<the key's ID>
   APNS_TEAM_ID=<the 10-character Team ID, from Membership details>
   APNS_TOPIC=net.diginorth.mobile
   APNS_SANDBOX=0
   ```

   Use `APNS_SANDBOX=0` for the App Store and TestFlight. `1` is only for apps run straight from Xcode.
4. Run `venv/bin/python manage.py mobile_push --check`. It should say "Apple accepted the key (live service)". The timer picks the
   settings up on its next run.

`InvalidProviderToken` means the Key ID, Team ID and file don't belong together.
