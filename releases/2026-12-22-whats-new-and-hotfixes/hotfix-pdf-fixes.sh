#!/bin/bash
# The three dashboard fixes from the 22 December follow-ups PDF:
#   1. Home: "Total members" becomes "Active members" (linked to the filtered People list) and "Accepted invitations".
#   2. Settings: orientation text cannot be saved without choosing who confirms it (until then members see "Not open yet").
#   3. Replies: a "Re:" answer to something DigiNorth sent counts as a reply even when the mail program dropped the thread,
#      and member messages with no answer yet show on Home ("1 message from a member is waiting") until answered or archived.
# Five files change (three code files, two test files). No database or style changes.
# The live versions are kept in hotfix-pdf-fixes/ and go back by themselves if a check fails.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
LIVE=${LIVE:-/home/digihosting/Documents/Apzs/Diginorth}
SITE=${SITE:-http://127.0.0.1:8163}
PYTHON=${PYTHON:-$LIVE/venv/bin/python}
FILES="dashboard/live.py people/followup_queue.py people/forms.py test_dashboard.py test_followup_queue.py"
KEEP="$HERE/hotfix-pdf-fixes"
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
echo "Done. The three dashboard fixes are live. To undo: copy the files in $KEEP back into $LIVE/config and run kill -HUP \$(systemctl show -p MainPID --value diginorth)."
