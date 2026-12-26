#!/usr/bin/env bash
# Put staging back to the four reference states: a clean migrated database plus the synthetic fixtures in seed.py.
# Touches only this package's dev.sqlite3. Never run against live.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
. "$HERE/env.sh"
cp "$HERE/staging/dev-base.sqlite3" "$HERE/dev.sqlite3"
cd "$HERE/new"
"$PY" manage.py migrate --noinput >/dev/null
"$PY" manage.py shell < "$HERE/staging/seed.py"
