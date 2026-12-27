#!/bin/bash
# Put back the code that was live before Behavioural Intelligence v2's go-live.sh ran, and its styles list.
#
# The two new tables and the nine new research-register columns STAY by default: they hold the follow-up items and
# their history, which alerts were read, and the register's links between findings, experiments and results. The old
# code works with them in place (the new columns have database defaults). To remove them too, run:
#   UNDO_DATABASE=1 ./rollback.sh
# That deletes the follow-up items and their notes and history, the alert reads, and each register entry's type,
# friction point, owner, test dates, limitations, scope and experiment-to-result link. The entries themselves stay.
# Replies posted from the dashboard are ordinary Community replies and are never removed.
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

# 1. The old code, then the files this update added and their folders once they are empty (deepest first).
cp "$BACKUP/staticfiles.json" "$STATIC/staticfiles.json" || problems=1
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$BACKUP/config/" "$LIVE/config/" || problems=1
(cd "$LIVE" && xargs -r -d '\n' rm -f -- < "$HERE/added.txt")
(cd "$LIVE" && sort -r "$HERE/added-dirs.txt" | while read -r folder; do
  [ -d "$folder" ] || continue
  rm -rf -- "$folder/__pycache__"
  rmdir -- "$folder" 2>/dev/null || { echo "   kept $folder: it has files this update did not add"; }
done)
APP=$(if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi)
# If the app is not running at this moment, the system starts it again by itself with the old version.
if [ "${APP:-0}" -gt 1 ] && kill -0 "$APP" 2>/dev/null; then kill -HUP "$APP"; fi
echo "The old code is back."

# 2. The database: only on request. Uses the package's code (the old code no longer knows these tables).
if [ -f "$BACKUP/database-changed" ]; then
  if [ "${UNDO_DATABASE:-0}" = 1 ]; then
    sleep 3
    if PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$HERE/live-manage.py" migrate behaviour 0001 --noinput | tail -1; then
      rm -f "$BACKUP/database-changed"
      echo "The new tables and columns were removed."
    else
      problems=1
      echo "PROBLEM: the new tables and columns could not all be removed. The old code runs fine with them, so the site works."
    fi
  else
    echo "The new tables and columns were kept (follow-ups and register links are in them). UNDO_DATABASE=1 removes them."
  fi
fi
[ "$problems" = 0 ] && echo "The old version is back." || { echo "The old version is back, with the problems listed above."; exit 1; }
