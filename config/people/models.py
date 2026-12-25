from uuid import uuid4

from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

from config.accounts.models import EmailIdentity, Role, RoleAssignment, Scope


class MembershipStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    ON_HOLD = "on_hold", "On hold"
    INACTIVE = "inactive", "Inactive"


class SupportStatus(models.TextChoices):
    TRACK = "track", "On track"
    SUPPORT = "support", "Needs support"
    FOLLOWUP = "followup", "Follow-up required"
    INACTIVE = "inactive", "Not active"


class CaseStatus(models.TextChoices):
    OPEN = "open", "Open"
    PROGRESS = "progress", "In progress"
    WAITING = "waiting", "Awaiting member"
    ESCALATED = "escalated", "Escalated to management"
    RESOLVED = "resolved", "Resolved"
    CLOSED = "closed", "Closed"


class FollowStatus(models.TextChoices):
    SCHEDULED = "scheduled", "Scheduled"
    COMPLETE = "complete", "Complete"
    ESCALATED = "escalated", "Escalated"


class AppointmentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    AWAITING_ACTIVATION = "awaiting_activation", "Awaiting activation"
    ACTIVE = "active", "Active"
    DECLINED = "declined", "Declined"
    EXPIRED = "expired", "Expired"
    SUSPENDED = "suspended", "Suspended"
    ENDED = "ended", "Ended"
    REVOKED = "revoked", "Revoked"


class ApplicationStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    SUBMITTED = "submitted", "Submitted"
    REVIEW = "review", "Under review"
    CLARIFY = "clarify", "Clarification required"
    ACCEPTED = "accepted", "Accepted"
    WAITLISTED = "waitlisted", "Waitlisted"
    REJECTED = "rejected", "Rejected"
    WITHDRAWN = "withdrawn", "Withdrawn"


class Capability(models.TextChoices):
    MEMBERS = "members", "Edit membership"
    SUPPORT = "support", "Assign member support"
    INVITE = "invite", "Record invitations"
    APPOINT = "appoint", "Appoint ambassadors"
    APPOINT_MANAGEMENT = "appoint_management", "Appoint management"
    REVIEW = "review", "Review applications"
    EXPORT = "export", "Export records"
    WORK = "work", "Manage work"
    WORK_REVIEW = "work_review", "Review assigned work"
    MEETINGS = "meetings", "Manage meetings"
    PROGRAMS = "programs", "Manage programs and progression"
    INNOVATION = "innovation", "Manage innovation"
    COMMUNITY = "community", "Manage community"
    REPORTS = "reports", "View operational audit and export insights"


class Profile(models.Model):
    identity = models.OneToOneField(EmailIdentity, on_delete=models.CASCADE, related_name="profile")
    phone = models.CharField(max_length=32, blank=True)
    location = models.CharField(max_length=150, blank=True)
    institution = models.CharField(max_length=150, blank=True)
    department = models.CharField(max_length=150, blank=True)
    academic_level = models.CharField(max_length=100, blank=True)
    education = models.CharField(max_length=250, blank=True)
    skills = models.CharField(max_length=300, blank=True)
    interests = models.CharField(max_length=300, blank=True)
    occupation = models.CharField(max_length=150, blank=True)
    biography = models.TextField(max_length=3000, blank=True)
    updated = models.DateTimeField(auto_now=True, null=True)
    photo = models.BinaryField(null=True, editable=False)


class ProgramReference(models.Model):
    scope = models.CharField(max_length=16, choices=Scope)
    name = models.CharField(max_length=150)
    academy = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["scope", "name"], name="people_unique_program")]

    def __str__(self):
        return self.name


class Membership(models.Model):
    identity = models.ForeignKey(EmailIdentity, on_delete=models.PROTECT, related_name="memberships")
    scope = models.CharField(max_length=16, choices=Scope)
    program = models.ForeignKey(ProgramReference, null=True, blank=True, on_delete=models.PROTECT)
    track = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=16, choices=MembershipStatus, default=MembershipStatus.ACTIVE)
    enrolled = models.BooleanField(default=False)
    joined = models.DateField(default=timezone.localdate)
    activated_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["identity", "scope"], name="people_unique_membership")]
        indexes = [models.Index(fields=["scope", "status"])]

    @property
    def reference(self):
        return f"DN-{self.identity_id:06d}"

    @property
    def name(self):
        return self.identity.user.get_full_name() or self.reference

    def __str__(self):
        return self.name


class Requirement(models.Model):
    class Source(models.TextChoices):
        ACCOUNT = "account", "Account creation"
        PERSONAL = "personal", "Personal profile"
        EDUCATION = "education", "Education information"
        INTEREST = "interest", "Program interest"
        REVIEW = "review", "Management review"
        GUIDELINES = "guidelines", "Community guidelines"
        ORIENTATION = "orientation", "Orientation"

    class Method(models.TextChoices):
        MEMBER = "member", "Member acknowledgement"
        MANAGEMENT = "management", "Management verification"
        AMBASSADOR = "ambassador", "Assigned ambassador verification"

    scope = models.CharField(max_length=16, choices=Scope)
    source = models.CharField(max_length=16, choices=Source)
    title = models.CharField(max_length=120)
    description = models.CharField(max_length=250)
    position = models.PositiveSmallIntegerField(default=0)
    weight = models.PositiveSmallIntegerField(default=1)
    required = models.BooleanField(default=True)
    method = models.CharField(max_length=16, choices=Method, blank=True)
    material = models.TextField(max_length=10000, blank=True)
    role = models.CharField(max_length=16, choices=[("member", "Member")], default="member")
    version = models.PositiveIntegerField(default=1, editable=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["scope", "source"], name="people_unique_requirement")]
        ordering = ["position", "pk"]


class RequirementCompletion(models.Model):
    member = models.ForeignKey(Membership, on_delete=models.CASCADE, related_name="onboarding_completions")
    requirement = models.ForeignKey(Requirement, on_delete=models.CASCADE)
    actor = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    completed_at = models.DateTimeField(auto_now_add=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["member", "requirement"], name="people_unique_completion")]


class RequirementReview(models.Model):
    class State(models.TextChoices):
        WAITING = "waiting", "Awaiting management"
        HOLD = "hold", "On hold"
        COMPLETE = "complete", "Complete"

    member = models.OneToOneField(Membership, on_delete=models.CASCADE)
    state = models.CharField(max_length=16, choices=State, default=State.WAITING)
    updated = models.DateTimeField(auto_now=True, null=True)


class WorkspaceGrant(models.Model):
    workspace = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="people_grants")
    capability = models.CharField(max_length=24, choices=Capability)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "capability"], name="people_unique_grant")]


class SupportAssignment(models.Model):
    member = models.ForeignKey(Membership, on_delete=models.PROTECT, related_name="support_assignments")
    ambassador = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="people_support")
    active = models.BooleanField(default=True)
    started_at = models.DateTimeField(default=timezone.now, null=True, editable=False)
    ended_at = models.DateTimeField(null=True, editable=False)
    status = models.CharField(max_length=16, choices=SupportStatus, default=SupportStatus.TRACK)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["member", "ambassador"], name="people_unique_support")]


class SupportCase(models.Model):
    assignment = models.ForeignKey(SupportAssignment, on_delete=models.PROTECT, related_name="cases")
    subject = models.CharField(max_length=160)
    description = models.TextField(max_length=3000)
    priority = models.CharField(max_length=16, choices=[("normal", "Normal"), ("high", "High")], default="normal")
    status = models.CharField(max_length=16, choices=CaseStatus, default=CaseStatus.OPEN)
    next_action = models.CharField(max_length=250, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)


class SupportNote(models.Model):
    case = models.ForeignKey(SupportCase, on_delete=models.PROTECT, related_name="notes")
    author = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    body = models.TextField(max_length=3000)
    created = models.DateTimeField(auto_now_add=True)


class FollowUp(models.Model):
    assignment = models.ForeignKey(SupportAssignment, on_delete=models.PROTECT, related_name="followups")
    subject = models.CharField(max_length=160)
    scheduled = models.DateTimeField(db_index=True)
    status = models.CharField(max_length=16, choices=FollowStatus, default=FollowStatus.SCHEDULED)
    outcome = models.TextField(max_length=3000, blank=True)


class Invitation(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        OUTSTANDING = "outstanding", "Outstanding"
        ACCEPTED = "accepted", "Accepted"
        EXPIRED = "expired", "Expired"
        REVOKED = "revoked", "Revoked"

    class EmailStatus(models.TextChoices):
        NOT_SENT = "not_sent", "Not sent"
        PENDING = "pending", "Pending"
        SENDING = "sending", "Sending"
        SENT = "sent", "Accepted by provider"
        DELIVERED = "delivered", "Delivered"
        SUPPRESSED = "suppressed", "Suppressed"
        FAILED = "failed", "Failed"
        UNCERTAIN = "uncertain", "Uncertain"

    reference = models.UUIDField(default=uuid4, unique=True, editable=False)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField()
    phone = models.CharField(max_length=32, blank=True)
    scope = models.CharField(max_length=16, choices=Scope)
    role = models.CharField(max_length=16, choices=Role, default=Role.MEMBER)
    responsibility = models.CharField(max_length=250, blank=True)
    invited_by = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    message = models.TextField(max_length=2000, blank=True)
    token_hash = models.CharField(max_length=64, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status, default=Status.DRAFT)
    email_status = models.CharField(max_length=16, choices=EmailStatus, default=EmailStatus.NOT_SENT)
    delivery_attempts = models.PositiveSmallIntegerField(default=0)
    last_attempt_at = models.DateTimeField(null=True, blank=True)
    delivery_error = models.CharField(max_length=300, blank=True)
    email_provider = models.CharField(max_length=24, blank=True, default="resend")
    provider_email_id = models.CharField(max_length=160, blank=True)
    idempotency_key = models.CharField(max_length=160, blank=True)
    person = models.ForeignKey(Membership, null=True, blank=True, on_delete=models.SET_NULL, related_name="invitations")
    account = models.ForeignKey(EmailIdentity, null=True, blank=True, on_delete=models.SET_NULL, related_name="invitations")

    class Meta:
        constraints = [models.UniqueConstraint(Lower("email"), models.F("scope"), condition=models.Q(status__in=["draft", "outstanding"]), name="people_unique_active_invitation")]
        indexes = [models.Index(fields=("scope", "status", "created"))]


class Appointment(models.Model):
    assignment = models.OneToOneField(RoleAssignment, on_delete=models.PROTECT, related_name="appointment")
    appointed_by = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="appointments_made")
    responsibility = models.CharField(max_length=250)
    reason = models.TextField(max_length=2000)
    appointed = models.DateTimeField(auto_now_add=True)
    effective = models.DateField()
    expires_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=24, choices=AppointmentStatus)
    token_hash = models.CharField(max_length=64, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    declined_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    email_status = models.CharField(max_length=16, choices=Invitation.EmailStatus.choices,
                                    default=Invitation.EmailStatus.NOT_SENT)
    sent_at = models.DateTimeField(null=True, blank=True)
    provider_email_id = models.CharField(max_length=160, blank=True)
    delivery_error = models.CharField(max_length=300, blank=True)
    delivery_attempts = models.PositiveSmallIntegerField(default=0)

    @property
    def display_status(self):
        if (self.expires_on and self.expires_on < timezone.localdate()
                and self.status not in (AppointmentStatus.ENDED, AppointmentStatus.REVOKED)):
            return "Expired"
        return self.get_status_display()


class Application(models.Model):
    applicant = models.ForeignKey(EmailIdentity, on_delete=models.PROTECT)
    program = models.ForeignKey(ProgramReference, on_delete=models.PROTECT)
    reviewer = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.PROTECT)
    statement = models.TextField(max_length=4000, blank=True)
    status = models.CharField(max_length=16, choices=ApplicationStatus, default=ApplicationStatus.DRAFT)
    submitted = models.DateTimeField(null=True, blank=True)
    updated = models.DateTimeField(auto_now=True)
    onboarding_requested = models.DateTimeField(null=True, blank=True)


class AuditEvent(models.Model):
    actor = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    action = models.CharField(max_length=48)
    target = models.PositiveBigIntegerField()
    previous = models.JSONField(default=dict, blank=True)
    current = models.JSONField(default=dict, blank=True)
    reason = models.TextField(max_length=3000, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    token = models.UUIDField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["actor", "token"], name="people_unique_action_token")]
        indexes = [models.Index(fields=["action", "target", "created"])]



class ApplicationDocument(models.Model):
    application = models.ForeignKey(Application, on_delete=models.PROTECT, related_name="documents")
    title = models.CharField(max_length=150)
    data = models.BinaryField(editable=False)
    created = models.DateTimeField(auto_now_add=True)


class PortalApplication(models.Model):
    reference = models.UUIDField(default=uuid4, unique=True, editable=False)
    submitted = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=32, default="Submitted", db_index=True)
    reviewer = models.ForeignKey(RoleAssignment, null=True, on_delete=models.PROTECT)
    member = models.ForeignKey(Membership, null=True, on_delete=models.PROTECT)
    invitation = models.OneToOneField(Invitation, null=True, on_delete=models.PROTECT)
    follow_up = models.DateField(null=True)
    onboarded = models.DateTimeField(null=True)
    interests = models.JSONField()
    full_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=32, db_index=True)
    whatsapp = models.CharField(max_length=150, blank=True)
    country = models.CharField(max_length=150, blank=True)
    state = models.CharField(max_length=150, blank=True)
    city = models.CharField(max_length=150, blank=True)
    institution = models.CharField(max_length=150, blank=True)
    field = models.CharField(max_length=150, blank=True)
    current_status = models.CharField(max_length=150, blank=True)

class PortalIdea(models.Model):
    application = models.OneToOneField(PortalApplication, on_delete=models.CASCADE, related_name="idea")
    title = models.CharField(max_length=150, blank=True)
    category = models.CharField(max_length=150, blank=True)
    problem = models.TextField(blank=True, max_length=2000)
    solution = models.TextField(blank=True, max_length=2000)
    audience = models.TextField(blank=True, max_length=2000)
    importance = models.TextField(blank=True, max_length=2000)
    difference = models.TextField(blank=True, max_length=2000)
    stage = models.CharField(max_length=150, blank=True)
    support = models.JSONField(default=list, blank=True)
    team = models.PositiveSmallIntegerField(null=True, blank=True)
    collaboration = models.CharField(max_length=150, blank=True)
    start = models.CharField(max_length=150, blank=True)

class PortalSkills(models.Model):
    application = models.OneToOneField(PortalApplication, on_delete=models.CASCADE, related_name="skills")
    topics = models.JSONField(default=list, blank=True)
    level = models.CharField(max_length=150, blank=True)
    built = models.TextField(blank=True, max_length=2000)
    tools = models.TextField(blank=True, max_length=2000)
    teamwork = models.TextField(blank=True, max_length=2000)
    portfolio = models.URLField(blank=True)
    programme = models.TextField(blank=True, max_length=2000)
    motivation = models.TextField(blank=True, max_length=2000)
    build = models.TextField(blank=True, max_length=2000)
    solve = models.TextField(blank=True, max_length=2000)
    six_months = models.TextField(blank=True, max_length=2000)
    practice = models.JSONField(default=list, blank=True)

class PortalCommitment(models.Model):
    participation = models.JSONField(default=dict, blank=True)
    application = models.OneToOneField(PortalApplication, on_delete=models.CASCADE, related_name="commitment")
    motivation = models.TextField(blank=True, max_length=2000)
    goals = models.TextField(blank=True, max_length=2000)
    hours = models.PositiveSmallIntegerField(null=True, blank=True)
    availability = models.CharField(max_length=150, blank=True)
    mode = models.CharField(max_length=150, blank=True)
    activities = models.JSONField(default=list, blank=True)
    contribution = models.TextField(blank=True, max_length=2000)
    processing = models.BooleanField(default=False)
    guidelines = models.BooleanField(default=False)
    updates = models.BooleanField(default=False)


class PortalEvent(models.Model):
    application = models.ForeignKey(PortalApplication, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(RoleAssignment, null=True, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=32)
    note = models.TextField(blank=True)
    email_pending = models.BooleanField(default=False)
    provider_id = models.CharField(max_length=160, blank=True, db_index=True)
    delivery_status = models.CharField(max_length=20, blank=True)
    message = models.TextField(blank=True)


class ApplicantIntake(models.Model):
    reviewer = models.ForeignKey(RoleAssignment, null=True, on_delete=models.PROTECT)
    follow_up = models.DateField(null=True)
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=150)
    reference = models.UUIDField(default=uuid4, unique=True)
    identity = models.OneToOneField(EmailIdentity, null=True, on_delete=models.PROTECT)
    application = models.OneToOneField(PortalApplication, null=True, on_delete=models.PROTECT)
    draft = models.JSONField(default=dict)
    confirmed = models.JSONField(default=list)
    invite_version = models.PositiveIntegerField(default=1)
    requested = models.DateTimeField(default=timezone.now)
    provider_id = models.CharField(max_length=160, blank=True)
    mail_error = models.CharField(max_length=100, blank=True)


class PortalAttachment(models.Model):
    application = models.OneToOneField(PortalApplication, on_delete=models.CASCADE)
    data = models.BinaryField(editable=False)


class CommunityShowcase(models.Model):
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=1200)
    published = models.BooleanField(default=False)

    def __str__(self):
        return self.title


class RegistrationApproval(models.Model):
    intake = models.OneToOneField(ApplicantIntake, related_name="approval", on_delete=models.PROTECT)
    actor = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    approved_at = models.DateTimeField(auto_now_add=True)
    provider_id = models.CharField(max_length=160, blank=True, db_index=True)
    delivery = models.CharField(max_length=40, default="queued")
    issue = models.CharField(max_length=200, blank=True)
    envelope = models.JSONField(default=dict)


class RegistrationActivity(models.Model):
    intake = models.OneToOneField(ApplicantIntake, related_name="activity", on_delete=models.CASCADE)
    last_seen = models.DateTimeField()
    action = models.CharField(max_length=100)


class MemberActivityEvent(models.Model):
    intake = models.ForeignKey(ApplicantIntake, on_delete=models.CASCADE, related_name="activity_events")
    at = models.DateTimeField(default=timezone.now)
    session_tag = models.CharField(max_length=64)
    started = models.DateTimeField(null=True)
    action = models.CharField(max_length=100)

    class Meta:
        indexes = [models.Index(fields=["intake", "-at"])]
