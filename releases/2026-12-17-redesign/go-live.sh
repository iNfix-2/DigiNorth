#!/bin/bash
# Put the redesign live on diginorth.net.
# It changes nothing until the first checks pass, keeps a full backup, then checks the live pages.
# If anything fails on the way it puts the old version back by itself. Undo at any time with rollback.sh.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
STATIC=${STATIC:-/mnt/storage/static/diginorth}
SITE=${SITE:-http://127.0.0.1:8163}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
server() { if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi; }
# Anything but a good answer counts as a failure, error pages included.
page() { curl -sf -m 20 -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
shows() { local html; html=$(page "$1") && grep -q -- "$2" <<<"$html"; }
stop() { echo "STOPPED: $1 Nothing was changed."; exit 1; }

echo "1. Checking that it is safe to start"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$LIVE/config" \
  || stop "The live files listed above have changed since the redesign was built. Copy those changes into new/config and original/config first."
APP=$(server)
[ "${APP:-0}" -gt 1 ] && kill -0 "$APP" || stop "The DigiNorth service is not running."
[ -w "$STATIC/staticfiles.json" ] || stop "The folder for styles and pictures cannot be written to."
# Start the new code once with the live settings. This does not open the database.
(cd "$HERE/new" && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" - <<'END'
import os
from pathlib import Path
private = Path(os.environ["LIVE"], ".env")
for line in private.read_text(encoding="utf-8").splitlines() if private.is_file() else []:
    name, found, value = line.strip().partition("=")
    if found and not name.startswith("#"):
        os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
from django.core.wsgi import get_wsgi_application
get_wsgi_application()
from django.urls import get_resolver
assert len(get_resolver().url_patterns) > 5
END
) || stop "The new code does not start with the live settings."

BACKUP="$HERE/backup-$(date +%Y%m%d-%H%M%S)"
echo "2. Keeping a full backup in $BACKUP"
mkdir "$BACKUP"
cp -a "$LIVE/config" "$BACKUP/config"
cp "$STATIC/staticfiles.json" "$BACKUP/staticfiles.json"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$BACKUP/config" || stop "The backup is not complete."
ln -sfn "$BACKUP" "$HERE/latest-backup"
undo() { trap - ERR INT TERM HUP; echo "That did not work, so the old version is going back now."; "$HERE/rollback.sh"; exit 1; }
trap undo ERR INT TERM HUP

echo "3. Adding the new styles, scripts and pictures beside the old ones"
find "$HERE/new/config/static" -type f -exec touch {} +
(cd "$HERE/new" && env -i PATH="$PATH" HOME="$HOME" DJANGO_SETTINGS_MODULE=config.settings DJANGO_SECRET_KEY=collectstatic-only \
  DIGINORTH_DATABASE_BACKEND=mysql PUBLIC_BASE_URL=https://diginorth.net STATIC_ROOT="$STATIC" PYTHONDONTWRITEBYTECODE=1 \
  "$PYTHON" manage.py collectstatic --noinput -v1 | tail -1)

echo "4. Switching the code and restarting the app workers"
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$HERE/new/config/" "$LIVE/config/"
(cd "$LIVE" && xargs -d '\n' rm -f -- < "$HERE/removed.txt")
kill -HUP "$APP"

echo "5. Checking the live pages"
good=
for try in $(seq 1 20); do
  sleep 1.5
  # Only the new version uses base.css.
  if shows / '/static/css/base\.' && shows /login/ '/static/css/base\.' && shows /healthz/ '^ok$'; then good=1; break; fi
done
for address in / /login/ /join/ /community/nethawk-visit/ /join/participation/; do
  html=$(page "$address") || { echo "   $address did not load"; good=; continue; }
  count=0
  for file in $(grep -oE '/static/[^"#? ]+' <<<"$html" | sort -u); do
    code=$(curl -s -m 20 -o /dev/null -w '%{http_code}' -H "Host: diginorth.net" "$SITE$file"); count=$((count + 1))
    [ "$code" = 200 ] || { echo "   missing: $file ($code)"; good=; }
  done
  [ "$count" -gt 3 ] || { echo "   $address did not load properly"; good=; }
  echo "   $address: $count files"
done
[ -n "$good" ] || undo
trap - ERR INT TERM HUP
echo "The redesign is live. Backup: $BACKUP"
