#!/bin/bash
# Put the restyled sign-in pages live on diginorth.net: the approved design's centred card (Design_Reference screen 07)
# on sign-in, forgot password, email me a sign-in link, setup link, activation and the other signed-out pages.
# Every way in stays: email and password, Keep me signed in, DigiMail, Email me a sign-in link, Forgot password,
# Get a setup link and Apply to join. Staff and members use the same pages.
#
# This update has NO database change, NO settings change and NO data script. Nothing is emailed by this script, and the
# mail queue, application mail and engagement timers are not touched.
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

echo "3. Adding the new sign-in styles beside the old ones"
find "$HERE/new/config/static" -type f -exec touch {} +
(cd "$HERE/new" && env -i PATH="$PATH" HOME="$HOME" DJANGO_SETTINGS_MODULE=config.settings DJANGO_SECRET_KEY=collectstatic-only \
  DIGINORTH_DATABASE_BACKEND=mysql PUBLIC_BASE_URL=https://diginorth.net STATIC_ROOT="$STATIC" PYTHONDONTWRITEBYTECODE=1 \
  "$PYTHON" manage.py collectstatic --noinput -v1 | tail -1)

echo "4. Switching the code at once"
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$HERE/new/config/" "$LIVE/config/"
kill -HUP "$APP"

echo "5. Checking the live site"
good=
for try in $(seq 1 20); do
  sleep 1.5
  # Only the new code draws the sign-in page as one card.
  if shows /login/ 'data-layout="card"' && shows /healthz/ '^ok$'; then good=1; break; fi
done
[ -n "$good" ] || echo "   the new code did not start"
# Every signed-out page loads as the card, and the sign-in page still offers every way in.
for address in /login/ "/login/?next=/dashboard/projects/join/" /login/reset/ /login/link/ /login/setup/; do
  shows "$address" 'data-layout="card"' || { echo "   $address did not load as the card"; good=; continue; }
  echo "   $address: loads"
done
html=$(page /login/) || html=
for words in 'name="email"' 'name="password"' 'name="remember"' "Forgot password?" "Sign in with DigiMail" \
             "Email me a sign-in link" "Get a setup link" "Apply to join DigiNorth"; do
  grep -qF -- "$words" <<<"$html" || { echo "   the sign-in page lost: $words"; good=; }
done
grep -q "Sign in to see the project." <<<"$(page "/login/?next=/dashboard/projects/join/")" || { echo "   the email destination line is gone"; good=; }
page / >/dev/null || { echo "   / did not load"; good=; }
# Signed out, member and staff pages still send you to sign in (302).
for address in /dashboard/ /work/ /meetings/ /programs/ /notifications/ /account/ /dashboard/projects/join/ \
               /dashboard/community/ /dashboard/portfolio/ /dashboard/mail/; do
  [ "$(code "$address")" = 302 ] || { echo "   $address did not answer"; good=; }
done
# The page asks for the new styles by the name in the styles list, and that file is served.
AUTH=$(grep -oE '"css/auth\.css": "[^"]+"' "$STATIC/staticfiles.json" | cut -d'"' -f4)
[ -n "$AUTH" ] && [ "$(code "/static/$AUTH")" = 200 ] || { echo "   missing: /static/$AUTH"; good=; }
grep -qF "/static/$AUTH?v=signin-card-20261223" <<<"$html" || { echo "   the sign-in page does not ask for the new styles"; good=; }
grep -q "auth-page" "$STATIC/$AUTH" 2>/dev/null || { echo "   the styles file is the old one"; good=; }
old_manage check >/dev/null || { echo "   the live code does not pass its own check"; good=; }
diff -rq -x __pycache__ -x '*.pyc' "$HERE/new/config" "$LIVE/config" >/dev/null || { echo "   the live code is not the new code"; good=; }
[ -n "$good" ] || undo

trap - ERR INT TERM HUP
echo "The sign-in card is live. No database, settings or member data changed and nothing was emailed. Backup: $BACKUP"
