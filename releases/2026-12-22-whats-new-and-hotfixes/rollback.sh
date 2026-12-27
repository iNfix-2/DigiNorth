#!/bin/bash
# Put back what was live before go-live.sh ran: the code, the styles list and the database note.
# Activity emails already sent stay in the records; with the old code they are simply no longer written.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
STATIC=${STATIC:-/mnt/storage/static/diginorth}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
BACKUP=$(readlink -f "$HERE/latest-backup")
[ -d "$BACKUP/config" ] || { echo "No backup found."; exit 1; }
# Undo only what this package did. If the live code was changed after it went live, undoing would remove that work too.
diff -rq -x __pycache__ -x '*.pyc' "$HERE/new/config" "$LIVE/config" >/dev/null \
  || { echo "STOPPED: the live site was changed after this went live. Undoing now would remove those changes too. Nothing was changed."; exit 1; }
problems=0

# 1. The old code.
cp "$BACKUP/staticfiles.json" "$STATIC/staticfiles.json" || problems=1
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$BACKUP/config/" "$LIVE/config/" || problems=1
(cd "$LIVE" && xargs -r -d '\n' rm -f -- < "$HERE/added.txt")
APP=$(if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi)
# If the app is not running at this moment, the system starts it again by itself with the old version.
if [ "${APP:-0}" -gt 1 ] && kill -0 "$APP" 2>/dev/null; then kill -HUP "$APP"; fi
echo "The old code is back."

# 2. Then the database note, only if go-live.sh changed it. It only adds a choice to a list, so no table changes.
if [ -f "$BACKUP/database-changed" ]; then
  sleep 3
  if PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$HERE/live-manage.py" migrate engage 0004 --noinput | tail -1; then
    rm -f "$BACKUP/database-changed"
  else
    problems=1
    echo "PROBLEM: the database note could not be undone. The old code runs fine with it, so the site works."
  fi
fi
[ "$problems" = 0 ] && echo "The old version is back." || { echo "The old version is back, with the problems listed above."; exit 1; }
