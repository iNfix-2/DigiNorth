#!/bin/bash
# Start sending phone notifications. Run on the server as digihosting, after the new code is live.
# It tests the Firebase and Apple keys first, without notifying anyone, and changes nothing unless every check passes.
# It never restarts the site. Undo with turn-off.sh.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
UNITS=${UNITS:-$HOME/.config/systemd/user}
stop() { echo "STOPPED: $1 Nothing was changed."; exit 1; }
manage() { (cd "$LIVE" && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" manage.py "$@"); }

echo "1. Checking"
[ -x "$PYTHON" ] && [ -f "$LIVE/manage.py" ] || stop "DigiNorth was not found in $LIVE."
grep -qF "WorkingDirectory=$LIVE" "$HERE/systemd/diginorth-push.service" || stop "The timer files name a different folder from $LIVE. Edit them first."
grep -q -- '"--check"' "$LIVE/config/mobile/management/commands/mobile_push.py" 2>/dev/null || stop "The new code is not live yet."
manage migrate --check >/dev/null 2>&1 || stop "The database is not up to date with the live code."
grep -qE '^DIGINORTH_PUSH_ENABLED="?1"?[[:space:]]*$' "$LIVE/.env" || stop "Set DIGINORTH_PUSH_ENABLED=1 in $LIVE/.env."
systemctl --user list-timers >/dev/null 2>&1 || stop "The timers for this account cannot be reached."
[ "$(loginctl show-user "$(id -un)" -p Linger --value 2>/dev/null)" = yes ] || stop "This account's timers end when it signs out. Run: loginctl enable-linger $(id -un)"
manage mobile_push --check || stop "The keys are not ready (reason above)."

echo "2. Starting the timer"
mkdir -p "$UNITS"
cp "$HERE/systemd/diginorth-push.service" "$HERE/systemd/diginorth-push.timer" "$UNITS/"
systemctl --user daemon-reload
systemctl --user enable --now diginorth-push.timer
systemctl --user start diginorth-push.service || { "$HERE/turn-off.sh"; echo "The first run failed, so the timer was removed. See: journalctl --user -u diginorth-push"; exit 1; }
systemctl --user is-active --quiet diginorth-push.timer || { "$HERE/turn-off.sh"; echo "The timer did not start, so it was removed."; exit 1; }
echo "Phone notifications are on. Recent runs: journalctl --user -u diginorth-push -n 20"
