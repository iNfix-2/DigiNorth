"""Who is counted, in one place, so every report uses the same people and says which ones.

Reports on 21 to 24 December used three different member counts (34, 36 and 39) because each script picked its own.
They are reconciled here:

    40  active member workspaces of every kind
    39  ... without John's own member view (it still had the 3 test accounts in it)
    36  real members: also without the test accounts (MEMBERS below)
    34  real members enrolled in a cohort (ENROLLED below)

A test account is a practice identity (development_only) or an address on a test domain. Staff are people with an active
management or ambassador workspace, or who coordinate a cohort: their member views are left out of member counts, and
their replies count as staff replies wherever they write from.
"""
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from config.accounts.models import Role, RoleAssignment

TEST_DOMAINS = ("m.digi02.org",)
# The Christmas and New Year break in Nigeria. Absence in it is reported as absence, never as disengagement.
HOLIDAYS = (("2026-12-24", "2027-01-03"),)

POPULATIONS = (
    ("accounts", "Registered accounts", "People with a DigiNorth sign-in, members or not, without staff and test accounts."),
    ("applicants", "Applicants", "Everyone who started a registration (gave an email address), without test addresses."),
    ("sent", "Applications sent", "Applicants who pressed Send on the application."),
    ("approved", "Approved", "Applicants the team approved, whether or not they then set up an account."),
    ("members", "Members", "Real members with an active member workspace and an active membership. The usual denominator."),
    ("enrolled", "Enrolled", "Members enrolled in a cohort."),
    ("not_set_up", "Approved without an account", "Approved, but no member workspace yet: they have to set up an account first."),
    ("seen", "Members with recorded activity", "Members with at least one page visit in the period (visits are recorded from 21 Dec 2026)."),
    ("contributors", "Meaningful contributors", "Members who did something another person can see: a post or reply with real words, "
                                               "an answer, handed-in work or a request to join a team. Private drafts, cheers and "
                                               "meeting replies are counted separately."),
    ("returning", "Returning members", "Members who visited on two or more different days in the period."),
    ("quiet", "Not seen in 14 days", "Members with no visit in the last 14 days. During a holiday this is absence, not disengagement."),
)
LABELS = {key: label for key, label, _ in POPULATIONS}


def tracking_start():
    """When page visits began to be recorded. Nothing before it can be a baseline."""
    from config.engage.models import Visit
    return Visit.objects.order_by("started").values_list("started", flat=True).first()


def day_in_holiday(day):
    day = day.isoformat()
    return any(start <= day <= end for start, end in HOLIDAYS)


def in_holiday(moment):
    return day_in_holiday(timezone.localtime(moment).date())


def test_identity_q(prefix="identity__"):
    query = Q(**{f"{prefix}development_only": True})
    for domain in TEST_DOMAINS:
        query |= Q(**{f"{prefix}email__iendswith": "@" + domain})
    return query


def staff_identities():
    """Identity ids of staff: an active management or ambassador workspace, or a cohort coordinator."""
    from config.operations.models import Cohort
    ids = set(RoleAssignment.objects.filter(active=True, role__in=(Role.MANAGEMENT, Role.AMBASSADOR))
              .exclude(test_identity_q()).values_list("identity_id", flat=True))
    ids |= set(Cohort.objects.values_list("coordinators__identity_id", flat=True)) - {None}
    return ids


def members():
    """Real members: an active member workspace and an active membership, not a test account, not staff."""
    from config.people.models import Membership
    active = Membership.objects.filter(status="active").values_list("identity_id", flat=True)
    return (RoleAssignment.objects.filter(role=Role.MEMBER, active=True, identity_id__in=active)
            .exclude(test_identity_q()).exclude(identity_id__in=staff_identities()).select_related("identity__user"))


def member_ids():
    return set(members().values_list("pk", flat=True))


def enrolled_ids():
    from config.operations.models import Enrollment
    identities = set(Enrollment.objects.filter(cohort__status__in=("planned", "active")).values_list("member__identity_id", flat=True))
    return {pk for pk, identity in members().values_list("pk", "identity_id") if identity in identities}


def is_staff_workspace(workspace_id, staff=None):
    staff = staff_identities() if staff is None else staff
    identity = RoleAssignment.objects.filter(pk=workspace_id).values_list("identity_id", flat=True).first()
    return identity in staff


def meaningful(start, end, ids=None):
    """{workspace id: first moment} of visible, meaningful contributions in [start, end)."""
    from config.engage.models import Answer, Comment, JoinRequest, Post
    from config.engage.participation import SUBSTANTIAL
    from config.operations.models import Submission
    ids = member_ids() if ids is None else ids
    found = {}

    def add(workspace, moment):
        if workspace in ids and (workspace not in found or moment < found[workspace]):
            found[workspace] = moment
    for workspace, moment, body in Post.objects.filter(author_id__in=ids, hidden=None, created__gte=start, created__lt=end).values_list("author_id", "created", "body"):
        if len(" ".join(body.split())) >= SUBSTANTIAL:
            add(workspace, moment)
    for workspace, moment, body in Comment.objects.filter(author_id__in=ids, hidden=None, created__gte=start, created__lt=end).values_list("author_id", "created", "body"):
        if len(" ".join(body.split())) >= SUBSTANTIAL:
            add(workspace, moment)
    for workspace, moment in Answer.objects.filter(member_id__in=ids, created__gte=start, created__lt=end).values_list("member_id", "created"):
        add(workspace, moment)
    for workspace, moment in Submission.objects.filter(author_id__in=ids, created__gte=start, created__lt=end).values_list("author_id", "created"):
        add(workspace, moment)
    for workspace, moment in JoinRequest.objects.filter(member_id__in=ids, created__gte=start, created__lt=end).values_list("member_id", "created"):
        add(workspace, moment)
    return found


def counts(start=None, end=None):
    """Each population with its number, for [start, end) where a period matters (default: the last 7 days)."""
    from django.contrib.auth import get_user_model
    from config.engage.models import Visit
    from config.people.models import ApplicantIntake, RegistrationApproval
    end = end or timezone.now()
    start = start or end - timedelta(days=7)
    staff = staff_identities()
    ids = member_ids()
    intakes = ApplicantIntake.objects.exclude(**{"email__iendswith": "@" + TEST_DOMAINS[0]})
    users = (get_user_model().objects.filter(is_active=True).exclude(email_identity__development_only=True)
             .exclude(email_identity__email__iendswith="@" + TEST_DOMAINS[0]).exclude(email_identity__id__in=staff))
    approved = RegistrationApproval.objects.filter(intake__in=intakes)
    with_ws = set(RoleAssignment.objects.filter(role=Role.MEMBER).values_list("identity_id", flat=True))
    visits = Visit.objects.filter(workspace_id__in=ids, started__gte=start, started__lt=end)
    days = {}
    for workspace, moment in visits.values_list("workspace_id", "started"):
        days.setdefault(workspace, set()).add(timezone.localtime(moment).date())
    recent = set(Visit.objects.filter(workspace_id__in=ids, started__gte=end - timedelta(days=14)).values_list("workspace_id", flat=True))
    return {
        "accounts": users.count(),
        "applicants": intakes.count(),
        "sent": intakes.exclude(application=None).count(),
        "approved": approved.count(),
        "members": len(ids),
        "enrolled": len(enrolled_ids()),
        "not_set_up": approved.exclude(intake__identity_id__in=with_ws).count(),
        "seen": len(days),
        "contributors": len(meaningful(start, end, ids)),
        "returning": sum(1 for found in days.values() if len(found) >= 2),
        "quiet": len(ids - recent),
        "start": start, "end": end, "partial": bool(tracking_start() and start < tracking_start()),
        "holiday": in_holiday(end) or in_holiday(start),
    }
