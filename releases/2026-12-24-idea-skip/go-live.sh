#!/bin/bash
# Put the "skip the idea step" change live on diginorth.net. Not everyone has an idea when they apply:
#  - the application's idea step gets "No idea yet? Skip for now" (they can share one later from My ideas);
#  - the idea proposal PDF on the last step becomes optional, and is not asked for when the idea step was skipped;
#  - staff see "Not yet" in place of the idea, and are not asked to score an idea that was not given.
#
# This update has NO database change, NO settings change and NO data script. Nothing is emailed by this script, and the
# mail queue, application mail and engagement timers are not touched. Drafts people have already saved keep working.
# It changes nothing until the first checks pass, and it keeps a backup of the code and of the styles list. If a check
# after the switch fails, it puts the old version back by itself. Undo at any time with rollback.sh.
#
# Rehearse it on a copy first:  LIVE=/copy STATIC=/copy/static SITE=http://127.0.0.1:PORT PYTHON=... SERVER_PID_FILE=... ./go-live.sh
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
  || stop "The live files listed above have changed since this was built. Merge those changes into new/config and original/config first."
APP=$(server)
[ "${APP:-0}" -gt 1 ] && kill -0 "$APP" || stop "The DigiNorth service is not running."
[ -w "$STATIC/staticfiles.json" ] || stop "The folder for styles and pictures cannot be written to."
# This update adds no database change: the new code has exactly the old code's migration files.
diff -rq <(cd "$HERE/original/config" && find . -path '*/migrations/*.py' | sort) <(cd "$HERE/new/config" && find . -path '*/migrations/*.py' | sort) >/dev/null \
  || stop "The new code has a database change this script does not expect."
new_manage check >/dev/null || stop "The new code does not start with the live settings."
# Reads the database's list of changes; writes nothing.
PLAN=$(new_manage migrate --plan) || stop "The database could not be read."
grep -q "No planned migration operations" <<<"$PLAN" || { echo "$PLAN"; stop "The database is waiting for a change (listed above). This update needs none."; }

BACKUP="$HERE/backup-$(date +%Y%m%d-%H%M%S)"
echo "2. Keeping a backup in $BACKUP"
mkdir "$BACKUP"
cp -a "$LIVE/config" "$BACKUP/config"
cp "$STATIC/staticfiles.json" "$BACKUP/staticfiles.json"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$BACKUP/config" || stop "The code backup is not complete."
ln -sfn "$BACKUP" "$HERE/latest-backup"
undo() { trap - ERR INT TERM HUP; echo "That did not work, so the old version is going back now."; FORCE=1 "$HERE/rollback.sh"; exit 1; }
trap undo ERR INT TERM HUP

echo "3. Adding the new styles beside the old ones"
find "$HERE/new/config/static" -type f -exec touch {} +
(cd "$HERE/new" && env -i PATH="$PATH" HOME="$HOME" DJANGO_SETTINGS_MODULE=config.settings DJANGO_SECRET_KEY=collectstatic-only \
  DIGINORTH_DATABASE_BACKEND=mysql PUBLIC_BASE_URL=https://diginorth.net STATIC_ROOT="$STATIC" PYTHONDONTWRITEBYTECODE=1 \
  "$PYTHON" manage.py collectstatic --noinput -v1 | tail -1)

echo "4. Switching the code at once"
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$HERE/new/config/" "$LIVE/config/"
kill -HUP "$APP"

echo "5. Checking the live site"
# The new application styles, by the name in the new styles list. Only the new code's pages ask for them.
PORTAL=$(grep -oE '"css/portal\.css": "[^"]+"' "$STATIC/staticfiles.json" | cut -d'"' -f4)
grep -q "idea-later" "$STATIC/$PORTAL" 2>/dev/null || { echo "   the new application styles are missing"; undo; }
good=
for try in $(seq 1 20); do
  sleep 1.5
  if shows /join/ "/static/$PORTAL" && shows /healthz/ '^ok$'; then good=1; break; fi
done
[ -n "$good" ] || echo "   the new code did not start"
for address in / /join/ /login/ /login/reset/; do
  page "$address" >/dev/null || { echo "   $address did not load"; good=; continue; }
  echo "   $address: loads"
done
[ "$(code "/static/$PORTAL")" = 200 ] || { echo "   missing: /static/$PORTAL"; good=; }
shows /login/ 'data-layout="card"' || { echo "   the sign-in card is gone"; good=; }
# Signed out, the application steps and the member pages still send you to sign in (302).
for address in /join/apply/idea/ /join/apply/review/ /dashboard/application/ /dashboard/ /work/ /meetings/ /dashboard/projects/join/ \
               /dashboard/community/ /dashboard/mail/ /people/community-applications/; do
  [ "$(code "$address")" = 302 ] || { echo "   $address did not answer"; good=; }
done
old_manage check >/dev/null || { echo "   the live code does not pass its own check"; good=; }
diff -rq -x __pycache__ -x '*.pyc' "$HERE/new/config" "$LIVE/config" >/dev/null || { echo "   the live code is not the new code"; good=; }
[ -n "$good" ] || undo

trap - ERR INT TERM HUP
echo "Skipping the idea step is live. No database, settings or member data changed and nothing was emailed. Backup: $BACKUP"
