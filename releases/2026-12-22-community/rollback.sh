#!/bin/bash
# Put back what was live before go-live.sh ran: the code, the styles list and the database.
# The community tables are removed last; everything in them (posts, replies, cheers, challenges, directory choices)
# is first written to community.json in the backup folder. Engagement records from before stay as they are.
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

# 1. The old code. It runs fine while the community tables exist; the new code would not run without them.
cp "$BACKUP/staticfiles.json" "$STATIC/staticfiles.json" || problems=1
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$BACKUP/config/" "$LIVE/config/" || problems=1
(cd "$LIVE" && xargs -r -d '\n' rm -f -- < "$HERE/added.txt")
APP=$(if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi)
# If the app is not running at this moment, the system starts it again by itself with the old version.
if [ "${APP:-0}" -gt 1 ] && kill -0 "$APP" 2>/dev/null; then kill -HUP "$APP"; fi
echo "The old code is back."

# 2. Then the database, only if go-live.sh changed it.
if [ -f "$BACKUP/database-changed" ]; then
  sleep 3
  run() { PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$HERE/live-manage.py" "$@"; }
  if run showmigrations engage | grep -q '\[X\] 0003_community'; then
    run dumpdata engage.Challenge engage.Post engage.Comment engage.Cheer engage.DirectoryChoice engage.Opening --output "$BACKUP/community.json" \
      && echo "Community records kept in: $BACKUP/community.json"
    if run migrate engage 0002 --noinput | tail -1; then
      rm -f "$BACKUP/database-changed"
      echo "The community tables are removed."
    else
      problems=1
      echo "PROBLEM: the community tables could not be removed. The old code runs without them, so the site works."
      echo "To remove them later run: $PYTHON $HERE/live-manage.py migrate engage 0002"
    fi
  else
    rm -f "$BACKUP/database-changed"
  fi
fi
[ "$problems" = 0 ] && echo "The old version is back." || { echo "The old version is back, with the problems listed above."; exit 1; }
