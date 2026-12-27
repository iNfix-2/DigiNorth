# Read-only: why approved members still have unsent applications, and who genuinely still needs one. Writes nothing.
# Output names people, so it is kept in the package's review folder for authorised staff only.
from collections import Counter
from django.db import transaction
from django.utils import timezone
from config.accounts.models import RoleAssignment
from config.operations.models import Enrollment, Task
from config.people.models import ApplicantIntake, Membership, RegistrationApproval, MemberActivityEvent, PortalApplication

IDEA8 = {18, 22, 45, 52, 17, 32, 35, 50}
L = lambda d: timezone.localtime(d).strftime("%d %b %H:%M") if d else "-"
with transaction.atomic():
    intakes = ApplicantIntake.objects.exclude(email__iendswith="@m.digi02.org").select_related("identity__user").order_by("pk")
    first_portal = PortalApplication.objects.order_by("pk").values_list("pk", flat=True).first()
    print("portal applications:", PortalApplication.objects.count(), "| first submitted:",
          L(getattr(PortalApplication.objects.order_by("pk").first(), "created", None) or getattr(PortalApplication.objects.order_by("pk").first(), "submitted", None)))
    print("PortalApplication fields:", [f.name for f in PortalApplication._meta.fields][:14])
    groups = Counter(); rows = []
    for i in intakes:
        if i.application_id: continue
        appr = RegistrationApproval.objects.filter(intake=i).first()
        ws = RoleAssignment.objects.filter(identity=i.identity, role="member").first() if i.identity_id else None
        ms = Membership.objects.filter(identity=i.identity).first() if i.identity_id else None
        enr = Enrollment.objects.filter(member=ms).count() if ms else 0
        wk1 = Task.objects.filter(assignee=ws, title__startswith="Week 1").first() if ws else None
        last = MemberActivityEvent.objects.filter(intake=i).order_by("-at").first()
        u = i.identity.user if i.identity_id else None
        if not appr: g = "A. not approved: application is how they are reviewed"
        elif not ws: g = "B. approved, no member workspace"
        elif not ws.active: g = "C. approved, workspace inactive"
        elif ms and ms.status != "active": g = f"D. approved, membership {ms.status}"
        elif enr: g = "E. approved, active member, enrolled"
        else: g = "F. approved, active member, not enrolled"
        groups[g] += 1
        rows.append((g, i.pk, i.name[:28], L(i.requested), L(appr.approved_at if appr else None), ",".join(i.confirmed) or "-",
                     "idea8" if i.pk in IDEA8 else "", f"ws{ws.pk}" if ws else "-", ms.status if ms else "-", enr,
                     wk1.status if wk1 else "-", L(u.last_login) if u else "-", (last.action[:30] + " " + L(last.at)) if last else "-"))
    print("\nUNSENT APPLICATIONS BY GROUP:", sum(groups.values()))
    for g, n in sorted(groups.items()): print(f"  {n:3}  {g}")
    print("\nintake | name | registered | approved | steps confirmed | idea8 | workspace | membership | enrolments | week1 | last sign-in | last applicant-portal activity")
    for r in sorted(rows): print("  " + " | ".join(str(x) for x in r))
    print("\nTHE EIGHT FROM THE IDEA-STEP REPORT:")
    for i in ApplicantIntake.objects.filter(pk__in=IDEA8).order_by("pk"):
        print(f"  intake {i.pk}: sent={bool(i.application_id)} approved={RegistrationApproval.objects.filter(intake=i).exists()} draft idea={'later' if i.draft.get('idea') == {'later': True} else ('yes' if i.draft.get('idea') else 'no')} confirmed={','.join(i.confirmed)}")
    print("\nAPPROVALS BY DATE:", sorted(Counter(timezone.localtime(a.approved_at).strftime('%m-%d') for a in RegistrationApproval.objects.all()).items()))
    print("APPLICATIONS SENT BY DATE:", sorted(Counter(timezone.localtime(getattr(p, 'created', None) or getattr(p, 'submitted')).strftime('%m-%d') for p in PortalApplication.objects.all()).items()) if PortalApplication.objects.exists() else "-")
    print("SENT, APPROVED BEFORE SENDING:", sum(1 for i in intakes if i.application_id and RegistrationApproval.objects.filter(intake=i).exists() and (getattr(i.application, 'created', None) or getattr(i.application, 'submitted')) > i.approval.approved_at))
    transaction.set_rollback(True)
