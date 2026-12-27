#!/usr/bin/env bash
# Screenshot Checkpoint B staging pages (review/checkpoint-b/html/NAME.html) at 1440 and 390 wide, next to the reference.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
B="$HERE/review/checkpoint-b"
mkdir -p "$B/shots"
shoot() { google-chrome --headless=new --no-sandbox --disable-gpu --hide-scrollbars --allow-file-access-from-files \
  --force-device-scale-factor="$5" --window-size="$3,$4" --virtual-time-budget=4000 --screenshot="$2" "file://$1" >/dev/null 2>&1; }
for name in "$@"; do
  shoot "$B/html/$name.html" "$B/shots/$name-1440.png" 1440 1300 1
  shoot "$B/html/$name.html" "$B/shots/$name-390.png" 390 1500 1
done
