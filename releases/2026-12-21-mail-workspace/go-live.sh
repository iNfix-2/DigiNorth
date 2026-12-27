#!/bin/bash
# Put the new DigiNorth Mail live on diginorth.net.
# It changes nothing until the first checks pass, keeps a backup of the code and of the mailbox, then checks the live site.
# If anything fails on the way it puts the old version back by itself. Undo at any time with rollback.sh.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
STATIC=${STATIC:-/mnt/storage/static/diginorth}
SITE=${SITE:-http://127.0.0.1:8163}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
TIMER=${TIMER:-1}   # 0 for a rehearsal: no timer is installed.
MIGRATION=0016_mail_workspace
server() { if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi; }
page() { curl -sf -m 20 -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
shows() { local html; html=$(page "$1") && grep -q -- "$2" <<<"$html"; }
code() { curl -s -m 20 -o /dev/null -w '%{http_code}' -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
new_manage() { PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$HERE/live-manage.py" "$@"; }
old_manage() { (cd "$LIVE" && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" manage.py "$@"); }
stop() { echo "STOPPED: $1 Nothing was changed."; exit 1; }

echo "1. Checking that it is safe to start"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$LIVE/config" \
  || stop "The live files listed above have changed since the new mail was built. Copy those changes into new/config and original/config first."
APP=$(server)
[ "${APP:-0}" -gt 1 ] && kill -0 "$APP" || stop "The DigiNorth service is not running."
[ -w "$STATIC/staticfiles.json" ] || stop "The folder for styles and pictures cannot be written to."
new_manage check >/dev/null || stop "The new code does not start with the live settings."
# Reads the database's list of changes; writes nothing.
PLAN=$(new_manage migrate --plan) || stop "The database could not be read."
grep -q "operations.$MIGRATION" <<<"$PLAN" || stop "The database already has the mail change, or is not where it should be."
[ "$(grep -cE '^[a-z_]+\.[0-9]{4}_' <<<"$PLAN")" = 1 ] || { echo "$PLAN"; stop "The database has other changes waiting as well (listed above). Apply those first."; }

BACKUP="$HERE/backup-$(date +%Y%m%d-%H%M%S)"
echo "2. Keeping a backup in $BACKUP"
mkdir "$BACKUP"
cp -a "$LIVE/config" "$BACKUP/config"
cp "$STATIC/staticfiles.json" "$BACKUP/staticfiles.json"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$BACKUP/config" || stop "The code backup is not complete."
# Every message, folder, rule, contact and calendar entry of the shared mailbox, as it is now. Reads only.
old_manage dumpdata operations.SharedMail operations.MailFolder operations.MailRule operations.MailContact operations.MailAppointment \
  --output "$BACKUP/mailbox.json" || stop "The mailbox could not be backed up."
echo "   mailbox: $(du -h "$BACKUP/mailbox.json" | cut -f1)"
ln -sfn "$BACKUP" "$HERE/latest-backup"
undo() { trap - ERR INT TERM HUP; echo "That did not work, so the old version is going back now."; "$HERE/rollback.sh"; exit 1; }
trap undo ERR INT TERM HUP

echo "3. Adding the new styles, scripts and pictures beside the old ones"
find "$HERE/new/config/static" -type f -exec touch {} +
(cd "$HERE/new" && env -i PATH="$PATH" HOME="$HOME" DJANGO_SETTINGS_MODULE=config.settings DJANGO_SECRET_KEY=collectstatic-only \
  DIGINORTH_DATABASE_BACKEND=mysql PUBLIC_BASE_URL=https://diginorth.net STATIC_ROOT="$STATIC" PYTHONDONTWRITEBYTECODE=1 \
  "$PYTHON" manage.py collectstatic --noinput -v1 | tail -1)

echo "4. Adding the new mail tables and columns, then switching the code at once"
touch "$BACKUP/database-changed"
new_manage migrate operations "$MIGRATION" --noinput | tail -2
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$HERE/new/config/" "$LIVE/config/"
(cd "$LIVE" && xargs -d '\n' rm -f -- < "$HERE/removed.txt")
kill -HUP "$APP"

echo "5. Checking the live site"
good=
for try in $(seq 1 20); do
  sleep 1.5
  # Only the new code has the mail requests: signed out, they lead to the sign-in page.
  if [ "$(code /dashboard/mail/api/folders/)" = 302 ] && shows /healthz/ '^ok$'; then good=1; break; fi
done
[ -n "$good" ] || echo "   the new code did not start"
for address in / /login/; do
  html=$(page "$address") || { echo "   $address did not load"; good=; continue; }
  echo "   $address: loads"
done
[ "$(code /dashboard/mail/)" = 302 ] || { echo "   the mail page did not answer"; good=; }
[ "$(code "/mail/image/$(cat /proc/sys/kernel/random/uuid)/x.png")" = 404 ] || { echo "   picture links do not answer"; good=; }
for file in $(grep -oE '"(css/mailroom\.css|images/mail-icons\.svg|js/mailroom/[a-z]+\.js)": "[^"]+"' "$STATIC/staticfiles.json" | cut -d'"' -f4); do
  [ "$(code "/static/$file")" = 200 ] || { echo "   missing: /static/$file"; good=; }
done
[ "$(grep -oE '"(css/mailroom\.css|images/mail-icons\.svg|js/mailroom/[a-z]+\.js)": ' "$STATIC/staticfiles.json" | wc -l)" -ge 8 ] || { echo "   the new styles and scripts are not listed"; good=; }
old_manage check >/dev/null || { echo "   the live code does not pass its own check"; good=; }
[ -n "$good" ] || undo

if [ "$TIMER" = 1 ]; then
  echo "6. Starting the timer that sends scheduled messages and retries every minute"
  mkdir -p "$HOME/.config/systemd/user"
  cp "$HERE/systemd/diginorth-mail-queue.service" "$HERE/systemd/diginorth-mail-queue.timer" "$HOME/.config/systemd/user/"
  systemctl --user daemon-reload
  systemctl --user enable --now diginorth-mail-queue.timer
  systemctl --user is-active --quiet diginorth-mail-queue.timer || undo
fi
trap - ERR INT TERM HUP
echo "The new DigiNorth Mail is live. Backup: $BACKUP"
