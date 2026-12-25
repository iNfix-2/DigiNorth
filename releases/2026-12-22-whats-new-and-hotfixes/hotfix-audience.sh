#!/bin/bash
# Two changes from 23 December:
#   1. DigiNorth Mail, To/Cc/Bcc groups: a new "Audience" category lists the contact directory (all contacts, each
#      stage, each source and saved audiences), including people who have no account yet. Contacts who asked to stop
#      DigiNorth emails are never in these groups.
#   2. Names typed all small or all capitals ("[member]", "[member]") show as "Divine" and "Mudi" in personal fields and in
#      activity emails. Names with their own mix of capitals are left as typed.
# Four files change (three code files, one test file). No database or style changes.
# The live versions are kept in hotfix-audience/ and go back by themselves if a check fails.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
SITE=${SITE:-http://127.0.0.1:8163}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
FILES="engage/emails.py operations/mail_audience.py operations/mail_fields.py test_shared_mail.py"
KEEP="$HERE/hotfix-audience"
code() { curl -s -m 20 -o /dev/null -w '%{http_code}' -H "Host: diginorth.net" -H "X-Forwarded-Proto: https" "$SITE$1"; }
stop() { echo "STOPPED: $1 Nothing was changed."; exit 1; }

echo "1. Checking that it is safe to start"
CHANGED=$(diff -rq -x __pycache__ -x '*.pyc' -x dev.sqlite3 "$HERE/new/config" "$LIVE/config" | sed -E 's#^Files [^ ]+/new/config/([^ ]+) and .*#\1#' | sort | tr '\n' ' ' || true)
[ "$CHANGED" = "$(tr ' ' '\n' <<<"$FILES" | sort | tr '\n' ' ')" ] || stop "Live differs from the copy in other files too: $CHANGED"
APP=$(systemctl show -p MainPID --value diginorth)
[ "${APP:-0}" -gt 1 ] && kill -0 "$APP" || stop "The DigiNorth service is not running."
PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$HERE/live-manage.py" check >/dev/null || stop "The new code does not start with the live settings."
[ ! -e "$KEEP" ] || stop "$KEEP already exists."

echo "2. Keeping the live files in $KEEP"
for f in $FILES; do mkdir -p "$KEEP/$(dirname "$f")"; cp -p "$LIVE/config/$f" "$KEEP/$f"; done

undo() {
  trap - ERR INT TERM
  echo "That did not work, so the old files are going back now."
  for f in $FILES; do cp -p "$KEEP/$f" "$LIVE/config/$f"; done
  kill -HUP "$(systemctl show -p MainPID --value diginorth)"
  exit 1
}
trap undo ERR INT TERM

echo "3. Putting the new files in place and restarting the app gently"
for f in $FILES; do cp -p "$HERE/new/config/$f" "$LIVE/config/$f"; done
kill -HUP "$APP"

echo "4. Checking the live site"
good=
for try in $(seq 1 20); do
  sleep 1.5
  [ "$(code /healthz/)" = 200 ] && { good=1; break; }
done
[ -n "$good" ] || echo "   the site did not come back"
for address in / /login/; do
  [ "$(code "$address")" = 200 ] && echo "   $address: loads" || { echo "   $address did not load"; good=; }
done
for address in /dashboard/ /dashboard/follow-ups/ /people/ /dashboard/mail/; do
  [ "$(code "$address")" = 302 ] || { echo "   $address did not answer"; good=; }
done
(cd "$LIVE" && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" manage.py check >/dev/null) || { echo "   the live code does not pass its own check"; good=; }
diff -rq -x __pycache__ -x '*.pyc' -x dev.sqlite3 "$HERE/new/config" "$LIVE/config" >/dev/null || { echo "   the live code is not the new code"; good=; }
[ -n "$good" ] || undo
trap - ERR INT TERM
echo "Done. The Audience groups and name fix are live. To undo: copy the files in $KEEP back into $LIVE/config and run kill -HUP \$(systemctl show -p MainPID --value diginorth)."
