#!/bin/bash
# Put the engagement update live on diginorth.net: visit times, the Engagement page, reminders, the weekly and away
# emails, setup reminders and Projects to join. Every kind of email starts switched OFF; management turns each on.
# It changes nothing until the first checks pass and keeps a backup of the code. Then it adds the engagement tables,
# switches the code, starts the ten-minute timer and checks the live site. If a check fails it puts the old version
# back by itself. Undo at any time with rollback.sh.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
STATIC=${STATIC:-/mnt/storage/static/diginorth}
SITE=${SITE:-http://127.0.0.1:8163}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
UNITS=${UNITS:-$HOME/.config/systemd/user}
server() { if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi; }
page() { curl -sf -m 20 -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
shows() { local html; html=$(page "$1") && grep -q -- "$2" <<<"$html"; }
code() { curl -s -m 20 -o /dev/null -w '%{http_code}' -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
new_manage() { PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$HERE/live-manage.py" "$@"; }
old_manage() { (cd "$LIVE" && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" manage.py "$@"); }
stop() { echo "STOPPED: $1 Nothing was changed."; exit 1; }

echo "1. Checking that it is safe to start"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$LIVE/config" \
  || stop "The live files listed above have changed since this was built. Merge those changes into new/config and copy them into original/config first."
APP=$(server)
[ "${APP:-0}" -gt 1 ] && kill -0 "$APP" || stop "The DigiNorth service is not running."
[ -w "$STATIC/staticfiles.json" ] || stop "The folder for styles and pictures cannot be written to."
if [ -z "${SKIP_TIMER:-}" ]; then systemctl --user list-timers >/dev/null 2>&1 || stop "The timers for this account cannot be reached."; fi
new_manage check >/dev/null || stop "The new code does not start with the live settings."
# Reads the database's list of changes; writes nothing.
PLAN=$(new_manage migrate --plan) || stop "The database could not be read."
WAITING=$(grep -E '^[a-z_]+\.[0-9]{4}_' <<<"$PLAN" | cut -d' ' -f1 | tr '\n' ' ')
[ "$WAITING" = "engage.0001_initial engage.0002_guidance " ] \
  || { echo "$PLAN"; stop "The database is not waiting for exactly the two engagement changes (listed above)."; }

BACKUP="$HERE/backup-$(date +%Y%m%d-%H%M%S)"
echo "2. Keeping a backup in $BACKUP"
mkdir "$BACKUP"
cp -a "$LIVE/config" "$BACKUP/config"
cp "$STATIC/staticfiles.json" "$BACKUP/staticfiles.json"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$BACKUP/config" || stop "The code backup is not complete."
ln -sfn "$BACKUP" "$HERE/latest-backup"
undo() { trap - ERR INT TERM HUP; echo "That did not work, so the old version is going back now."; "$HERE/rollback.sh"; exit 1; }
trap undo ERR INT TERM HUP

echo "3. Adding the new styles and scripts beside the old ones"
find "$HERE/new/config/static" -type f -exec touch {} +
(cd "$HERE/new" && env -i PATH="$PATH" HOME="$HOME" DJANGO_SETTINGS_MODULE=config.settings DJANGO_SECRET_KEY=collectstatic-only \
  DIGINORTH_DATABASE_BACKEND=mysql PUBLIC_BASE_URL=https://diginorth.net STATIC_ROOT="$STATIC" PYTHONDONTWRITEBYTECODE=1 \
  "$PYTHON" manage.py collectstatic --noinput -v1 | tail -1)

echo "4. Adding the engagement tables, then switching the code at once"
touch "$BACKUP/database-changed"
new_manage migrate engage --noinput | tail -2
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$HERE/new/config/" "$LIVE/config/"
(cd "$LIVE" && xargs -r -d '\n' rm -f -- < "$HERE/removed.txt")
kill -HUP "$APP"

echo "5. Starting the ten-minute timer (every kind of email is still switched off)"
if [ -z "${SKIP_TIMER:-}" ]; then
  touch "$BACKUP/timer-installed"
  cp "$HERE/systemd/diginorth-engage.service" "$HERE/systemd/diginorth-engage.timer" "$UNITS/"
  systemctl --user daemon-reload
  systemctl --user enable --now diginorth-engage.timer >/dev/null 2>&1
fi

echo "6. Checking the live site"
good=
for try in $(seq 1 20); do
  sleep 1.5
  # Only the new code has the Engagement page: signed out, it leads to the sign-in page.
  if [ "$(code /dashboard/engagement/)" = 302 ] && shows /healthz/ '^ok$'; then good=1; break; fi
done
[ -n "$good" ] || echo "   the new code did not start"
for address in / /login/; do
  page "$address" >/dev/null || { echo "   $address did not load"; good=; continue; }
  echo "   $address: loads"
done
for address in /dashboard/ /dashboard/mail/ /dashboard/guide/ /dashboard/projects/join/ /insights/; do
  [ "$(code "$address")" = 302 ] || { echo "   $address did not answer"; good=; }
done
[ "$(code /go/stop/not-a-real-link/)" = 404 ] || { echo "   the stop-email page did not answer"; good=; }
NAMES='"(css/engage\.css|js/engage\.js|css/guide\.css|js/guide\.js|css/dashboard\.css|js/dashboard\.js)": '
for file in $(grep -oE "$NAMES\"[^\"]+\"" "$STATIC/staticfiles.json" | cut -d'"' -f4); do
  [ "$(code "/static/$file")" = 200 ] || { echo "   missing: /static/$file"; good=; }
done
[ "$(grep -oE "$NAMES" "$STATIC/staticfiles.json" | wc -l)" -ge 6 ] || { echo "   the new styles and scripts are not listed"; good=; }
new_manage showmigrations engage | grep -q '\[X\] 0002_guidance' || { echo "   the engagement tables are missing"; good=; }
old_manage check >/dev/null || { echo "   the live code does not pass its own check"; good=; }
if [ -z "${SKIP_TIMER:-}" ]; then
  systemctl --user is-active --quiet diginorth-engage.timer || { echo "   the timer is not running"; good=; }
  # One run now: with every kind switched off it writes nothing and has nothing to send.
  systemctl --user start diginorth-engage.service || { echo "   the timer's job failed"; good=; }
  journalctl --user -u diginorth-engage.service -n 5 --no-pager 2>/dev/null | grep -q "Emails sent: 0" || echo "   (could not read the job's output; check it with: journalctl --user -u diginorth-engage.service)"
fi
[ -n "$good" ] || undo

trap - ERR INT TERM HUP
echo "The engagement update is live, with every kind of email switched off. Backup: $BACKUP"
