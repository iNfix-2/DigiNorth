#!/bin/bash
# Build the throwaway MySQL 8.0.46 copy of live data that the rehearsal runs on, then remove names from it.
#
# Live is only READ: manage.py dumpdata exports the data to a private file in the scratchpad (deleted at the end).
# The copy lives in a container whose database sits in memory (tmpfs), on 127.0.0.1:3398, and is migrated with the live
# code, so it starts exactly where live is today. Two rehearsal sign-ins (one manager, one member) get throwaway passwords.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
PACKAGE=$(cd "$HERE/../.." && pwd)
R=${R:-/tmp/claude-1000/s/251616821736/scratchpad/rehearsal-learning}
SOURCE_LIVE=/home/digihosting/Documents/Apzs/Diginorth
PYTHON=$SOURCE_LIVE/venv/bin/python
NAME=learning-mysql-parity
case "$R" in /tmp/claude-1000/*) ;; *) echo "The rehearsal folder must be in the scratchpad."; exit 1;; esac
umask 077
mkdir -p "$R"
[ -s "$PACKAGE/staging/.parity-db-password" ] || head -c 30 /dev/urandom | base64 | tr -d '/+=' > "$PACKAGE/staging/.parity-db-password"
PW=$(cat "$PACKAGE/staging/.parity-db-password")

echo "== a fresh throwaway MySQL 8.0.46 (in memory) on 127.0.0.1:3398"
docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" --tmpfs /var/lib/mysql:rw,size=2g -e MYSQL_ROOT_PASSWORD="$PW" -e MYSQL_DATABASE=learning_parity \
  -e MYSQL_INITDB_SKIP_TZINFO=yes -p 127.0.0.1:3398:3306 mysql:8.0.46 --character-set-server=utf8mb4 --collation-server=utf8mb4_0900_ai_ci >/dev/null
for i in $(seq 1 90); do
  docker exec "$NAME" mysqladmin -uroot -p"$PW" ping --silent 2>/dev/null && docker logs "$NAME" 2>&1 | grep -q "ready for connections.*3306" && break
  sleep 2
done

echo "== reading live data (read-only export)"
(cd "$SOURCE_LIVE" && PYTHONDONTWRITEBYTECODE=1 timeout 900 "$PYTHON" manage.py dumpdata --natural-foreign --natural-primary \
  -e contenttypes -e auth.permission -e sessions -e admin.logentry -o "$R/live.json" 2>&1 | grep -v "W036\|HINT\|WARNINGS\|System check\|^$" || true)
[ -s "$R/live.json" ] || { echo "The export is empty."; exit 1; }
# Permission lists point at apps the site no longer has; the rehearsal doesn't use permissions, so they are left out.
"$PYTHON" -I -c '
import json, sys
rows = json.load(open(sys.argv[1]))
for row in rows:
    row["fields"].pop("user_permissions", None)
    if row["model"] == "auth.group":
        row["fields"].pop("permissions", None)
json.dump(rows, open(sys.argv[1], "w"))
' "$R/live.json"

echo "== a copy of the live code, pointed at the throwaway database"
rm -rf "$R/live"; mkdir -p "$R/live" "$R/files"
rsync -a --exclude __pycache__ --exclude '*.pyc' "$SOURCE_LIVE/config" "$SOURCE_LIVE/core" "$SOURCE_LIVE/manage.py" "$R/live/"
cat > "$R/live/.env" <<EOF
DJANGO_DEBUG=0
DJANGO_SECRET_KEY=rehearsal-only-$(head -c 36 /dev/urandom | base64 | tr -d '/+=')
DJANGO_ALLOWED_HOSTS=diginorth.net,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=https://diginorth.net
DJANGO_TIME_ZONE=Africa/Lagos
DJANGO_TRUST_HTTPS_PROXY=1
DIGINORTH_DATABASE_BACKEND=mysql
MYSQL_DB=learning_parity
MYSQL_USER=root
MYSQL_PASSWORD=$PW
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3398
DIGINORTH_WORK_FILE_ROOT=$R/files
RESEND_API_KEY=
RESEND_FROM_EMAIL=
RESEND_WEBHOOK_SECRET=
DIGINORTH_RECEIVING_API_KEY=
DIGINORTH_DIGIMAIL_CLIENT_ID=rehearsal-placeholder
DIGINORTH_DIGIMAIL_CLIENT_SECRET=rehearsal-placeholder
PUBLIC_BASE_URL=https://diginorth.net
STATIC_ROOT=$R/static
EOF
copy_manage() { (cd "$R/live" && set -a && . ./.env && set +a && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" manage.py "$@" 2>&1 | grep -v "W036\|HINT\|WARNINGS\|System check\|^$"); }

echo "== loading it, then removing names"
copy_manage migrate --noinput | tail -1
copy_manage loaddata "$R/live.json" | tail -1
rm -f "$R/live.json"
copy_manage shell < "$PACKAGE/staging/pseudonymise_copy.py" | tail -2
cat > "$R/logins.py" <<'EOF'
import secrets
from config.behaviour.bi.scope import can_use
from config.behaviour.populations import members
from config.accounts.models import RoleAssignment
manager = next(w for w in RoleAssignment.objects.filter(role="management", active=True).select_related("identity__user").order_by("pk") if can_use(w))
member = members().order_by("pk").first()
with open(__import__("os").environ["LOGINS"], "w") as fh:
    for w in (manager, member):
        password = "rehearsal-" + secrets.token_urlsafe(12)
        w.identity.user.set_password(password); w.identity.user.save()
        fh.write(f"{w.identity.email} {password}\n")
print("rehearsal sign-ins set for one manager and one member")
EOF
(cd "$R/live" && set -a && . ./.env && set +a && LOGINS="$PACKAGE/staging/.parity-login" PYTHONDONTWRITEBYTECODE=1 "$PYTHON" manage.py shell < "$R/logins.py" 2>&1 | tail -1)
chmod 600 "$PACKAGE/staging/.parity-login"
echo "ready: learning_parity has live's data with names removed, at live's database state"
