#!/bin/bash
# Put back the code as it was before Projects the website's way went live for the phone app. The two new files are
# removed. This update changed no database, styles or switches, so there is nothing else to take out. Projects started,
# to-dos, invitations, join requests, saves and "Not for me" choices made from the new screens are ordinary records the
# old code already reads and shows on the website; notices already sent stay in people's Notifications.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
BACKUP=$(readlink -f "$HERE/latest-backup")
[ -d "$BACKUP/config" ] || { echo "No backup found."; exit 1; }
# Undo only what this package did. If the live code was changed after it went live, undoing would remove that work too.
# go-live.sh skips this check (FORCE=1) when it undoes its own failed attempt.
if [ "${FORCE:-0}" != 1 ] \
   && ! diff -rq -x __pycache__ -x '*.pyc' "$HERE/new/config" "$LIVE/config" >/dev/null \
   && ! diff -rq -x __pycache__ -x '*.pyc' "$BACKUP/config" "$LIVE/config" >/dev/null; then
  echo "STOPPED: the live site was changed after this went live. Undoing now would remove those changes too. Nothing was changed."
  exit 1
fi
problems=0
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$BACKUP/config/" "$LIVE/config/" || problems=1
(cd "$LIVE" && xargs -r -d '\n' rm -f -- < "$HERE/added.txt") || problems=1
APP=$(if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi)
# If the app is not running at this moment, the system starts it again by itself with the old version.
if [ "${APP:-0}" -gt 1 ] && kill -0 "$APP" 2>/dev/null; then kill -HUP "$APP"; fi
diff -rq -x __pycache__ -x '*.pyc' "$BACKUP/config" "$LIVE/config" >/dev/null || { echo "PROBLEM: the live code is not the backup."; problems=1; }
[ "$problems" = 0 ] && echo "The old version is back." || { echo "The old version is back, with the problems listed above."; exit 1; }
