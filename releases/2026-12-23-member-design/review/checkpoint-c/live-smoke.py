"""After go-live: open every member page as every active member, against the live database, and roll everything back.

Each member's visit runs inside its own transaction that is always rolled back, so nothing is saved (no session, no
activity record, no profile row, no email: mail is only queued in the database, and on_commit hooks never run).
Prints status codes and workspace numbers only, never names or content.
Run:  cd Diginorth && venv/bin/python manage.py shell < ../Diginorth-member-design/review/checkpoint-c/live-smoke.py
"""
import collections
import traceback

from django.db import transaction
from django.test import Client
from django.urls import reverse

from config.accounts.models import Role, RoleAssignment
from config.accounts.access import WORKSPACE_SESSION_KEY

PAGES = [reverse("dashboard"), reverse("operations:index", args=["work"]), reverse("operations:index", args=["meetings"]),
         reverse("operations:index", args=["programs"]), reverse("operations:inbox"), reverse("operations:account"),
         reverse("open-projects"), reverse("open-projects") + "?tab=for-you", reverse("open-projects") + "?tab=teams",
         reverse("community-feed"), reverse("members"), reverse("portfolio"), reverse("member-welcome"), reverse("challenges")]


class Rollback(Exception):
    pass


members = list(RoleAssignment.objects.filter(role=Role.MEMBER, active=True, identity__development_only=False)
               .select_related("identity__user").order_by("pk"))
results, problems, shells = collections.Counter(), [], collections.Counter()
for workspace in members:
    try:
        with transaction.atomic():
            client = Client(HTTP_HOST="diginorth.net", raise_request_exception=True)
            client.force_login(workspace.identity.user)
            session = client.session
            session[WORKSPACE_SESSION_KEY] = workspace.pk
            session.save()
            for address in PAGES:
                try:
                    response = client.get(address, secure=True)
                except Exception as error:  # noqa: BLE001
                    frame = traceback.extract_tb(error.__traceback__)[-1]
                    problems.append((workspace.pk, address, type(error).__name__, f"{frame.filename.split('config/')[-1]}:{frame.lineno}"))
                    continue
                results[(address, response.status_code)] += 1
                if response.status_code == 200:
                    shells[address, b'class="m-ui' in response.content] += 1
            raise Rollback
    except Rollback:
        pass

print(f"{len(members)} active members, {len(PAGES)} pages each")
for (address, status), count in sorted(results.items()):
    print(f"  {status}  {address:40} {count}")
print("member design shown:", {f"{a} {'yes' if s else 'NO'}": c for (a, s), c in sorted(shells.items()) if not s} or "on every 200 page")
print("errors:", len(problems))
for row in problems[:20]:
    print("  ", row)
