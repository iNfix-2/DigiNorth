#!/usr/bin/env bash
# Undoes update-inbox.sh: puts back the code from just before it. Designs already filled in stay; the old code shows them inside the DigiNorth frame.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
SITE=${SITE:-http://127.0.0.1:8163}
server() { if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi; }
BACKUP=$(readlink -f "$HERE/latest-inbox-backup")
[ -d "$BACKUP/config" ] || { echo "STOPPED: no backup found. Nothing was changed."; exit 1; }
diff -rq -x __pycache__ -x '*.pyc' -x dev.sqlite3 "$HERE/new/config" "$LIVE/config" \
  || { echo "STOPPED: the live code has changed since the update (listed above). Nothing was changed."; exit 1; }
rsync -a --checksum --delete --exclude __pycache__ --exclude '*.pyc' "$BACKUP/config/" "$LIVE/config/"
kill -HUP "$(server)"
sleep 5
echo "Old code restored from $BACKUP. /healthz/ says: $(curl -sf -m 20 -H 'Host: diginorth.net' -H 'X-Forwarded-Proto: https' "$SITE/healthz/" || echo nothing)"
