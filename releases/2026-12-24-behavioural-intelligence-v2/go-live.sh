#!/bin/bash
# Put Behavioural Intelligence v2 live on diginorth.net: the management dashboard at /dashboard/intelligence/ (13
# sections and the read-only assistant), reached from the Behaviour and Engagement pages. Management only.
#
# Nothing is emailed by this script and no member record is changed. The assistant opens in reports mode: the AI model
# stays off until the anthropic package and a key are added in a separate, approved step. The reply promise stays off.
# The database step only ADDS two tables and nine columns on the research register; the new columns have database
# defaults, so the old code keeps working with them. It changes nothing until the first checks pass and keeps a backup
# of the code. If a check fails it puts the old version back by itself. Undo at any time with rollback.sh.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
STATIC=${STATIC:-/mnt/storage/static/diginorth}
SITE=${SITE:-http://127.0.0.1:8163}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
server() { if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi; }
page() { curl -sf -m 20 -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
shows() { local html; html=$(page "$1") && grep -q -- "$2" <<<"$html"; }
code() { curl -s -m 20 -o /dev/null -w '%{http_code}' -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
new_manage() { PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$HERE/live-manage.py" "$@"; }
old_manage() { (cd "$LIVE" && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" manage.py "$@"); }
stop() { echo "STOPPED: $1 Nothing was changed."; exit 1; }

echo "1. Checking that it is safe to start"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$LIVE/config" \
  || stop "The live files listed above have changed since this was built. Merge those changes into new/config and copy them into original/config first."
APP=$(server)
[ "${APP:-0}" -gt 1 ] && kill -0 "$APP" || stop "The DigiNorth service is not running."
[ -w "$STATIC/staticfiles.json" ] || stop "The folder for styles and pictures cannot be written to."
new_manage check >/dev/null || stop "The new code does not start with the live settings."
# Reads the database's list of changes; writes nothing.
PLAN=$(new_manage migrate --plan) || stop "The database could not be read."
WAITING=$( { grep -E '^[a-z_]+\.[0-9]{4}_' <<<"$PLAN" || true; } | cut -d' ' -f1 | sort | tr '\n' ' ')
# Either the one change is waiting, or it is already there (an earlier undo kept it).
[ "$WAITING" = "behaviour.0002_bi_v2 " ] || [ -z "$WAITING" ] \
  || { echo "$PLAN"; stop "The database is not waiting for exactly the one change in this update (listed above)."; }

BACKUP="$HERE/backup-$(date +%Y%m%d-%H%M%S)"
echo "2. Keeping a backup in $BACKUP"
mkdir "$BACKUP"
cp -a "$LIVE/config" "$BACKUP/config"
cp "$STATIC/staticfiles.json" "$BACKUP/staticfiles.json"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$BACKUP/config" || stop "The code backup is not complete."
ln -sfn "$BACKUP" "$HERE/latest-backup"
undo() { trap - ERR INT TERM HUP; echo "That did not work, so the old version is going back now."; FORCE=1 "$HERE/rollback.sh"; exit 1; }
trap undo ERR INT TERM HUP

echo "3. Adding the new styles, scripts and fonts beside the old ones"
find "$HERE/new/config/static" -type f -exec touch {} +
(cd "$HERE/new" && env -i PATH="$PATH" HOME="$HOME" DJANGO_SETTINGS_MODULE=config.settings DJANGO_SECRET_KEY=collectstatic-only \
  DIGINORTH_DATABASE_BACKEND=mysql PUBLIC_BASE_URL=https://diginorth.net STATIC_ROOT="$STATIC" PYTHONDONTWRITEBYTECODE=1 \
  "$PYTHON" manage.py collectstatic --noinput -v1 | tail -1)

echo "4. Adding the new tables and columns, then switching the code at once"
touch "$BACKUP/database-changed"   # so UNDO_DATABASE=1 can remove them later, also when an earlier undo kept them
if [ -n "$WAITING" ]; then
  new_manage migrate behaviour --noinput | tail -1
else
  echo "   the new tables and columns are already there (kept by an earlier undo)"
fi
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$HERE/new/config/" "$LIVE/config/"
kill -HUP "$APP"

echo "5. Checking the live site"
good=
for try in $(seq 1 20); do
  sleep 1.5
  # Only the new code has the dashboard (signed out it sends people to sign in; the old code answers 404).
  if [ "$(code /dashboard/intelligence/)" = 302 ] && shows /healthz/ '^ok$'; then good=1; break; fi
done
[ -n "$good" ] || echo "   the new code did not start"
for address in / /login/ /login/reset/ /login/link/; do
  page "$address" >/dev/null || { echo "   $address did not load"; good=; continue; }
  echo "   $address: loads"
done
for address in /dashboard/ /dashboard/community/ /dashboard/engagement/ /dashboard/behaviour/ /dashboard/intelligence/ \
               /dashboard/intelligence/follow/ /dashboard/intelligence/api/data/ /dashboard/engagement/replies/ \
               /dashboard/portfolio/ /notifications/ /dashboard/mail/; do
  [ "$(code "$address")" = 302 ] || { echo "   $address did not answer"; good=; }
done
NAMES='"(behaviour/bi\.css|behaviour/bi\.js|behaviour/bi-assistant\.js|behaviour/bi-icons\.js|behaviour/fonts/onest\.woff2|behaviour/fonts/archivo\.woff2)": '
for file in $(grep -oE "$NAMES\"[^\"]+\"" "$STATIC/staticfiles.json" | cut -d'"' -f4); do
  [ "$(code "/static/$file")" = 200 ] || { echo "   missing: /static/$file"; good=; }
done
[ "$(grep -oE "$NAMES" "$STATIC/staticfiles.json" | wc -l)" -ge 6 ] || { echo "   the new styles, scripts and fonts are not listed"; good=; }
new_manage showmigrations behaviour | grep -q '\[X\] 0002_bi_v2' || { echo "   the new tables and columns were not added"; good=; }
old_manage check >/dev/null || { echo "   the live code does not pass its own check"; good=; }
diff -rq -x __pycache__ -x '*.pyc' "$HERE/new/config" "$LIVE/config" >/dev/null || { echo "   the live code is not the new code"; good=; }
[ -n "$good" ] || undo

trap - ERR INT TERM HUP
echo "Behavioural Intelligence v2 is live at /dashboard/intelligence/ (management only). The assistant is in reports mode. Backup: $BACKUP"
