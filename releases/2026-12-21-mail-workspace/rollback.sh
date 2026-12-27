#!/bin/bash
# Put back what was live before go-live.sh ran: the code, the styles list, the timer and the database tables.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
STATIC=${STATIC:-/mnt/storage/static/diginorth}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
BACKUP=$(readlink -f "$HERE/latest-backup")
[ -d "$BACKUP/config" ] || { echo "No backup found."; exit 1; }
# Undo only what this package did. Later work on the live site (for example the CRM tables of migrations 0017 to 0019) would be lost.
diff -rq -x __pycache__ -x '*.pyc' "$HERE/new/config" "$LIVE/config" >/dev/null \
  || { echo "STOPPED: the live site was changed after the new mail went live. Undoing now would remove those changes too. Nothing was changed."; exit 1; }
problems=0

# 1. No more sending from the queue.
if [ -f "$HOME/.config/systemd/user/diginorth-mail-queue.timer" ]; then
  systemctl --user disable --now diginorth-mail-queue.timer 2>/dev/null
  systemctl --user stop diginorth-mail-queue.service 2>/dev/null
  rm -f "$HOME/.config/systemd/user/diginorth-mail-queue.timer" "$HOME/.config/systemd/user/diginorth-mail-queue.service"
  systemctl --user daemon-reload
  echo "Timer removed."
fi

# 2. The old code first: it still works while the new columns exist; the new code would not work without them.
cp "$BACKUP/staticfiles.json" "$STATIC/staticfiles.json" || problems=1
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$BACKUP/config/" "$LIVE/config/" || problems=1
(cd "$LIVE" && xargs -d '\n' rm -f -- < "$HERE/added.txt"
  xargs -d '\n' -n1 dirname < "$HERE/added.txt" | sort -ru | while read -r folder; do
    [ -e "$BACKUP/$folder" ] || { rm -rf -- "$folder/__pycache__"; rmdir --ignore-fail-on-non-empty -- "$folder" 2>/dev/null || true; }
  done)
APP=$(if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi)
# If the app is not running at this moment, the system starts it again by itself with the old version.
if [ "${APP:-0}" -gt 1 ] && kill -0 "$APP" 2>/dev/null; then kill -HUP "$APP"; fi
echo "The old code is back."

# 3. Then the database, only if go-live.sh changed it. Saved templates and signatures are kept in a file first.
if [ -f "$BACKUP/database-changed" ]; then
  sleep 3
  run() { PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$HERE/live-manage.py" "$@"; }
  if run showmigrations operations | grep -q '\[X\] 0016_mail_workspace'; then
    run dumpdata operations.MailTemplate operations.MailSnippet --output "$BACKUP/templates-and-signatures.json" \
      && echo "Saved templates and signatures: $BACKUP/templates-and-signatures.json"
    if run migrate operations 0015 --noinput | tail -1; then
      rm -f "$BACKUP/database-changed"
      echo "The mail tables and columns are removed."
    else
      problems=1
      echo "PROBLEM: the database change could not be undone. The old code runs, but new messages may not save until it is."
      echo "Run: $PYTHON $HERE/live-manage.py migrate operations 0015"
    fi
  else
    rm -f "$BACKUP/database-changed"
  fi
fi
[ "$problems" = 0 ] && echo "The old version is back." || { echo "The old version is back, with the problems listed above."; exit 1; }
