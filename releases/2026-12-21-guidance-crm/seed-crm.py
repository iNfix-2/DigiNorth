"""Made-up CRM data for the private copy only: imported contacts, one tracked invitation campaign at every stage, a saved audience."""
import random
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from config.accounts.models import RoleAssignment
from config.operations import models as m
from config.people.models import ApplicantIntake

random.seed(7)
now = timezone.now()
manager = RoleAssignment.objects.get(identity__email="member.one@example.com")
firsts = ["Daniel", "Aisha", "Ibrahim", "Zainab", "Emeka", "Hadiza", "Yakubu", "Ruth", "Sadiq", "Blessing", "Musa", "Rahama", "Joseph",
          "Fatima", "Kabir", "Esther", "Nuhu", "Grace", "Lawal", "Maryam"]
lasts = ["Ibrahim", "Bala", "Okeke", "Danjuma", "Yusuf", "Audu", "Gambo", "Haruna", "Peters", "Shehu"]
sources = [("AFIT Outreach", "Air Force Institute of Technology", "Kaduna"), ("Kaduna Polytechnic Outreach", "Kaduna Polytechnic", "Kaduna")]
interests = ["Software development", "Data and AI", "Product design", "Hardware and IoT", "Cybersecurity"]
contacts = []
for index in range(80):
    first, last = firsts[index % len(firsts)], lasts[(index * 3) % len(lasts)]
    source, school, town = sources[0] if index < 50 else sources[1]
    contact = m.MailContact.objects.create(name=f"{first} {last}", email=f"{first.lower()}.{last.lower()}{index}@student.example.com")
    acquisition = m.ContactAcquisition.objects.create(contact=contact, source=source, institution=school, location=town,
                                                      interest=random.choice(interests), phone=f"0803{index:07d}")
    m.ContactAcquisition.objects.filter(pk=acquisition.pk).update(imported_at=now - timedelta(days=6, hours=index % 5))
    contacts.append(contact)


def campaign(subject, body, people, delay=0, days_ago=5):
    mail = m.SharedMail.objects.create(key=uuid4(), author=manager.identity, workspace=manager, individual=True, folder="sent", subject=subject,
                                       body=body, html="".join(f"<p>{line}</p>" for line in body.splitlines()), unread=False,
                                       compose={"summary": {"label": "Imported contacts", "total": len(people)}})
    m.SharedMail.objects.filter(pk=mail.pk).update(created=now - timedelta(days=days_ago))
    reminder = m.SharedMail.objects.create(key=uuid4(), author=manager.identity, workspace=manager, individual=True, folder="sent",
                                           subject="Reminder: " + subject, body="A quick reminder.", html="<p>A quick reminder.</p>", unread=False) if delay else None
    item = m.OutreachCampaign.objects.create(mail=mail, delay_days=delay, reminder_mail=reminder)
    sent_at = now - timedelta(days=days_ago)
    for index, contact in enumerate(people):
        status = "failed" if index % 15 == 14 else "bounced" if index % 23 == 22 else "delivered" if index % 9 else "sent"
        provider = f"seed-{uuid4()}"
        delivery = m.MailDelivery.objects.create(mail=mail, email=contact.email, name=contact.name, status=status, due=sent_at,
                                                 sent_at=sent_at if status != "failed" else None, provider_id=provider if status != "failed" else "",
                                                 subject=subject, reason="The address did not accept it." if status == "bounced" else "")
        row = m.OutreachRecipient.objects.create(campaign=item, contact=contact, delivery=delivery)
        if status == "delivered":
            m.ProviderWebhookEvent.objects.create(event_id=f"evt-{uuid4()}", event_type="email.delivered", provider_id=provider,
                                                  payload={"data": {"to": [contact.email]}})
            row.received = sent_at + timedelta(minutes=2)
            if index % 3 != 2:
                row.clicked = sent_at + timedelta(hours=2 + index)
                if index % 4 == 0:
                    intake = ApplicantIntake.objects.create(email=contact.email, name=contact.name)
                    row.registration, row.registered = intake, sent_at + timedelta(days=1, hours=index)
            row.save()
    return item


campaign("Join the DigiNorth community", "Hello,\nDigiNorth is a community for young builders in Kaduna.\nJoin us to learn, build and share.", contacts[:60], delay=3)
campaign("Demo day invitation", "Hello,\nCome and see what our members built this term.", contacts[50:80], days_ago=2)
clicked = m.MailContact.objects.filter(pk__in=m.OutreachRecipient.objects.filter(clicked__isnull=False, registered__isnull=True).values("contact_id"))
saved = m.SavedMailAudience.objects.create(name="Clicked but not registered", metric="unregistered_click", source_label="Join the DigiNorth community")
saved.contacts.set(clicked)
print(f"Seeded {len(contacts)} contacts, 2 campaigns, saved audience of {clicked.count()}.")
