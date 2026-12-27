#!/bin/bash
# Put back what was live before go-live.sh ran: the code, the styles list, the timer and the database.
# The engagement tables are removed last; everything in them (visit times, emails written, switches, project openings
# and join requests) is first written to engage.json in the backup folder.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
STATIC=${STATIC:-/mnt/storage/static/diginorth}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
UNITS=${UNITS:-$HOME/.config/systemd/user}
BACKUP=$(readlink -f "$HERE/latest-backup")
[ -d "$BACKUP/config" ] || { echo "No backup found."; exit 1; }
# Undo only what this package did. If the live code was changed after it went live, undoing would remove that work too.
diff -rq -x __pycache__ -x '*.pyc' "$HERE/new/config" "$LIVE/config" >/dev/null \
  || { echo "STOPPED: the live site was changed after this went live. Undoing now would remove those changes too. Nothing was changed."; exit 1; }
problems=0

# 1. Stop the timer first, so nothing is written or sent while the code changes.
if [ -f "$BACKUP/timer-installed" ]; then
  systemctl --user disable --now diginorth-engage.timer >/dev/null 2>&1
  rm -f "$UNITS/diginorth-engage.service" "$UNITS/diginorth-engage.timer"
  systemctl --user daemon-reload && rm -f "$BACKUP/timer-installed" && echo "The timer is stopped and removed." || problems=1
fi

# 2. The old code: it runs fine while the engagement tables exist; the new code would not run without them.
cp "$BACKUP/staticfiles.json" "$STATIC/staticfiles.json" || problems=1
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$BACKUP/config/" "$LIVE/config/" || problems=1
(cd "$LIVE" && xargs -r -d '\n' rm -f -- < "$HERE/added.txt"
  for folder in config/engage/management/commands config/engage/management config/engage/migrations config/engage/templatetags config/engage config/templates/engage; do
    [ -e "$BACKUP/$folder" ] || { rm -rf -- "$folder/__pycache__"; rmdir -- "$folder" 2>/dev/null || true; }
  done)
APP=$(if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi)
# If the app is not running at this moment, the system starts it again by itself with the old version.
if [ "${APP:-0}" -gt 1 ] && kill -0 "$APP" 2>/dev/null; then kill -HUP "$APP"; fi
echo "The old code is back."

# 3. Then the database, only if go-live.sh changed it.
if [ -f "$BACKUP/database-changed" ]; then
  sleep 3
  run() { PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$HERE/live-manage.py" "$@"; }
  if run showmigrations engage | grep -q '\[X\]'; then
    run dumpdata engage --output "$BACKUP/engage.json" && echo "Engagement records kept in: $BACKUP/engage.json"
    if run migrate engage zero --noinput | tail -1; then
      rm -f "$BACKUP/database-changed"
      echo "The engagement tables are removed."
    else
      problems=1
      echo "PROBLEM: the engagement tables could not be removed. The old code runs without them, so the site works."
      echo "To remove them later run: $PYTHON $HERE/live-manage.py migrate engage zero"
    fi
  else
    rm -f "$BACKUP/database-changed"
  fi
fi
[ "$problems" = 0 ] && echo "The old version is back." || { echo "The old version is back, with the problems listed above."; exit 1; }
