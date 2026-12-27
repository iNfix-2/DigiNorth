#!/usr/bin/env bash
# Acceptance DN-02 / DN-03: render every Checkpoint B page from staging, then measure each at the checklist's screen sizes
# in headless Chrome: sideways scrolling, anything sticking out past the screen edge, which navigation shows, and where
# Home's main button sits on a phone. Reads staging only. Results: review/checkpoint-c/viewport.tsv
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${OUT:-$HERE/review/checkpoint-c/viewport-html}"
mkdir -p "$OUT"
cd "$HERE/new" && . ../env.sh
PAGES=$(grep -v '^#' "$HERE/staging/pages_b.txt" | paste -sd, -)
ONLY=1 OUT="$OUT" PAGES="$PAGES" $PY manage.py shell < "$HERE/staging/render.py" 2>&1 | grep -c . >/dev/null
SCRIPT="<script>$(cat "$HERE/staging/viewport.js")</script>"
for file in "$OUT"/*.html; do grep -q 'id="viewport-js"' "$file" || python3 -c "
import sys, pathlib; p = pathlib.Path(sys.argv[1]); s = p.read_text(); p.write_text(s.replace('</body>', '<span id=\"viewport-js\"></span>' + sys.argv[2] + '</body>', 1))" "$file" "$SCRIPT"; done
measure() {
  local file=$1 size=$2
  local json
  json=$(google-chrome --headless=new --no-sandbox --disable-gpu --hide-scrollbars --allow-file-access-from-files \
    --window-size="$size" --virtual-time-budget=3000 --dump-dom "file://$file" 2>/dev/null | grep -o '<pre id="viewport-result">[^<]*' | sed 's/.*>//')
  printf '%s\t%s\t%s\n' "$(basename "$file" .html)" "$size" "${json:-NO RESULT}"
}
export -f measure
SIZES="320,740 360,800 390,844 768,1024 960,900 961,900 1024,768 1280,900 1440,960"
for file in "$OUT"/*.html; do for size in $SIZES; do echo "$file $size"; done; done \
  | xargs -P 4 -n 2 bash -c 'measure "$0" "$1"' | sort > "$HERE/review/checkpoint-c/viewport.tsv"
wc -l < "$HERE/review/checkpoint-c/viewport.tsv"
