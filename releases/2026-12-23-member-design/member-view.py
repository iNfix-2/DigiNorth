"""Live data, John's request on 2026-12-23: give his own account a member workspace (DigiNorth Ecosystem), so he can switch
to the member design from his account menu. His management workspaces stay as they are, and management stays his default.

Adds one RoleAssignment (member, ecosystem, not default). The existing signal adds his Membership (active). Sends nothing.
  DRY=1 (default) shows what would happen and saves nothing.   DRY=0 saves it.
  UNDO=1 switches the member workspace off again (and the membership to inactive); nothing is deleted.
Run with the live code:  venv/bin/python manage.py shell < ../Diginorth-member-design/member-view.py
"""
import os

from django.db import transaction

from config.accounts.models import Role, RoleAssignment, Scope
from config.people.models import Membership, MembershipStatus

dry = os.environ.get("DRY", "1") != "0"
undo = os.environ.get("UNDO") == "1"
with transaction.atomic():
    owner = RoleAssignment.objects.select_related("identity__user").get(pk=1, role=Role.MANAGEMENT)
    identity = owner.identity
    print(f"Account: {identity.user.get_full_name()} (management workspaces: "
          f"{list(RoleAssignment.objects.filter(identity=identity, role=Role.MANAGEMENT).values_list('pk', 'scope'))})")
    member = RoleAssignment.objects.filter(identity=identity, role=Role.MEMBER, scope=Scope.ECOSYSTEM).first()
    if undo:
        if member is None or not member.active:
            print("No active member workspace to switch off.")
        else:
            member.active = False
            member.save(update_fields=["active"])
            Membership.objects.filter(identity=identity, scope=Scope.ECOSYSTEM).update(status=MembershipStatus.INACTIVE)
            print(f"Switched off member workspace {member.pk}; membership set to inactive.")
    elif member and member.active:
        print(f"Already has member workspace {member.pk}.")
    else:
        if member:
            member.active = True
            member.save(update_fields=["active"])
        else:
            member = RoleAssignment.objects.create(identity=identity, role=Role.MEMBER, scope=Scope.ECOSYSTEM, active=True, is_default=False)
        membership = Membership.objects.get(identity=identity, scope=Scope.ECOSYSTEM)
        if membership.status != MembershipStatus.ACTIVE:
            membership.status = MembershipStatus.ACTIVE
            membership.save(update_fields=["status"])
        print(f"{'Would add' if dry else 'Added'} member workspace {member.pk} (ecosystem, not default); membership {membership.pk}: {membership.status}.")
        print("Default workspace still:", RoleAssignment.objects.filter(identity=identity, is_default=True).values_list("pk", "role", "scope").first())
    if dry:
        transaction.set_rollback(True)
        print("Dry run: nothing was saved.")
