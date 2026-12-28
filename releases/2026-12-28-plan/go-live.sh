#!/bin/bash
# Put the "What we can do" plan (28 Dec) live on diginorth.net. Each change has its own switch on the switches page.
# On when this goes live (their switch defaults to on):
#   - first_win: a first visit ends with one saved sentence, private, which becomes part 1 of Week 1;
#   - week1_next: Week 1 part 3 is one sentence ("Your next step"); feedback is folded and optional;
#   - challenge_start: a challenge page starts the challenge, with the true count; no bell notice for everyone.
# Off until management turns them on: kind_review, request_followup, reply_starters, rota_answer, for_you_today, invite_mate.
# Always on: "I can't help" on a feedback request now reaches the facilitators (before, it went back to the same person),
# and "Pause my emails" works for links that carry it (only the fresh-start email, which is not sent by this script).
# Code, templates, one stylesheet (member.css, new rules only) and four small scripts. No database change, nothing is
# emailed, no member record is changed. It changes nothing until the first checks pass and keeps a backup of the code and
# the style list. If a check fails it puts the old version back by itself. Undo with rollback.sh.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
export LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
SITE=${SITE:-http://127.0.0.1:8163}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
STATIC=${STATIC:-/mnt/storage/static/diginorth}
server() { if [ -n "${SERVER_PID_FILE:-}" ]; then cat "$SERVER_PID_FILE"; else systemctl show -p MainPID --value diginorth; fi; }
page() { curl -sf -m 20 -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
shows() { local html; html=$(page "$1") && grep -q -- "$2" <<<"$html"; }
code() { curl -s -m 20 -o /dev/null -w '%{http_code}' -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
new_manage() { PYTHONDONTWRITEBYTECODE=1 "$PYTHON" -W ignore::FutureWarning "$HERE/live-manage.py" "$@"; }
old_manage() { (cd "$LIVE" && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" -W ignore::FutureWarning manage.py "$@"); }
stop() { echo "STOPPED: $1 Nothing was changed."; exit 1; }

echo "1. Checking that it is safe to start"
if ! diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$LIVE/config" >/dev/null; then
  diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$LIVE/config" || true
  stop "The live files listed above have changed since this was built. Merge those changes into new/config and copy them into original/config first."
fi
APP=$(server)
[ "${APP:-0}" -gt 1 ] && kill -0 "$APP" || stop "The DigiNorth service is not running."
[ -w "$STATIC/staticfiles.json" ] || stop "The folder for styles and pictures cannot be written to."
new_manage check >/dev/null || stop "The new code does not start with the live settings."
# Reads the database's list of changes; writes nothing. This update needs none, and none may be waiting.
PLAN=$(new_manage migrate --plan) || stop "The database could not be read."
grep -qE '^[a-z_]+\.[0-9]{4}_' <<<"$PLAN" && { echo "$PLAN"; stop "A database change is waiting (listed above). This update has none, so it does not start."; }

BACKUP="$HERE/backup-$(date +%Y%m%d-%H%M%S)"
echo "2. Keeping a backup in $BACKUP"
mkdir "$BACKUP"
cp -a "$LIVE/config" "$BACKUP/config"
cp "$STATIC/staticfiles.json" "$BACKUP/staticfiles.json"
diff -rq -x __pycache__ -x '*.pyc' "$HERE/original/config" "$BACKUP/config" || stop "The code backup is not complete."
ln -sfn "$(basename "$BACKUP")" "$HERE/latest-backup"
undo() { trap - ERR INT TERM HUP; echo "That did not work, so the old version is going back now."; FORCE=1 "$HERE/rollback.sh"; exit 1; }
trap undo ERR INT TERM HUP

echo "3. Adding the new styles beside the old ones"
find "$HERE/new/config/static" -type f -exec touch {} +
(cd "$HERE/new" && env -i PATH="$PATH" HOME="$HOME" DJANGO_SETTINGS_MODULE=config.settings DJANGO_SECRET_KEY=collectstatic-only \
  DIGINORTH_DATABASE_BACKEND=mysql PUBLIC_BASE_URL=https://diginorth.net STATIC_ROOT="$STATIC" PYTHONDONTWRITEBYTECODE=1 \
  "$PYTHON" -W ignore::FutureWarning manage.py collectstatic --noinput -v1 | tail -1)

echo "4. Switching the code"
rsync -a --checksum --exclude __pycache__ --exclude '*.pyc' "$HERE/new/config/" "$LIVE/config/"
OLD_WORKERS=$(pgrep -P "$APP" | sort | tr '\n' ' ')
kill -HUP "$APP"

echo "5. Checking the live site"
good=
for try in $(seq 1 40); do
  sleep 1.5
  NOW=$(pgrep -P "$APP" | sort | tr '\n' ' ')
  stale=
  for pid in $OLD_WORKERS; do grep -qw "$pid" <<<"$NOW" && stale=1; done
  # Every old worker has been replaced, so every page now comes from the new code.
  if [ -z "$stale" ] && [ -n "$NOW" ] && shows /healthz/ '^ok$'; then good=1; break; fi
done
[ -n "$good" ] || echo "   the new code did not start"
for address in / /login/ /join/; do
  page "$address" >/dev/null || { echo "   $address did not load"; good=; continue; }
  echo "   $address: loads"
done
# The shared-link page with a preview browser's name, so the check is not counted as someone opening the link.
LINK=$(new_manage shell -c "from config.engage.models import ShareLink; print((ShareLink.objects.filter(closed=None).values_list('slug', flat=True).first() or ''))" 2>/dev/null | tail -1)
if [ -n "$LINK" ]; then
  curl -sf -m 20 -A "DigiNorth go-live preview check" -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE/j/$LINK/" | grep -q 'auth-title' \
    && echo "   /j/$LINK/: loads (not counted)" || { echo "   /j/$LINK/ did not load"; good=; }
fi
for address in /dashboard/ /dashboard/community/ /dashboard/learn/ /dashboard/projects/join/ /notifications/ /dashboard/mail/; do
  [ "$(code "$address")" = 302 ] || { echo "   $address did not answer"; good=; }
done
# member.css changed, so it must now be listed under a new name (its content hash), served, and hold the new rules.
pattern='"css/member\.css": "[^"]+"'
NEWCSS=$(grep -oE "$pattern" "$STATIC/staticfiles.json" | cut -d'"' -f4 || true)
[ -n "$NEWCSS" ] && [ "$(grep -oE "$pattern" "$STATIC/staticfiles.json")" != "$(grep -oE "$pattern" "$BACKUP/staticfiles.json")" ] \
  || { echo "   member.css is still the old version"; good=; }
shows "/static/$NEWCSS" '\.m-waiting' || { echo "   the new member.css is not served"; good=; }
for script in first-step home invite reply-starters; do
  NAME=$(grep -oE "\"js/$script\\.js\": \"[^\"]+\"" "$STATIC/staticfiles.json" | cut -d'"' -f4 || true)
  [ -n "$NAME" ] && shows "/static/$NAME" '"use strict"' || { echo "   js/$script.js is not served"; good=; }
done
old_manage check >/dev/null || { echo "   the live code does not pass its own check"; good=; }
diff -rq -x __pycache__ -x '*.pyc' "$HERE/new/config" "$LIVE/config" >/dev/null || { echo "   the live code is not the new code"; good=; }
[ -n "$good" ] || undo

trap - ERR INT TERM HUP
echo "The plan's changes are live: first_win, week1_next and challenge_start on; the rest wait on the switches page. Backup: $BACKUP"
