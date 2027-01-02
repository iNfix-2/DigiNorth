#!/bin/sh
# Optional PDF renderer. Serve only the pinned, local files for the instructor.
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
npm install --prefix "$tmp" --ignore-scripts --omit=optional --no-audit --no-fund --save-exact pdfjs-dist@5.6.205
src="$tmp/node_modules/pdfjs-dist"
echo "2221020ea508479dcc1221f36f2731656339230097c69ba1f78802832c0ad685  $src/build/pdf.min.mjs" | sha256sum -c -
echo "51a2fd1ea47f1a9b0814e65e0c336c739c54957795ee774e8f93cb81e8028dd1  $src/build/pdf.worker.min.mjs" | sha256sum -c -
dest=../config/static/live/vendor
mkdir -p "$dest"
cp "$src/build/pdf.min.mjs" "$src/build/pdf.worker.min.mjs" "$dest/"
cp "$src/LICENSE" "$dest/PDF-js-LICENSE.txt"
