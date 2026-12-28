#!/bin/bash
# Put "the app draws the website" (stage 1 and 2 of web parity, 28 Dec) live on diginorth.net.
# Code only: no database change, no styles, nothing is emailed, no member record is changed, no switch is changed.
#   - The phone app may say what it can draw (header X-DN-Supports). Builds already in Google Play and the App Store
#     send nothing and get exactly what they get today. Only a new build, made from DNExpo branch feature/web-parity,
#     gets the website's Home and the one-sentence first step, the hello and About you on it.
#   - Website fix: "Share part 1 in Community" now works for the one-sentence first step (it refused it before).
#     Nobody had hit it yet: no first step was saved between the plan going live and this package being built.
#   - About you on the website saves through the same code as the app (no change in what it does).
# It changes nothing until the first checks pass and keeps a backup of the code. If a check fails it puts the old
# version back by itself. Undo with rollback.sh.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
SITE=${SITE:-http://127.0.0.1:8163}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
server() { if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi; }
page() { curl -sf -m 20 -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
shows() { local html; html=$(page "$1") && grep -q -- "$2" <<<"$html"; }
code() { curl -s -m 20 -o /dev/null -w '%{http_code}' -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
# A phone request with no sign-in: refused before anything is read or written. The old code doesn't know the route (404);
# the new code knows it and asks for a sign-in (401).
probe() { curl -s -m 20 -o /dev/null -w '%{http_code}' -X POST -H "Content-Type: application/json" -d '{}' \
  -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE/api/mobile/v1/home/hello-skip"; }
new_manage() { PYTHONDONTWRITEBYTECODE=1 "$PYTHON" -W ignore::FutureWarning "$HERE/live-manage.py" "$@"; }
old_manage() { (cd "$LIVE" && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" -W ignore::FutureWarning manage.py "$@"); }
stop() { echo "STOPPED: $1 Nothing was changed."; exit 1; }

echo "1. Checking that it is safe to start"
if ! diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$LIVE/config" >/dev/null; then
  diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$LIVE/config" || true
  stop "The live files listed above have changed since this was built. Merge those changes into new/config and copy them into original/config first."
fi
APP=$(server)
[ "${APP:-0}" -gt 1 ] && kill -0 "$APP" || stop "The DigiNorth service is not running."
new_manage check >/dev/null || stop "The new code does not start with the live settings."
# Reads the database's list of changes; writes nothing. This update needs none, and none may be waiting.
PLAN=$(new_manage migrate --plan) || stop "The database could not be read."
grep -qE '^[a-z_]+\.[0-9]{4}_' <<<"$PLAN" && { echo "$PLAN"; stop "A database change is waiting (listed above). This update has none, so it does not start."; }

BACKUP="$HERE/backup-$(date +%Y%m%d-%H%M%S)"
echo "2. Keeping a backup in $BACKUP"
mkdir "$BACKUP"
cp -a "$LIVE/config" "$BACKUP/config"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$BACKUP/config" || stop "The code backup is not complete."
ln -sfn "$(basename "$BACKUP")" "$HERE/latest-backup"
undo() { trap - ERR INT TERM HUP; echo "That did not work, so the old version is going back now."; FORCE=1 "$HERE/rollback.sh"; exit 1; }
trap undo ERR INT TERM HUP

echo "3. Switching the code"
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$HERE/new/config/" "$LIVE/config/"
OLD_WORKERS=$(pgrep -P "$APP" | sort | tr '\n' ' ')
kill -HUP "$APP"

echo "4. Checking the live site"
good=
for try in $(seq 1 40); do
  sleep 1.5
  NOW=$(pgrep -P "$APP" | sort | tr '\n' ' ')
  stale=
  for pid in $OLD_WORKERS; do grep -qw "$pid" <<<"$NOW" && stale=1; done
  # Every old worker has been replaced, so every answer now comes from the new code.
  if [ -z "$stale" ] && [ -n "$NOW" ] && shows /healthz/ '^ok$'; then good=1; break; fi
done
[ -n "$good" ] || echo "   the new code did not start"
for address in / /login/ /join/; do
  page "$address" >/dev/null || { echo "   $address did not load"; good=; continue; }
  echo "   $address: loads"
done
for address in /dashboard/ /dashboard/community/ /dashboard/learn/ /dashboard/projects/join/ /notifications/; do
  [ "$(code "$address")" = 302 ] || { echo "   $address did not answer"; good=; }
done
[ "$(code /api/mobile/v1/me)" = 401 ] && echo "   phone app API: answers" || { echo "   the phone app API did not answer"; good=; }
[ "$(probe)" = 401 ] && echo "   phone app API: has the new Home routes" || { echo "   the phone app API is not the new code"; good=; }
old_manage check >/dev/null || { echo "   the live code does not pass its own check"; good=; }
diff -rq -x __pycache__ -x '*.pyc' "$HERE/new/config" "$LIVE/config" >/dev/null || { echo "   the live code is not the new code"; good=; }
[ -n "$good" ] || undo

trap - ERR INT TERM HUP
echo "Web parity for the phone app is live. Builds in the stores are unchanged until a new build is published. Backup: $BACKUP"
