#!/bin/bash
# Rehearse Projects the website's way for the phone app (go-live.sh and rollback.sh) on a throwaway copy of the live site, end to end.
# The copy is built in the scratchpad from the live code and the live static folder (both only read), runs with debug off
# under gunicorn behind a small stand-in for nginx, on a throwaway MySQL 8.0.46 container held in memory (127.0.0.1:3451)
# loaded only with the package's made-up staging data: no member data is copied. Its .env has no email keys.
# The container is removed at the end. Nothing here writes to the live directory, static folder, .env, database or timers.
#
#   1 drift      someone changed a live file: go-live must refuse and change nothing
#   2 waiting    a database change is waiting: go-live must refuse and change nothing
#   3 undo       a check after the switch fails: go-live must put the old version back by itself
#   4 go-live    the real run: the phone API has the new Projects routes, pages load
#   5 rollback   refuses after a later change to live, then undoes; the old routes are back, new files gone
#   6 again      go live once more
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
PACKAGE=$(cd "$HERE/../.." && pwd)
R=${R:-/tmp/claude-1000/s/251616821736/scratchpad/rehearsal-projects}
SOURCE_LIVE=/home/digihosting/Documents/Apzs/Diginorth
SOURCE_STATIC=/mnt/storage/static/diginorth
export PYTHON=$SOURCE_LIVE/venv/bin/python
BACK=8451 FRONT=8452
case "$R" in /tmp/claude-1000/*) ;; *) echo "The rehearsal folder must be in the scratchpad."; exit 1;; esac

echo "== building the throwaway copy in $R"
rm -rf "$R/live" "$R/pkg" "$R/static"; mkdir -p "$R/live" "$R/pkg" "$R/files"
rsync -a --exclude __pycache__ --exclude '*.pyc' "$SOURCE_LIVE/config" "$SOURCE_LIVE/core" "$SOURCE_LIVE/manage.py" "$R/live/"
rsync -a "$SOURCE_STATIC/" "$R/static/"
rsync -a --exclude __pycache__ --exclude '*.pyc' "$PACKAGE/original" "$PACKAGE/new" "$PACKAGE/go-live.sh" "$PACKAGE/rollback.sh" \
  "$PACKAGE/live-manage.py" "$PACKAGE/added.txt" "$R/pkg/"
umask 077
DB=projects-mysql-rehearsal DBPW=$(head -c 30 /dev/urandom | base64 | tr -d '/+=')
echo "== a throwaway MySQL 8.0.46 (in memory) on 127.0.0.1:3451, with the made-up staging data"
docker rm -f "$DB" >/dev/null 2>&1 || true
docker run -d --name "$DB" --tmpfs /var/lib/mysql:rw,size=1g -e MYSQL_ROOT_PASSWORD="$DBPW" -e MYSQL_DATABASE=projects_rehearsal \
  -e MYSQL_INITDB_SKIP_TZINFO=yes -p 127.0.0.1:3451:3306 mysql:8.0.46 --character-set-server=utf8mb4 --collation-server=utf8mb4_0900_ai_ci >/dev/null
for i in $(seq 1 90); do
  docker exec "$DB" mysqladmin -uroot -p"$DBPW" ping --silent 2>/dev/null && docker logs "$DB" 2>&1 | grep -q "ready for connections.*3306" && break
  sleep 2
done
(source "$PACKAGE/env.sh" && cd "$PACKAGE/new" && PYTHONDONTWRITEBYTECODE=1 "$PY" -W ignore::FutureWarning manage.py dumpdata --natural-foreign --natural-primary \
  -e contenttypes -e auth.permission -e sessions -e admin.logentry -o "$R/staging.json" 2>&1 | grep -v "W036\|HINT\|WARNINGS\|System check\|^$")
cat > "$R/live/.env" <<ENV
DJANGO_DEBUG=0
DJANGO_SECRET_KEY=rehearsal-only-$(head -c 36 /dev/urandom | base64 | tr -d '/+=')
DJANGO_ALLOWED_HOSTS=diginorth.net,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://diginorth.net
DJANGO_TIME_ZONE=Africa/Lagos
DJANGO_TRUST_HTTPS_PROXY=1
DIGINORTH_DATABASE_BACKEND=mysql
MYSQL_DB=projects_rehearsal
MYSQL_USER=root
MYSQL_PASSWORD=$DBPW
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3451
DIGINORTH_WORK_FILE_ROOT=$R/files
RESEND_API_KEY=
RESEND_FROM_EMAIL=
RESEND_WEBHOOK_SECRET=
DIGINORTH_RECEIVING_API_KEY=
DIGINORTH_DIGIMAIL_CLIENT_ID=rehearsal-placeholder
DIGINORTH_DIGIMAIL_CLIENT_SECRET=rehearsal-placeholder
PUBLIC_BASE_URL=https://diginorth.net
STATIC_ROOT=$R/static
ENV
diff -rq -x __pycache__ "$R/pkg/original/config" "$R/live/config" >/dev/null && echo "the copy matches today's live code"
old_manage() { (cd "$R/live" && env -i PATH="$PATH" HOME="$HOME" PYTHONDONTWRITEBYTECODE=1 "$SOURCE_LIVE/venv/bin/python" -W ignore::FutureWarning manage.py "$@" 2>&1 | grep -v "W036\|HINT\|WARNINGS\|System check\|^$"); }
old_manage migrate --noinput | tail -1 | sed 's/^/   database: /'
old_manage loaddata "$R/staging.json" | tail -1 | sed 's/^/   /'; rm -f "$R/staging.json"

start() {
  (cd "$R/live" && env -i PATH="$PATH" HOME="$HOME" PYTHONDONTWRITEBYTECODE=1 "$SOURCE_LIVE/venv/bin/gunicorn" --workers 2 \
    --bind 127.0.0.1:$BACK --pid "$R/gunicorn.pid" --daemon --log-file "$R/gunicorn.log" --capture-output core.wsgi:application)
  (setsid nohup "$PYTHON" -I "$HERE/tools/rehearsal-proxy.py" $FRONT http://127.0.0.1:$BACK "$R/static" > "$R/proxy.log" 2>&1 & echo $! > "$R/proxy.pid")
  sleep 4
}
finish() { kill "$(cat "$R/gunicorn.pid")" "$(cat "$R/proxy.pid")" 2>/dev/null; sleep 2; docker rm -f "$DB" >/dev/null 2>&1; }
trap finish EXIT
start
export LIVE=$R/live SITE=http://127.0.0.1:$FRONT SERVER_PID_FILE=$R/gunicorn.pid
status() { curl -s -m 20 -o /dev/null -w '%{http_code}' -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$@"; }
look() {  # new: the phone API knows the new Projects routes (401, sign in); old: it doesn't (404). Pages load either way.
  local want=$1 got
  got=$(status -X POST -H "Content-Type: application/json" -d '{}' "http://127.0.0.1:$FRONT/api/mobile/v1/projects/1/save")
  if [ "$want" = new ]; then [ "$got" = 401 ] && echo "   phone API: the new Projects routes ($got)" || { echo "   phone API: FAIL ($got, 401 expected)"; return 1; }
  else [ "$got" = 404 ] && echo "   phone API: the old routes ($got)" || { echo "   phone API: FAIL ($got, 404 expected)"; return 1; }; fi
  [ "$(status "http://127.0.0.1:$FRONT/api/mobile/v1/me")" = 401 ] || { echo "   /api/mobile/v1/me FAIL"; return 1; }
  for path in / /login/ /join/; do [ "$(status "http://127.0.0.1:$FRONT$path")" = 200 ] || { echo "   $path FAIL"; return 1; }; done
  for path in /dashboard/ /dashboard/community/ /dashboard/projects/join/ /dashboard/projects/new/ /dashboard/projects/1/; do [ "$(status "http://127.0.0.1:$FRONT$path")" = 302 ] || { echo "   $path FAIL"; return 1; }; done
  echo "   other pages: load"
}
old_code() {
  diff -rq -x __pycache__ "$R/pkg/original/config" "$R/live/config" >/dev/null && echo "   code: the old baseline" || echo "   code: NOT the old baseline"
  n=0; while read -r f; do [ -e "$R/live/$f" ] && n=$((n+1)); done < "$R/pkg/added.txt"; [ "$n" = 0 ] && echo "   added files: gone" || echo "   added files: $n STILL THERE"
}
backups() { ls "$R/pkg" | grep -c '^backup-'; }
look old > "$HERE/0-before.log" 2>&1; echo "== 0 before: $(tr '\n' ' ' < "$HERE/0-before.log")"

echo "== 1 drift"
cp "$R/live/config/templates/accounts/login.html" "$R/login.keep"
echo "<!-- someone else's change -->" >> "$R/live/config/templates/accounts/login.html"
"$R/pkg/go-live.sh" > "$HERE/1-drift.log" 2>&1; echo "   go-live exit $? (1 expected)"; tail -1 "$HERE/1-drift.log"
cp "$R/login.keep" "$R/live/config/templates/accounts/login.html"; old_code; echo "   backups made: $(backups)"

echo "== 2 waiting (a made-up database change is placed in the copy's code)"
MIG=$R/live/config/engage/migrations/9999_rehearsal_only.py
LAST=$(ls "$R/live/config/engage/migrations" | grep -E '^[0-9]{4}_' | sort | tail -1 | sed 's/\.py$//')
printf 'from django.db import migrations\n\n\nclass Migration(migrations.Migration):\n    dependencies = [("engage", "%s")]\n    operations = []\n' "$LAST" > "$MIG"
cp "$MIG" "$R/pkg/new/config/engage/migrations/"; cp "$MIG" "$R/pkg/original/config/engage/migrations/"
"$R/pkg/go-live.sh" > "$HERE/2-waiting.log" 2>&1; echo "   go-live exit $? (1 expected)"; tail -1 "$HERE/2-waiting.log"
rm -f "$MIG" "$R/pkg/new/config/engage/migrations/9999_rehearsal_only.py" "$R/pkg/original/config/engage/migrations/9999_rehearsal_only.py"
old_code; echo "   backups made: $(backups)"

echo "== 3 undo (the checks are pointed at an address nothing answers on)"
SITE=http://127.0.0.1:8449 "$R/pkg/go-live.sh" > "$HERE/3-undo.log" 2>&1; echo "   go-live exit $? (1 expected)"; tail -2 "$HERE/3-undo.log"
sleep 3; old_code; look old

echo "== 4 go-live"
"$R/pkg/go-live.sh" > "$HERE/4-golive.log" 2>&1; echo "   go-live exit $? (0 expected)"; tail -1 "$HERE/4-golive.log"
diff -rq -x __pycache__ "$R/pkg/new/config" "$R/live/config" >/dev/null && echo "   code: the new code"
look new

echo "== 5 rollback"
echo "<!-- a later fix -->" >> "$R/live/config/templates/accounts/login.html"
"$R/pkg/rollback.sh" > "$HERE/5a-refuse.log" 2>&1; echo "   rollback exit $? (1 expected): $(cat "$HERE/5a-refuse.log")"
cp "$R/pkg/new/config/templates/accounts/login.html" "$R/live/config/templates/accounts/login.html"
"$R/pkg/rollback.sh" > "$HERE/5b-rollback.log" 2>&1; echo "   rollback exit $? (0 expected): $(tail -1 "$HERE/5b-rollback.log")"
sleep 3; old_code; look old

echo "== 6 again"
"$R/pkg/go-live.sh" > "$HERE/6-again.log" 2>&1; echo "   go-live exit $? (0 expected)"; tail -1 "$HERE/6-again.log"
look new
grep -h "FAIL\|PROBLEM\|Traceback" "$HERE"/[0-9]*.log | head -5
