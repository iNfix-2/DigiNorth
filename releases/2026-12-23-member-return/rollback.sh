#!/bin/bash
# Put back the code that was live before go-live.sh ran, and its styles list.
#
# The new tables and empty columns STAY by default: they hold members' Week 1 drafts, answers and portfolio entries,
# and the old code works with them in place. To remove them too (this deletes that member data), run:
#   UNDO_DATABASE=1 ./rollback.sh
# Task wording, starter questions and email switches changed by member-return-data.py are not touched here.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
STATIC=${STATIC:-/mnt/storage/static/diginorth}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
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

# 1. The old code.
cp "$BACKUP/staticfiles.json" "$STATIC/staticfiles.json" || problems=1
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$BACKUP/config/" "$LIVE/config/" || problems=1
(cd "$LIVE" && xargs -r -d '\n' rm -f -- < "$HERE/added.txt")
APP=$(if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi)
# If the app is not running at this moment, the system starts it again by itself with the old version.
if [ "${APP:-0}" -gt 1 ] && kill -0 "$APP" 2>/dev/null; then kill -HUP "$APP"; fi
echo "The old code is back."

# 2. The database: only on request, because it deletes what members wrote with the new pages.
if [ -f "$BACKUP/database-changed" ]; then
  if [ "${UNDO_DATABASE:-0}" = 1 ]; then
    sleep 3
    if PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$HERE/live-manage.py" migrate engage 0005 --noinput | tail -1 \
       && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$HERE/live-manage.py" migrate accounts 0003 --noinput | tail -1; then
      rm -f "$BACKUP/database-changed"
      echo "The new tables were removed."
    else
      problems=1
      echo "PROBLEM: the new tables could not all be removed. The old code runs fine with them, so the site works."
    fi
  else
    echo "The new tables were kept (members' drafts and answers are in them). UNDO_DATABASE=1 removes them."
  fi
fi
[ "$problems" = 0 ] && echo "The old version is back." || { echo "The old version is back, with the problems listed above."; exit 1; }
