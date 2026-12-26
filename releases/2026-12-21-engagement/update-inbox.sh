#!/usr/bin/env bash
# Puts the "incoming mail keeps its design" update live. Code only: no database changes, no styles or scripts.
# Undo: ./undo-inbox.sh (puts back the code from the backup this makes).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
SITE=${SITE:-http://127.0.0.1:8163}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
server() { if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi; }
page() { curl -sf -m 20 -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
code() { curl -s -m 20 -o /dev/null -w '%{http_code}' -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
new_manage() { PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$HERE/live-manage.py" "$@"; }
old_manage() { (cd "$LIVE" && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" manage.py "$@"); }
stop() { echo "STOPPED: $1 Nothing was changed."; exit 1; }

echo "1. Checking that it is safe to start"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$LIVE/config" \
  || stop "The live files listed above have changed since this was built."
APP=$(server)
[ "${APP:-0}" -gt 1 ] && kill -0 "$APP" || stop "The DigiNorth service is not running."
new_manage check >/dev/null || stop "The new code does not start with the live settings."
PLAN=$(new_manage migrate --plan) || stop "The database could not be read."
grep -qE '^[a-z_]+\.[0-9]{4}_' <<<"$PLAN" && { echo "$PLAN"; stop "The database is waiting for changes this update does not expect."; }
CHANGED=$(diff -rq -x __pycache__ -x '*.pyc' -x 'dev.sqlite3' "$HERE/original/config" "$HERE/new/config" || true)
grep -q "static" <<<"$CHANGED" && stop "This update was meant to change no styles or scripts."

BACKUP="$HERE/backup-inbox-$(date +%Y%m%d-%H%M%S)"
echo "2. Keeping a backup in $BACKUP"
mkdir "$BACKUP"
cp -a "$LIVE/config" "$BACKUP/config"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$BACKUP/config" || stop "The code backup is not complete."
ln -sfn "$BACKUP" "$HERE/latest-inbox-backup"
undo() {
  trap - ERR INT TERM HUP
  echo "That did not work, so the old code is going back now."
  rsync -a --checksum --delete --exclude __pycache__ --exclude '*.pyc' "$BACKUP/config/" "$LIVE/config/"
  kill -HUP "$(server)"
  sleep 4
  echo "Old code restored: /healthz/ says $(page /healthz/ || echo nothing)"
  exit 1
}
trap undo ERR INT TERM HUP

echo "3. Switching the code"
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' --exclude dev.sqlite3 "$HERE/new/config/" "$LIVE/config/"
kill -HUP "$APP"

echo "4. Checking the live site"
good=
for try in $(seq 1 20); do
  sleep 1.5
  if [ "$(page /healthz/)" = ok ]; then good=1; break; fi
done
[ -n "$good" ] || echo "   the new code did not start"
for address in / /login/; do
  page "$address" >/dev/null || { echo "   $address did not load"; good=; continue; }
  echo "   $address: loads"
done
for address in /dashboard/ /dashboard/mail/ /dashboard/engagement/ /dashboard/projects/join/ /insights/; do
  [ "$(code "$address")" = 302 ] || { echo "   $address did not answer"; good=; }
done
old_manage check >/dev/null || { echo "   the live code does not pass its own check"; good=; }
diff -rq -x __pycache__ -x '*.pyc' -x dev.sqlite3 "$HERE/new/config" "$LIVE/config" >/dev/null || { echo "   the live code is not the new code"; good=; }
[ -n "$good" ] || undo

trap - ERR INT TERM HUP
echo "The inbox design update is live. Backup: $BACKUP"
echo "Next: give older inbox mail its design with: $PYTHON $LIVE/manage.py fill_inbox_designs --dry-run, then without --dry-run"
