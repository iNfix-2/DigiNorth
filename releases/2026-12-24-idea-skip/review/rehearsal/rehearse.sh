#!/bin/bash
# Rehearse the idea-skip package's go-live.sh and rollback.sh on a throwaway copy of the live site, end to end.
#
# The copy is built in the scratchpad from the live code and the live static folder (both only read), runs with debug
# off behind a small stand-in for nginx, and has its own SQLite database (a snapshot of staging, synthetic people only)
# and its own .env with no email keys. DigiMail gets placeholder settings so its buttons show, as they do on live; the
# rehearsal never presses them. Nothing here writes to the live directory, the live static folder, the live .env, the
# live database or the timers. Each step's output is saved next to this script.
#
#   1 drift      someone changed a live file: go-live must refuse and change nothing
#   2 undo       a check after the switch fails: go-live must put the old version back by itself
#   3 go-live    the real run
#   4 apply      two applicants at the idea step skip it; one stops at review (no PDF asked), the other sends
#   5 rollback   refuses after a later change to live, then undoes; the one still filling in is asked for the idea again
#   6 again      go live again after an undo
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
PACKAGE=$(cd "$HERE/../.." && pwd)
R=${R:-/tmp/claude-1000/s/251616821736/scratchpad/rehearsal-ideaskip}
SOURCE_LIVE=/home/digihosting/Documents/Apzs/Diginorth
SOURCE_STATIC=/mnt/storage/static/diginorth
export PYTHON=$SOURCE_LIVE/venv/bin/python
BACK=8391 FRONT=8392
case "$R" in /tmp/claude-1000/*) ;; *) echo "The rehearsal folder must be in the scratchpad."; exit 1;; esac

echo "== building the throwaway copy in $R"
rm -rf "$R"; mkdir -p "$R/live" "$R/pkg" "$R/files"
rsync -a --exclude __pycache__ --exclude '*.pyc' "$SOURCE_LIVE/config" "$SOURCE_LIVE/core" "$SOURCE_LIVE/manage.py" "$R/live/"
rsync -a "$SOURCE_STATIC/" "$R/static/"
rsync -a --exclude __pycache__ --exclude '*.pyc' "$PACKAGE/original" "$PACKAGE/new" "$PACKAGE/go-live.sh" "$PACKAGE/rollback.sh" \
  "$PACKAGE/live-manage.py" "$PACKAGE/added.txt" "$PACKAGE/added-dirs.txt" "$R/pkg/"
"$PYTHON" -I -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d)" "$PACKAGE/dev.sqlite3" "$R/db.sqlite3"
cat > "$R/live/.env" <<EOF
DJANGO_DEBUG=0
DJANGO_SECRET_KEY=rehearsal-only-$(head -c 36 /dev/urandom | base64 | tr -d '/+=')
DJANGO_ALLOWED_HOSTS=diginorth.net,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://diginorth.net
DJANGO_TIME_ZONE=Africa/Lagos
DJANGO_TRUST_HTTPS_PROXY=1
DIGINORTH_DATABASE_BACKEND=sqlite
DIGINORTH_SQLITE_PATH=$R/db.sqlite3
DIGINORTH_WORK_FILE_ROOT=$R/files
DIGINORTH_REHEARSAL=1
RESEND_API_KEY=
RESEND_FROM_EMAIL=
RESEND_WEBHOOK_SECRET=
DIGINORTH_RECEIVING_API_KEY=
DIGINORTH_DIGIMAIL_CLIENT_ID=rehearsal-placeholder
DIGINORTH_DIGIMAIL_CLIENT_SECRET=rehearsal-placeholder
PUBLIC_BASE_URL=https://diginorth.net
STATIC_ROOT=$R/static
EOF
chmod 600 "$R/live/.env"
# The live settings allow SQLite only with debug on. In the three copies alone, that one check also accepts this flag.
for f in "$R/live/config/settings.py" "$R/pkg/original/config/settings.py" "$R/pkg/new/config/settings.py"; do
  "$PYTHON" -I -c "
import sys, pathlib
p = pathlib.Path(sys.argv[1]); s = p.read_text()
old = \"    if not DEBUG:\n        raise ImproperlyConfigured('SQLite is only available when DJANGO_DEBUG=1.')\"
assert s.count(old) == 1, sys.argv[1]
p.write_text(s.replace(old, old.replace('if not DEBUG:', \"if not DEBUG and not environ.get('DIGINORTH_REHEARSAL'):\")))" "$f"
done
diff -rq -x __pycache__ "$R/pkg/original/config" "$R/live/config" >/dev/null && echo "the copy matches the package's baseline"
sha256sum "$R/static/staticfiles.json" > "$R/static.sum"

start() {
  (cd "$R/live" && env -i PATH="$PATH" HOME="$HOME" PYTHONDONTWRITEBYTECODE=1 "$SOURCE_LIVE/venv/bin/gunicorn" --workers 2 \
    --bind 127.0.0.1:$BACK --pid "$R/gunicorn.pid" --daemon --log-file "$R/gunicorn.log" --capture-output core.wsgi:application)
  (setsid nohup "$PYTHON" -I "$HERE/tools/rehearsal-proxy.py" $FRONT http://127.0.0.1:$BACK "$R/static" > "$R/proxy.log" 2>&1 & echo $! > "$R/proxy.pid")
  sleep 4
}
stop() { kill "$(cat "$R/gunicorn.pid")" "$(cat "$R/proxy.pid")" 2>/dev/null; sleep 2; }
trap stop EXIT
start
export LIVE=$R/live STATIC=$R/static SITE=http://127.0.0.1:$FRONT SERVER_PID_FILE=$R/gunicorn.pid
marker() { local css; css=$(curl -s -H 'Host: diginorth.net' -H 'X-Forwarded-Proto: https' "$SITE/join/" | grep -oE '/static/css/portal\.[0-9a-f]+\.css' | head -1)
  curl -s -H 'Host: diginorth.net' "$SITE$css" | grep -q idea-later && echo 1 || echo 0; }
old_code() {
  diff -rq -x __pycache__ "$R/pkg/original/config" "$R/live/config" >/dev/null && echo "   code: the old baseline" || echo "   code: NOT the old baseline"
  sha256sum -c --quiet "$R/static.sum" && echo "   styles list: the old one"
  [ -e "$R/live/config/test_idea_later.py" ] && echo "   added file: STILL THERE" || echo "   added file: gone"
  echo "   serving: healthz=$(curl -s -H 'Host: diginorth.net' -H 'X-Forwarded-Proto: https' "$SITE/healthz/") new-code marker=$(marker) (0 = old code)"
}
seed() { (cd "$R/live" && env -i PATH="$PATH" HOME="$HOME" PYTHONDONTWRITEBYTECODE=1 ${STATE:+STATE=1} "$PYTHON" manage.py shell < "$HERE/tools/rehearsal-seed.py" 2>&1 \
  | grep -v "objects imported\|W036\|HINT\|WARNINGS\|System check\|^$"); }
echo "   before: new-code marker=$(marker) (0 = old code)"

echo "== 1 drift"
cp "$R/live/config/templates/accounts/login.html" "$R/login.keep"
echo "<!-- someone else's change -->" >> "$R/live/config/templates/accounts/login.html"
"$R/pkg/go-live.sh" > "$HERE/1-drift.log" 2>&1; echo "   go-live exit $? (1 expected)"; tail -1 "$HERE/1-drift.log"
cp "$R/login.keep" "$R/live/config/templates/accounts/login.html"; old_code; ls "$R/pkg" | grep -c '^backup-' | sed 's/^/   backups made: /'

echo "== 2 undo (the checks are pointed at an address nothing answers on)"
SITE=http://127.0.0.1:8399 "$R/pkg/go-live.sh" > "$HERE/2-undo.log" 2>&1; echo "   go-live exit $? (1 expected)"; tail -2 "$HERE/2-undo.log"
sleep 2; old_code

echo "== 3 go-live"
"$R/pkg/go-live.sh" > "$HERE/3-golive.log" 2>&1; echo "   go-live exit $? (0 expected)"; tail -1 "$HERE/3-golive.log"
diff -rq -x __pycache__ "$R/pkg/new/config" "$R/live/config" >/dev/null && echo "   code: the new code"; echo "   new-code marker=$(marker) (1 = new code)"
(cd "$R/live" && env -i PATH="$PATH" HOME="$HOME" PYTHONDONTWRITEBYTECODE=1 "$PYTHON" manage.py check --deploy 2>&1 | grep -E "^\?|issues|no issues" | cut -c1-110 | sed 's/^/   /')

echo "== 4 apply: skip the idea step"
seed | sed 's/^/   /'
"$PYTHON" -I "$HERE/tools/ideaskip-client.py" new > "$HERE/4-apply.log" 2>&1; sed 's/^/   /' "$HERE/4-apply.log"
echo "   database:"; STATE=1 seed | sed 's/^/     /'

echo "== 5 rollback"
cp "$R/live/config/templates/accounts/login.html" "$R/login.keep"   # the new code's copy, put back after the refusal test
echo "<!-- a later fix -->" >> "$R/live/config/templates/accounts/login.html"
"$R/pkg/rollback.sh" > "$HERE/5a-refuse.log" 2>&1; echo "   rollback exit $? (1 expected): $(cat "$HERE/5a-refuse.log")"
cp "$R/login.keep" "$R/live/config/templates/accounts/login.html"
"$R/pkg/rollback.sh" > "$HERE/5b-rollback.log" 2>&1; echo "   rollback exit $? (0 expected): $(tail -2 "$HERE/5b-rollback.log" | tr "\n" " ")"
sleep 2; old_code
echo "   database after rollback:"; STATE=1 seed | sed 's/^/     /'
"$PYTHON" -I "$HERE/tools/ideaskip-client.py" old > "$HERE/5c-old-pages.log" 2>&1; sed 's/^/   /' "$HERE/5c-old-pages.log"

echo "== 6 again"
"$R/pkg/go-live.sh" > "$HERE/6-again.log" 2>&1; echo "   go-live exit $? (0 expected)"; tail -1 "$HERE/6-again.log"
echo "   new-code marker=$(marker) (1 = new code)"
echo "== errors in the app log after start-up (worker restarts on reload are normal):"
grep -E "ERROR|Traceback" "$R/gunicorn.log" | grep -v "was sent SIGTERM" | head -5 | sed 's/^/   /'; echo "   (end)"
