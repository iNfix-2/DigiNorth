#!/usr/bin/env bash
# Checkpoint B: rebuild staging, render every page in staging/pages_b.txt and screenshot it at 1440 and 390.
# Two pictures show a dialog open (32 RSVP, 35 Add to portfolio): only the picture copy is changed.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
. "$HERE/env.sh"
B="$HERE/review/checkpoint-b"
"$HERE/staging/reset.sh" | tail -1
cd "$HERE/new"
OUT="$B/html" ONLY=1 PAGES="$(paste -sd, "$HERE/staging/pages_b.txt")" "$PY" manage.py shell < "$HERE/staging/render.py" 2>&1 | grep -v "objects imported"
sed -i 's#<dialog class="m-dialog" id="rsvp-1"#<dialog open class="m-dialog m-shot" id="rsvp-1"#' "$B/html/32-rsvp.html"
first=$(grep -o 'id="add-answer-[0-9]*"' "$B/html/35-portfolio.html" | head -1)
[ -n "$first" ] && sed -i "s#<dialog class=\"m-dialog\" $first#<dialog open class=\"m-dialog m-shot\" $first#" "$B/html/35-portfolio.html"
sed -i 's#<dialog class="m-dialog" id="reply-1"#<dialog open class="m-dialog m-shot" id="reply-1"#' "$B/html/22-reply.html"
# In the picture copies only: show the opened dialog the way the browser shows a modal one (centred, page dimmed).
for f in 32-rsvp 35-portfolio 22-reply; do
  sed -i 's#</head>#<style>dialog.m-shot{position:fixed;inset:0;margin:auto;z-index:60;max-height:92vh;overflow:auto;box-shadow:0 0 0 100vmax \#0a173966}</style></head>#' "$B/html/$f.html"
done
"$HERE/staging/shoot_b.sh" $(cut -d'|' -f1 "$HERE/staging/pages_b.txt")
echo "Rendered and shot $(wc -l < "$HERE/staging/pages_b.txt") pages."
