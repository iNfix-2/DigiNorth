#!/bin/bash
# Rehearse Release 1's go-live.sh and rollback.sh on a throwaway copy of the live site, end to end.
#
# The copy is built in the scratchpad from the live code and the live static folder (both only read), runs with debug
# off behind a small stand-in for nginx, and has its own SQLite database (a snapshot of staging, synthetic people only,
# taken back to before Release 1's two database changes) and its own .env with no email keys. Nothing here writes to the
# live directory, the live static folder, the live .env, the live database or the timers. Each step's output is saved
# next to this script.
#
#   1 drift      someone changed a live file: go-live must refuse and change nothing
#   2 undo       a check after the switch fails: go-live must put the old version back by itself (tables already added)
#   3 go-live    the real run
#   4 apply      a member saves a first step twice (one post), a phone visit, Behaviour and First replies, a report
#   5 rollback   refuses after a later change to live, then undoes keeping the tables; the old code works with them
#   6 again      go live again with the tables already there
#   7 undo all   UNDO_DATABASE=1 removes the tables and the column; members' posts and drafts stay
#   8 again      go live from scratch once more
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
PACKAGE=$(cd "$HERE/../.." && pwd)
R=${R:-/tmp/claude-1000/s/251616821736/scratchpad/rehearsal-release1}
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
pkg_manage() { LIVE=$R/live PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$R/pkg/live-manage.py" "$@" 2>&1 | grep -v "W036\|HINT\|WARNINGS\|System check\|^$"; }
live_manage() { (cd "$R/live" && env -i PATH="$PATH" HOME="$HOME" PYTHONDONTWRITEBYTECODE=1 ${STATE:+STATE=1} "$PYTHON" manage.py "$@" 2>&1 \
  | grep -v "objects imported\|W036\|HINT\|WARNINGS\|System check\|^$"); }
# Staging already has Release 1's tables: take the copy back to the database live has today.
pkg_manage migrate behaviour zero --noinput | tail -1 | sed 's/^/   staging copy: /'
pkg_manage migrate engage 0006 --noinput | tail -1 | sed 's/^/   staging copy: /'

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
marker() { [ "$(curl -s -o /dev/null -w '%{http_code}' -H 'Host: diginorth.net' -H 'X-Forwarded-Proto: https' "$SITE/dashboard/behaviour/")" = 302 ] && echo 1 || echo 0; }
old_code() {
  diff -rq -x __pycache__ "$R/pkg/original/config" "$R/live/config" >/dev/null && echo "   code: the old baseline" || echo "   code: NOT the old baseline"
  sha256sum -c --quiet "$R/static.sum" && echo "   styles list: the old one"
  [ -e "$R/live/config/behaviour" ] && echo "   added folder: STILL THERE" || echo "   added folder: gone"
  echo "   serving: healthz=$(curl -s -H 'Host: diginorth.net' -H 'X-Forwarded-Proto: https' "$SITE/healthz/") new-code marker=$(marker) (0 = old code)"
}
state() { STATE=1 live_manage shell < "$HERE/tools/r1-seed.py" | sed 's/^/     /'; }
echo "   before: new-code marker=$(marker) (0 = old code)"
echo "   database before (expected: no new tables, no device column):"; state

echo "== 1 drift"
cp "$R/live/config/templates/accounts/login.html" "$R/login.keep"
echo "<!-- someone else's change -->" >> "$R/live/config/templates/accounts/login.html"
"$R/pkg/go-live.sh" > "$HERE/1-drift.log" 2>&1; echo "   go-live exit $? (1 expected)"; tail -1 "$HERE/1-drift.log"
cp "$R/login.keep" "$R/live/config/templates/accounts/login.html"; old_code; ls "$R/pkg" | grep -c '^backup-' | sed 's/^/   backups made: /'
echo "   database:"; state

echo "== 2 undo (the checks are pointed at an address nothing answers on)"
SITE=http://127.0.0.1:8399 "$R/pkg/go-live.sh" > "$HERE/2-undo.log" 2>&1; echo "   go-live exit $? (1 expected)"; tail -2 "$HERE/2-undo.log"
sleep 2; old_code
echo "   database (the tables were added before the failed check and kept):"; state

echo "== 3 go-live"
"$R/pkg/go-live.sh" > "$HERE/3-golive.log" 2>&1; echo "   go-live exit $? (0 expected)"; tail -1 "$HERE/3-golive.log"
diff -rq -x __pycache__ "$R/pkg/new/config" "$R/live/config" >/dev/null && echo "   code: the new code"; echo "   new-code marker=$(marker) (1 = new code)"
live_manage check --deploy | grep -E "^\?|issues|no issues" | cut -c1-110 | sed 's/^/   /'

echo "== 4 apply"
live_manage shell < "$HERE/tools/r1-seed.py" | sed 's/^/   /'
"$PYTHON" -I "$HERE/tools/r1-client.py" new > "$HERE/4-apply.log" 2>&1; sed 's/^/   /' "$HERE/4-apply.log"
live_manage seed_research_register | tail -1 | sed 's/^/   register, report only: /'
live_manage seed_research_register --apply | tail -1 | sed 's/^/   register, applied: /'
live_manage shell -c "
from datetime import timedelta
from django.utils import timezone
from config.behaviour import jobs
from config.operations.models import Notice
before = set(Notice.objects.values_list('pk', flat=True))
morning = (timezone.localtime() + timedelta(days=1)).replace(hour=8, minute=0)
jobs.run(morning)
made = Notice.objects.exclude(pk__in=before)
print('notices it made:', made.count(), '| of them starting engage: (those become alert emails):', made.filter(event_key__startswith='engage:').count())
" | sed 's/^/   job: /'
echo "   database:"; state

echo "== 5 rollback, keeping the tables"
cp "$R/live/config/templates/accounts/login.html" "$R/login.keep"
echo "<!-- a later fix -->" >> "$R/live/config/templates/accounts/login.html"
"$R/pkg/rollback.sh" > "$HERE/5a-refuse.log" 2>&1; echo "   rollback exit $? (1 expected): $(cat "$HERE/5a-refuse.log")"
cp "$R/login.keep" "$R/live/config/templates/accounts/login.html"
"$R/pkg/rollback.sh" > "$HERE/5b-rollback.log" 2>&1; echo "   rollback exit $? (0 expected): $(tail -2 "$HERE/5b-rollback.log" | tr "\n" " ")"
sleep 2; old_code
"$PYTHON" -I "$HERE/tools/r1-client.py" old > "$HERE/5c-old-pages.log" 2>&1; sed 's/^/   /' "$HERE/5c-old-pages.log"
echo "   database after rollback:"; state

echo "== 6 again, with the tables already there"
"$R/pkg/go-live.sh" > "$HERE/6-again.log" 2>&1; echo "   go-live exit $? (0 expected)"; tail -1 "$HERE/6-again.log"
grep -q "already there" "$HERE/6-again.log" && echo "   it saw the kept tables and added nothing"
echo "   new-code marker=$(marker) (1 = new code)"

echo "== 7 undo everything, UNDO_DATABASE=1"
UNDO_DATABASE=1 "$R/pkg/rollback.sh" > "$HERE/7-undo-all.log" 2>&1; echo "   rollback exit $? (0 expected): $(tail -3 "$HERE/7-undo-all.log" | tr "\n" " ")"
sleep 2; old_code
echo "   database:"; state

echo "== 8 again, from scratch"
"$R/pkg/go-live.sh" > "$HERE/8-again.log" 2>&1; echo "   go-live exit $? (0 expected)"; tail -1 "$HERE/8-again.log"
echo "   new-code marker=$(marker) (1 = new code)"
echo "   database:"; state
