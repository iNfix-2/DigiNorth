#!/usr/bin/env bash
# Screenshot reference and staging pages at the review sizes into review/checkpoint-a/shots/.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
A="$HERE/review/checkpoint-a"
mkdir -p "$A/shots"
shoot() { # file out width height scale
  google-chrome --headless=new --no-sandbox --disable-gpu --hide-scrollbars --allow-file-access-from-files \
    --force-device-scale-factor="$5" --window-size="$3,$4" --virtual-time-budget=4000 --screenshot="$2" "file://$1" >/dev/null 2>&1
}
declare -A NUM=([returning]=01 [first]=02 [changes]=03 [used]=04)
for slug in ${SLUGS:-returning first changes used}; do
  n=${NUM[$slug]}
  for size in "1440 960 1" "1280 900 1" "390 844 2" "360 800 2"; do
    set -- $size
    shoot "$A/reference/$n-$slug-$1.html" "$A/shots/$n-$slug-$1x$2-reference.png" "$1" "$2" "$3"
    shoot "$A/html/$slug.html" "$A/shots/$n-$slug-$1x$2-staging.png" "$1" "$2" "$3"
  done
  # Whole page on a phone, so the full single-column order can be checked.
  shoot "$A/reference/$n-$slug-390.html" "$A/shots/$n-$slug-390-full-reference.png" 390 2300 1
  shoot "$A/html/$slug.html" "$A/shots/$n-$slug-390-full-staging.png" 390 2300 1
done
ls "$A/shots" | wc -l
