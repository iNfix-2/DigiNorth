#!/usr/bin/env bash
# Render the sign-in pages from staging (render_auth.py) and screenshot each at 1440 and 390 wide into review/NAME/.
#   ./staging/shoot_auth.sh before    or    ./staging/shoot_auth.sh after
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$HERE/review/$1"
mkdir -p "$OUT/html" "$OUT/shots"
cd "$HERE/new" && . ../env.sh
OUT="$OUT/html" $PY manage.py shell < "$HERE/staging/render_auth.py" 2>&1 | grep -v "objects imported"
for file in "$OUT"/html/*.html; do
  name=$(basename "$file" .html)
  google-chrome --headless=new --no-sandbox --disable-gpu --hide-scrollbars --allow-file-access-from-files --window-size=1440,1000 \
    --virtual-time-budget=3000 --screenshot="$OUT/shots/$name-1440.png" "file://$file" >/dev/null 2>&1
  google-chrome --headless=new --no-sandbox --disable-gpu --hide-scrollbars --allow-file-access-from-files --window-size=390,900 \
    --virtual-time-budget=3000 --screenshot="$OUT/shots/$name-390.png" "file://$file" >/dev/null 2>&1
done
ls "$OUT/shots" | wc -l
