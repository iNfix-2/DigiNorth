# Rehearsal only, run with the throwaway copy's manage.py (its own SQLite database, synthetic people).
# Default: give the member who hasn't started Week 1 (Amina, amina.first) and the manager (Daniel Okafor) a password so
# the rehearsal client can sign in. STATE=1: report what Release 1 left in the database, using plain SQL so it also runs
# with the old code (which no longer knows the new tables).
import os
import sys

from django.conf import settings
from django.db import connection

assert str(settings.DATABASES["default"]["NAME"]).startswith("/tmp/claude-1000/"), "rehearsal copy only"

if os.environ.get("STATE"):
    tables = set(connection.introspection.table_names())
    with connection.cursor() as c:
        def one(sql):
            c.execute(sql)
            return c.fetchone()[0]
        c.execute("PRAGMA table_info(engage_visit)")
        device = any(row[1] == "device" for row in c.fetchall())
        print("new tables:", ", ".join(sorted(t for t in tables if t in ("engage_firststep", "engage_responder", "engage_replyassignment",
                                                                         "engage_responderaway", "behaviour_event", "behaviour_finding",
                                                                         "behaviour_report"))) or "none")
        print("visits column 'device':", "there" if device else "gone")
        if "engage_firststep" in tables:
            print("first steps:", one("select count(*) from engage_firststep"), "| shared:", one("select count(*) from engage_firststep where post_id is not null"))
        if "behaviour_report" in tables:
            print("reports:", one("select count(*) from behaviour_report"), "| register entries:", one("select count(*) from behaviour_finding"))
        print("Amina's posts:", one("select count(*) from engage_post p join accounts_roleassignment r on p.author_id=r.id join accounts_emailidentity e on r.identity_id=e.id where e.email='amina.first@example.com'"))
        print("Amina's Week 1 part 1:", one("select count(*) from engage_draft d join accounts_roleassignment r on d.author_id=r.id join accounts_emailidentity e on r.identity_id=e.id where e.email='amina.first@example.com' and d.data like '%off campus%'"))
        print("visits:", one("select count(*) from engage_visit"), "| by phone:", one("select count(*) from engage_visit where device='phone'") if device else "-")
    sys.exit(0)

from config.accounts.models import EmailIdentity  # noqa: E402

for email in ("amina.first@example.com", "daniel.okafor@example.com"):
    user = EmailIdentity.objects.get(email=email).user
    user.set_password("release1-rehearsal")
    user.save(update_fields=["password"])
    print(f"{email}: can sign in")
