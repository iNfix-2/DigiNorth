# Rehearsal only, run with the throwaway copy's manage.py (its own SQLite database). Two applicants who have chosen
# "Idea development" and stand at the idea step, as Temitayo, Goar, Dwight and George do on live. Or, with STATE=1,
# report where they are now.
import os
import sys
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model

from config.accounts.models import EmailIdentity
from config.people.models import ApplicantIntake, PortalApplication
from config.people.portal_forms import PersonalForm

assert str(settings.DATABASES["default"]["NAME"]).startswith("/tmp/claude-1000/"), "rehearsal copy only"
PEOPLE = (("Skip Waiting", "skip.waiting@example.com"), ("Skip Sending", "skip.sending@example.com"))

if os.environ.get("STATE"):
    for name, email in PEOPLE:
        row = ApplicantIntake.objects.get(email=email)
        app = PortalApplication.objects.filter(email=email).first()
        print(f"{name}: idea in draft={row.draft.get('idea')!r} idea confirmed={'idea' in row.confirmed} | application="
              f"{'sent, idea record ' + str(hasattr(app, 'idea')) if app else 'not sent'}")
    sys.exit(0)

for name, email in PEOPLE:
    first, last = name.split()
    user = get_user_model().objects.create_user(username=uuid4().hex, email=email, first_name=first, last_name=last,
                                                password="ideaskip-rehearsal")
    identity = EmailIdentity.objects.create(user=user, email=email)
    form = PersonalForm({"full_name": name, "email": email, "phone": "+234 800 1234567", "institution": "KASU",
                         "field": "Engineering", "current_status": "Undergraduate"})
    assert form.is_valid(), form.errors
    ApplicantIntake.objects.create(email=email, name=name, identity=identity, confirmed=["personal", "interests"],
                                   draft={"personal": form.cleaned_data, "interests": {"interests": ["Idea development"]}})
    print(f"{name}: at the idea step")
