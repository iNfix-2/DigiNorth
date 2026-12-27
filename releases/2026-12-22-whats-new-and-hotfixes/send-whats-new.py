# Today's "what's new" email to everyone, and the activity emails switched on. Run on the LIVE site AFTER go-live.sh:
#   cd /home/digihosting/Documents/Apzs/Diginorth && DRY=1 venv/bin/python manage.py shell < ../Diginorth-polish/send-whats-new.py
#   cd /home/digihosting/Documents/Apzs/Diginorth && venv/bin/python manage.py shell < ../Diginorth-polish/send-whats-new.py
# With DRY=1 it only counts. Otherwise it writes one email per person (never twice: each has its own key) and sends them.
import os

from config.accounts.models import RoleAssignment
from config.engage import delivery, news
from config.engage.models import Email, Switch

dry = os.environ.get("DRY") == "1"
actor = RoleAssignment.objects.get(pk=1)  # The DigiNorth management account, as on the Engagement page.
news.launch(dry_run=True)
if not dry:
    row, _ = Switch.objects.get_or_create(key="news")
    row.on, row.changed_by = True, actor
    row.save()
    print("Activity emails: switched on")
    print("Written now:", news.launch())
    print("Sent now:", delivery.send_pending(limit=60))
    today = Email.objects.filter(kind=Email.Kind.NEWS, key__endswith=news.LAUNCH)
    print("Today's emails:", {status: today.filter(status=status).count() for status in Email.Status.values if today.filter(status=status).exists()})
