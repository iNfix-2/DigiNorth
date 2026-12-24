# Rehearsal only: read amina.ready's interests and portfolio entries from the throwaway copy's database.
from config.people.models import Profile
from config.engage.models import PortfolioEntry
p = Profile.objects.filter(identity__email__iexact="amina.ready@example.com").first()
print("interests:", p.interests if p else None)
for e in PortfolioEntry.objects.filter(title__startswith="Rehearsal"):
    print("entry:", e.pk, e.title, e.visibility)
