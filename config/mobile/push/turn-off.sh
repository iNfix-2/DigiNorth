#!/bin/bash
# Stop phone notifications. The bell in the app and the alert emails keep working.
set -uo pipefail
UNITS=${UNITS:-$HOME/.config/systemd/user}
systemctl --user disable --now diginorth-push.timer 2>/dev/null
rm -f "$UNITS/diginorth-push.service" "$UNITS/diginorth-push.timer"
systemctl --user daemon-reload
echo "Phone notifications are off."
