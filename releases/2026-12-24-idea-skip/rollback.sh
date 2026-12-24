#!/bin/bash
# Put back the code that was live before go-live.sh ran, and its styles list.
#
# The idea-skip change altered no database table and no settings. Undoing puts the old code back (the idea step and the
# idea proposal PDF are required again) and reopens the idea step for anyone who skipped it and has not sent yet, because
# the old code needs an idea before it can send. Their other answers stay. Applications already sent are kept as they are.
#
# Releases tonight, newest first: this one, ../Diginorth-signin, ../Diginorth-member-design. Undo them in that order.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
STATIC=${STATIC:-/mnt/storage/static/diginorth}
BACKUP=$(readlink -f "$HERE/latest-backup")
[ -d "$BACKUP/config" ] && [ -f "$BACKUP/staticfiles.json" ] || { echo "No backup found."; exit 1; }
# Undo only what this package did. If the live code was changed after it went live, undoing would remove that work too.
# go-live.sh skips this check (FORCE=1) when it undoes its own failed attempt.
if [ "${FORCE:-0}" != 1 ] \
   && ! diff -rq -x __pycache__ -x '*.pyc' "$HERE/new/config" "$LIVE/config" >/dev/null \
   && ! diff -rq -x __pycache__ -x '*.pyc' "$BACKUP/config" "$LIVE/config" >/dev/null; then
  echo "STOPPED: the live site was changed after this went live. Undoing now would remove those changes too. Nothing was changed."
  exit 1
fi
problems=0

cp "$BACKUP/staticfiles.json" "$STATIC/staticfiles.json" || problems=1
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$BACKUP/config/" "$LIVE/config/" || problems=1
# The files this update added, then their folders once they are empty (deepest first).
(cd "$LIVE" && xargs -r -d '\n' rm -f -- < "$HERE/added.txt")
(cd "$LIVE" && sort -r "$HERE/added-dirs.txt" | while read -r folder; do
  [ -d "$folder" ] || continue
  rm -rf -- "$folder/__pycache__"
  rmdir -- "$folder" 2>/dev/null || { echo "   kept $folder: it has files this update did not add"; }
done)
# Anyone who skipped the idea step while it was live and has not sent yet: the old code would ask them for a PDF and then
# fail to save an idea that is not there. Their idea step opens again; their other answers stay. Sent applications are kept.
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
(cd "$LIVE" && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" manage.py shell -c "
from config.people.models import ApplicantIntake
opened = 0
for row in ApplicantIntake.objects.filter(application__isnull=True):
    if row.draft.get('idea') == {'later': True}:
        row.draft.pop('idea')
        row.confirmed = [step for step in row.confirmed if step != 'idea']
        row.save(update_fields=['draft', 'confirmed'])
        opened += 1
print(f'   idea steps opened again for people who skipped and have not sent yet: {opened}')
" 2>&1 | grep "idea steps opened") || { echo "PROBLEM: the skipped idea steps were not opened again."; problems=1; }
APP=$(if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi)
# If the app is not running at this moment, the system starts it again by itself with the old version.
if [ "${APP:-0}" -gt 1 ] && kill -0 "$APP" 2>/dev/null; then kill -HUP "$APP"; fi
# The new styles and pictures stay in the static folder, unused: the restored list no longer points to them.
diff -rq -x __pycache__ -x '*.pyc' "$BACKUP/config" "$LIVE/config" >/dev/null || { echo "PROBLEM: the live code is not the same as the backup."; problems=1; }
[ "$problems" = 0 ] && echo "The idea step is required again. Nothing else changed." || { echo "The old version is back, with the problems listed above."; exit 1; }
