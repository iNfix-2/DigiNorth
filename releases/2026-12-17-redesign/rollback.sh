#!/bin/bash
# Put back exactly what was live before go-live.sh ran.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
STATIC=${STATIC:-/mnt/storage/static/diginorth}
BACKUP=$(readlink -f "$HERE/latest-backup")
[ -d "$BACKUP/config" ] || { echo "No backup found."; exit 1; }
cp "$BACKUP/staticfiles.json" "$STATIC/staticfiles.json"
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$BACKUP/config/" "$LIVE/config/"
(cd "$LIVE" && xargs -d '\n' rm -f -- < "$HERE/added.txt"
  # Folders the redesign added are empty now, apart from Python's own cache.
  xargs -d '\n' -n1 dirname < "$HERE/added.txt" | sort -ru | while read -r folder; do
    [ -e "$BACKUP/$folder" ] || { rm -rf -- "$folder/__pycache__"; rmdir --ignore-fail-on-non-empty -- "$folder" 2>/dev/null || true; }
  done)
APP=$(if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi)
# If the app is not running at this moment, the system starts it again by itself with the old version.
if [ "${APP:-0}" -gt 1 ] && kill -0 "$APP" 2>/dev/null; then kill -HUP "$APP"; fi
echo "The old version is back."
