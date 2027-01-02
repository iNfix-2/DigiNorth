#!/bin/bash
# Put "Projects the website's way in the phone app" (stage 4 of web parity, 28 Dec) live on diginorth.net.
# Code only: no database change, no styles, nothing is emailed, no member record is changed, no switch is changed.
#   - A new app build (DNExpo branch feature/projects-parity) that says it can draw them gets the website's Projects:
#     the tabs (All projects, For you, My teams, Saved) and tiles, Projects you lead, Start a project, and a project's
#     own page with the team space (to-dos, team updates, inviting a member by name, links), one-tap Ask to join with
#     an optional note, Save for later and Not for me, in the website's words. Builds already in Google Play and the
#     App Store keep today's project list.
#   - Starting a project from the app follows the same rules as the website: the project_start switch (on), the
#     daily limit, and the DigiNorth team's quick look before it is listed for everyone.
#   - The website's Projects pages, Start a project, team space and Save / Not for me now run through the same code
#     as the app (no change in what they do).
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
  -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE/api/mobile/v1/projects/1/save"; }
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
for address in /dashboard/ /dashboard/community/ /dashboard/learn/ /dashboard/projects/join/ /dashboard/projects/new/ \
    /dashboard/projects/1/ /notifications/; do
  [ "$(code "$address")" = 302 ] || { echo "   $address did not answer"; good=; }
done
[ "$(code /api/mobile/v1/me)" = 401 ] && echo "   phone app API: answers" || { echo "   the phone app API did not answer"; good=; }
[ "$(probe)" = 401 ] && echo "   phone app API: has the new Projects routes" || { echo "   the phone app API is not the new code"; good=; }
old_manage check >/dev/null || { echo "   the live code does not pass its own check"; good=; }
diff -rq -x __pycache__ -x '*.pyc' "$HERE/new/config" "$LIVE/config" >/dev/null || { echo "   the live code is not the new code"; good=; }
[ -n "$good" ] || undo

trap - ERR INT TERM HUP
echo "Projects the website's way is live for the phone app. Builds in the stores keep today's project list until a new build is published. Backup: $BACKUP"
