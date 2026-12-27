from dataclasses import dataclass

from pages.models import CommunityRegistration, EmailSuppression, HackathonIdeaSubmission, HackathonInvitation


@dataclass(frozen=True)
class Recipient:
    email: str
    name: str
    source_type: str
    source_object_id: int


def resolve_audience(audience, *, ordering="oldest"):
    direction = "created_at" if ordering == "oldest" else "-created_at"
    if audience == "community_all":
        queryset, source = CommunityRegistration.objects.filter(announcement_consent=True), "community"
    elif audience == "community_announcements":
        queryset, source = CommunityRegistration.objects.filter(announcement_consent=True), "community"
    elif audience == "hackathon_interested":
        queryset, source = CommunityRegistration.objects.filter(hackathon_interest=True, announcement_consent=True), "community"
    elif audience == "pending_invitation":
        invited = HackathonInvitation.objects.values_list("email", flat=True)
        queryset, source = CommunityRegistration.objects.filter(hackathon_interest=True, announcement_consent=True).exclude(email__in=invited), "community"
    elif audience == "invited":
        queryset, source = HackathonInvitation.objects.all(), "invitation"
    elif audience == "submitters":
        queryset, source = HackathonIdeaSubmission.objects.all(), "submission"
    elif audience in {"under_review", "shortlisted", "finalists", "winners", "rejected"}:
        status = "finalist" if audience == "finalists" else audience.rstrip("s")
        queryset, source = HackathonIdeaSubmission.objects.filter(status=status), "submission"
    else:
        return []
    suppressed = set(EmailSuppression.objects.values_list("email", flat=True))
    unique = {}
    for record in queryset.order_by(direction):
        email = record.email.strip().lower()
        if email and email not in suppressed and email not in unique:
            unique[email] = Recipient(email, getattr(record, "full_name", ""), source, record.pk)
    return list(unique.values())
