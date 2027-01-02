from datetime import timedelta
from uuid import uuid4

from django.core.validators import MaxValueValidator
from django.db import models

from .work_files import private_storage
from django.utils import timezone

from config.accounts.models import RoleAssignment, Scope
from config.people.models import Application, Membership, ProgramReference


class ScopedRecord(models.Model):
    scope = models.CharField(max_length=16, choices=Scope, db_index=True)
    demo = models.BooleanField(default=False)
    created_by = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="+")
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        abstract = True

    def __str__(self):
        return self.title


class Meeting(ScopedRecord):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SCHEDULED = "scheduled", "Scheduled"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        ARCHIVED = "archived", "Archived"

    class Format(models.TextChoices):
        PHYSICAL = "physical", "Physical"
        VIRTUAL = "virtual", "Virtual"
        HYBRID = "hybrid", "Hybrid"

    class Audience(models.TextChoices):
        INVITED = "invited", "Invited participants"
        SCOPE = "scope", "Workspace scope"

    title = models.CharField(max_length=160)
    description = models.TextField(max_length=4000, blank=True)
    purpose = models.TextField(max_length=4000)
    meeting_type = models.CharField(max_length=24, default="general")
    format = models.CharField(max_length=12, choices=Format, default=Format.PHYSICAL)
    timezone_name = models.CharField(max_length=64, default="Africa/Lagos")
    starts = models.DateTimeField(db_index=True)
    ends = models.DateTimeField()
    location = models.CharField(max_length=200, blank=True)
    online_url = models.URLField(blank=True, max_length=500)
    audience = models.CharField(max_length=16, choices=Audience, default=Audience.INVITED)
    coordinators = models.ManyToManyField(RoleAssignment, blank=True, related_name="+")
    agenda = models.TextField(max_length=4000, blank=True)
    summary = models.TextField(max_length=4000, blank=True)
    minutes = models.TextField(max_length=8000, blank=True)
    cancelled = models.BooleanField(default=False)
    status = models.CharField(max_length=16, choices=Status, default=Status.SCHEDULED, db_index=True)
    # The flyer is kept as two WebP pictures by operations/flyers.py; this names the large one.
    flyer = models.FileField(storage=private_storage, upload_to="flyers", blank=True)
    homepage = models.BooleanField("Show on the DigiNorth homepage", default=False, db_index=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(ends__gt=models.F("starts")), name="operations_meeting_valid_times")]

    @property
    def reference(self):
        return f"MTG-{self.pk:06d}"

    @property
    def flyer_url(self):
        from .flyers import address
        return address(self.flyer.name, "full")

    @property
    def flyer_small_url(self):
        from .flyers import address
        return address(self.flyer.name, "small")

    def clean(self):
        from django.core.exceptions import ValidationError
        super().clean()
        if self.ends and self.starts and self.ends <= self.starts:
            raise ValidationError({"ends": "Meeting end time must be after the start time."})
        # Existing meetings may predate format/location requirements. New forms
        # provide the relevant fields and can progressively enforce them without
        # invalidating historical records.


class Registration(models.Model):
    class Response(models.TextChoices):
        PENDING = "pending", "Awaiting response"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        TENTATIVE = "tentative", "Tentative"

    meeting = models.ForeignKey(Meeting, on_delete=models.PROTECT, related_name="registrations")
    participant = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    confirmed = models.BooleanField(default=False)
    expected = models.BooleanField(default=True)
    response = models.CharField(max_length=12, choices=Response, default=Response.PENDING)
    responded = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["meeting", "participant"], name="operations_unique_registration")]

    def __str__(self):
        return self.participant.identity.user.get_full_name() or self.participant.identity.email


class Attendance(models.Model):
    registration = models.OneToOneField(Registration, on_delete=models.PROTECT, related_name="attendance")
    present = models.BooleanField()
    actor = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    recorded = models.DateTimeField(auto_now=True)


class Decision(models.Model):
    meeting = models.ForeignKey(Meeting, on_delete=models.PROTECT, related_name="decisions")
    text = models.TextField(max_length=4000)
    published = models.BooleanField(default=False)
    actor = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)


class ProgramVersion(models.Model):
    program = models.ForeignKey(ProgramReference, on_delete=models.PROTECT, related_name="versions")
    demo = models.BooleanField(default=False)
    number = models.PositiveIntegerField(default=1)
    objectives = models.TextField(max_length=4000)
    eligibility = models.TextField(max_length=4000, blank=True)
    active = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["program", "demo", "number"], name="operations_unique_version")]

    def __str__(self):
        return f"{self.program} (v{self.number})"


class ProgramResource(models.Model):
    class Category(models.TextChoices):
        TRAINING = "training", "Training document"
        PRESENTATION = "presentation", "Presentation"
        READING = "reading", "Reading material"
        REFERENCE = "reference", "Reference link"
        EXERCISE = "exercise", "Practical exercise"
        SUPPORT = "support", "Supporting material"

    version = models.ForeignKey(ProgramVersion, on_delete=models.PROTECT, related_name="resources")
    title = models.CharField(max_length=160)
    description = models.TextField(max_length=4000, blank=True)
    category = models.CharField(max_length=20, choices=Category, default=Category.SUPPORT)
    external_url = models.URLField(blank=True, max_length=500)
    file = models.FileField(storage=private_storage, upload_to="program-resources", blank=True)
    published = models.BooleanField(default=False)
    archived = models.BooleanField(default=False)
    created_by = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    def clean(self):
        from django.core.exceptions import ValidationError
        super().clean()
        if not self.external_url and not self.file:
            raise ValidationError("Provide an external resource link or upload a document.")
        if self.external_url and self.file:
            raise ValidationError("Choose either an external link or an uploaded document.")


class Track(models.Model):
    version = models.ForeignKey(ProgramVersion, on_delete=models.PROTECT)
    name = models.CharField(max_length=150)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["version", "name"], name="operations_unique_track")]

    def __str__(self):
        return self.name


class Phase(models.Model):
    version = models.ForeignKey(ProgramVersion, on_delete=models.PROTECT)
    name = models.CharField(max_length=150)
    position = models.PositiveIntegerField()

    class Meta:
        ordering = ["position", "pk"]
        constraints = [models.UniqueConstraint(fields=["version", "position"], name="operations_unique_phase_order")]

    def __str__(self):
        return self.name


class Cohort(ScopedRecord):
    title = models.CharField(max_length=150)
    version = models.ForeignKey(ProgramVersion, on_delete=models.PROTECT, related_name="cohorts")
    starts = models.DateField()
    ends = models.DateField()
    capacity = models.PositiveIntegerField()
    coordinators = models.ManyToManyField(RoleAssignment, blank=True, related_name="+")
    status = models.CharField(max_length=12, choices=[("planned", "Planned"), ("active", "Active"), ("closed", "Closed")], default="planned")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(ends__gte=models.F("starts")), name="operations_cohort_valid_dates"),
            models.CheckConstraint(condition=models.Q(capacity__gt=0), name="operations_cohort_valid_capacity"),
        ]


class Enrollment(models.Model):
    cohort = models.ForeignKey(Cohort, on_delete=models.PROTECT, related_name="enrollments")
    member = models.ForeignKey(Membership, on_delete=models.PROTECT)
    application = models.ForeignKey(Application, null=True, blank=True, on_delete=models.PROTECT)
    track = models.ForeignKey(Track, null=True, blank=True, on_delete=models.PROTECT)
    completed = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["cohort", "member"], name="operations_unique_enrollment"),
            models.UniqueConstraint(fields=["application"], condition=models.Q(application__isnull=False), name="operations_unique_admission_enrollment"),
        ]

    def __str__(self):
        return f"{self.member} · {self.cohort}"


class PhaseEnrollment(models.Model):
    enrollment = models.ForeignKey(Enrollment, on_delete=models.PROTECT, related_name="phases")
    phase = models.ForeignKey(Phase, on_delete=models.PROTECT)
    started = models.DateTimeField(auto_now_add=True)
    approved = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["enrollment", "phase"], name="operations_unique_phase_enrollment")]


class PhaseRequirement(models.Model):
    phase = models.ForeignKey(Phase, on_delete=models.PROTECT, related_name="requirements")
    title = models.CharField(max_length=160)
    instructions = models.TextField(max_length=4000)
    weight = models.PositiveIntegerField(default=1)
    meeting = models.ForeignKey(Meeting, null=True, blank=True, on_delete=models.PROTECT)


class Progression(models.Model):
    phase_enrollment = models.ForeignKey(PhaseEnrollment, on_delete=models.PROTECT, related_name="decisions")
    reviewer = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    approved = models.BooleanField()
    reason = models.TextField(max_length=4000)
    created = models.DateTimeField(auto_now_add=True)


class Idea(ScopedRecord):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        REVIEW = "review", "Under review"
        CLARIFY = "clarify", "Clarification required"
        SHORTLISTED = "shortlisted", "Shortlisted"
        APPROVED = "approved", "Approved for development"
        DECLINED = "declined", "Declined"

    title = models.CharField(max_length=160)
    problem = models.TextField(max_length=4000)
    solution = models.TextField(max_length=4000)
    audience = models.CharField(max_length=200, blank=True)
    relevance = models.TextField(max_length=3000, blank=True)
    resources = models.TextField(max_length=3000, blank=True)
    skills = models.CharField(max_length=200, blank=True)
    duration = models.CharField(max_length=100, blank=True)
    commitment = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=16, choices=Status, default=Status.DRAFT, db_index=True)
    submitted = models.DateTimeField(null=True, blank=True)


class IdeaReview(models.Model):
    idea = models.ForeignKey(Idea, on_delete=models.PROTECT, related_name="reviews")
    reviewer = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    criteria = models.TextField(max_length=3000)
    notes = models.TextField(max_length=4000)
    decision = models.CharField(max_length=16, choices=Idea.Status)
    created = models.DateTimeField(auto_now_add=True)


class ProjectStage(models.Model):
    scope = models.CharField(max_length=16, choices=Scope)
    demo = models.BooleanField(default=False)
    name = models.CharField(max_length=100)
    position = models.PositiveIntegerField()
    completed = models.BooleanField(default=False)
    incubation = models.BooleanField(default=False)

    class Meta:
        ordering = ["position", "pk"]
        constraints = [models.UniqueConstraint(fields=["scope", "demo", "position"], name="operations_stage_order")]

    def __str__(self):
        return self.name


class Project(ScopedRecord):
    idea = models.OneToOneField(Idea, null=True, blank=True, on_delete=models.PROTECT, related_name="project")
    title = models.CharField(max_length=160)
    objectives = models.TextField(max_length=4000)
    stage = models.ForeignKey(ProjectStage, on_delete=models.PROTECT)
    lead = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="+")
    mentor = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    demo_url = models.URLField(blank=True, max_length=500)
    repository = models.URLField(blank=True, max_length=500)


class ProjectMember(models.Model):
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="roster")
    participant = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    responsibility = models.CharField(max_length=160)
    joined = models.DateTimeField(auto_now_add=True)
    ended = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "participant"], condition=models.Q(ended__isnull=True), name="operations_active_project_member")]


class Milestone(models.Model):
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="milestones")
    title = models.CharField(max_length=160)
    description = models.TextField(max_length=4000)
    owner = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    due = models.DateTimeField()
    deliverable = models.TextField(max_length=4000)
    approved = models.BooleanField(default=False)
    outcome = models.TextField(max_length=4000, blank=True)


class Campaign(ScopedRecord):
    title = models.CharField(max_length=160)
    objectives = models.TextField(max_length=4000)
    audience = models.CharField(max_length=200)
    location = models.CharField(max_length=200, blank=True)
    starts = models.DateField()
    ends = models.DateField()
    ambassadors = models.ManyToManyField(RoleAssignment, blank=True, related_name="+")
    status = models.CharField(max_length=16, choices=[("planned", "Planned"), ("active", "Active"), ("complete", "Complete")], default="planned")

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(ends__gte=models.F("starts")), name="operations_campaign_valid_dates")]


class Partnership(ScopedRecord):
    title = models.CharField(max_length=180, verbose_name="Organisation")
    contact = models.EmailField(blank=True)
    purpose = models.TextField(max_length=4000)
    commitments = models.TextField(max_length=4000, blank=True)
    owner = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="+")
    active = models.BooleanField(default=True)


class Publication(ScopedRecord):
    class Kind(models.TextChoices):
        ANNOUNCEMENT = "announcement", "Announcement"
        OPPORTUNITY = "opportunity", "Opportunity"

    title = models.CharField(max_length=160)
    kind = models.CharField(max_length=16, choices=Kind)
    body = models.TextField(max_length=6000)
    audience = models.CharField(max_length=16, choices=[("all", "All roles"), ("member", "Members"), ("ambassador", "Ambassadors"), ("management", "Management")], default="all")
    organisation = models.CharField(max_length=160, blank=True)
    eligibility = models.CharField(max_length=400, blank=True)
    external_url = models.URLField(max_length=500, blank=True)
    deadline = models.DateTimeField(null=True, blank=True)
    published = models.DateTimeField(null=True, blank=True)
    archived = models.BooleanField(default=False)


class PublicationAcknowledgement(models.Model):
    publication = models.ForeignKey(Publication, on_delete=models.PROTECT, related_name="acknowledgements")
    user = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    acknowledged = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["publication", "user"], name="operations_unique_publication_ack")]


class Outreach(models.Model):
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name="activities")
    ambassador = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    title = models.CharField(max_length=160)
    occurred = models.DateTimeField(default=timezone.now)
    notes = models.TextField(max_length=4000)
    engagements = models.PositiveIntegerField(default=0)
    verified = models.BooleanField(default=False)
    member = models.ForeignKey(Membership, null=True, blank=True, on_delete=models.PROTECT)
    follow_up = models.ForeignKey("people.FollowUp", null=True, blank=True, on_delete=models.PROTECT)


class Task(ScopedRecord):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ASSIGNED = "assigned", "Assigned"
        PROGRESS = "progress", "In progress"
        SUBMITTED = "submitted", "Submitted"
        REVIEW = "review", "Under review"
        REVISION = "revision", "Revision requested"
        APPROVED = "approved", "Approved"
        CANCELLED = "cancelled", "Cancelled"
        ARCHIVED = "archived", "Archived"

    title = models.CharField(max_length=160)
    instructions = models.TextField(max_length=5000, blank=True)
    deliverable = models.TextField(max_length=3000, blank=True)
    description = models.TextField(max_length=5000, blank=True)
    starts = models.DateTimeField(null=True, blank=True)
    assigned = models.DateTimeField(null=True, blank=True)
    assigned_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    completed = models.DateTimeField(null=True, blank=True)
    progress = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(100)])
    assignee = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="operational_tasks")
    reviewer = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    due = models.DateTimeField(null=True, blank=True, db_index=True)
    priority = models.CharField(max_length=12, choices=[("normal", "Normal"), ("high", "High"), ("urgent", "Urgent")], default="normal")
    status = models.CharField(max_length=16, choices=Status, default=Status.ASSIGNED, db_index=True)
    required = models.BooleanField(default=False)
    report = models.BooleanField(default=False)
    team_visible = models.BooleanField(default=False, verbose_name="Share instructions with the project team")
    depends_on = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    meeting = models.ForeignKey(Meeting, null=True, blank=True, on_delete=models.PROTECT)
    decision = models.OneToOneField(Decision, null=True, blank=True, on_delete=models.PROTECT)
    cohort = models.ForeignKey(Cohort, null=True, blank=True, on_delete=models.PROTECT)
    enrollment = models.ForeignKey(Enrollment, null=True, blank=True, on_delete=models.PROTECT)
    requirement = models.ForeignKey(PhaseRequirement, null=True, blank=True, on_delete=models.PROTECT)
    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.PROTECT)
    milestone = models.ForeignKey(Milestone, null=True, blank=True, on_delete=models.PROTECT)
    campaign = models.ForeignKey(Campaign, null=True, blank=True, on_delete=models.PROTECT)
    partnership = models.ForeignKey(Partnership, null=True, blank=True, on_delete=models.PROTECT)

    class Meta:
        indexes = [models.Index(fields=["scope", "demo", "status"]), models.Index(fields=["assignee", "due"])]

    INACTIVE = (Status.APPROVED, Status.CANCELLED, Status.DRAFT, Status.ARCHIVED)
    ACCEPTS_WORK = (Status.ASSIGNED, Status.PROGRESS, Status.REVISION)
    COMPLETED = models.Q(status=Status.APPROVED) | models.Q(completed__isnull=False)
    COUNTABLE = ~models.Q(status__in=(Status.DRAFT, Status.CANCELLED, Status.ARCHIVED)) | COMPLETED

    @property
    def reference(self):
        return f"DN-{self.pk:06d}"

    @property
    def overdue(self):
        return bool(self.due and self.due < timezone.now() and self.status not in self.INACTIVE)

    @property
    def deadline_condition(self):
        if not self.due:
            return "No deadline"
        if self.completed:
            return "Completed on time" if self.completed <= self.due else "Completed late"
        if self.status in self.INACTIVE:
            return self.get_status_display()
        if self.overdue:
            return "Overdue"
        days = (timezone.localdate(self.due) - timezone.localdate()).days
        if days == 0:
            return "Due today"
        return "Due soon" if days <= 3 else "Upcoming"


class Submission(models.Model):
    task = models.ForeignKey(Task, on_delete=models.PROTECT, related_name="submissions")
    author = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    version = models.PositiveIntegerField()
    title = models.CharField(max_length=160, blank=True)
    notes = models.TextField(max_length=5000)
    comments = models.TextField(max_length=5000, blank=True)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    achievements = models.TextField(max_length=5000, blank=True)
    challenges = models.TextField(max_length=5000, blank=True)
    next_actions = models.TextField(max_length=5000, blank=True)
    status = models.CharField(max_length=16, choices=Task.Status, default=Task.Status.SUBMITTED)
    link = models.URLField(blank=True, max_length=500)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["task", "version"], name="operations_unique_submission")]


class WorkReview(models.Model):
    submission = models.ForeignKey(Submission, on_delete=models.PROTECT, related_name="reviews")
    reviewer = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    status = models.CharField(max_length=16, choices=Task.Status)
    feedback = models.TextField(max_length=5000)
    created = models.DateTimeField(auto_now_add=True)


class Blocker(models.Model):
    task = models.ForeignKey(Task, on_delete=models.PROTECT, related_name="blockers")
    opened_by = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="+")
    owner = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=160, blank=True)
    impact = models.TextField(max_length=3000, blank=True)
    description = models.TextField(max_length=4000)
    resolution = models.TextField(max_length=4000, blank=True)
    resolved = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)


class Evidence(models.Model):
    task = models.ForeignKey(Task, null=True, blank=True, on_delete=models.PROTECT, related_name="files")
    file = models.FileField(storage=private_storage, upload_to="work", blank=True)
    submission = models.ForeignKey(Submission, null=True, blank=True, on_delete=models.PROTECT, related_name="files")
    idea = models.ForeignKey(Idea, null=True, blank=True, on_delete=models.PROTECT, related_name="files")
    outreach = models.ForeignKey(Outreach, null=True, blank=True, on_delete=models.PROTECT, related_name="files")
    coordination = models.ForeignKey("CoordinationNote", null=True, blank=True, on_delete=models.PROTECT, related_name="files")
    filename = models.CharField(max_length=140)
    data = models.BinaryField(editable=False, default=bytes)

    class Meta:
        constraints = [models.CheckConstraint(condition=(
            models.Q(task__isnull=True) & (
            models.Q(submission__isnull=False, idea__isnull=True, outreach__isnull=True, coordination__isnull=True)
            | models.Q(submission__isnull=True, idea__isnull=False, outreach__isnull=True, coordination__isnull=True)
            | models.Q(submission__isnull=True, idea__isnull=True, outreach__isnull=False, coordination__isnull=True)
            | models.Q(submission__isnull=True, idea__isnull=True, outreach__isnull=True, coordination__isnull=False)
            ) | models.Q(task__isnull=False, submission__isnull=True, idea__isnull=True, outreach__isnull=True, coordination__isnull=True)
        ), name="operations_evidence_single_parent")]


class Notice(models.Model):
    workspace = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="operations_notices")
    module = models.CharField(max_length=20)
    kind = models.CharField(max_length=24)
    target = models.PositiveBigIntegerField()
    event_key = models.CharField(max_length=100)
    title = models.CharField(max_length=160)
    body = models.TextField(max_length=2000, blank=True)
    link = models.CharField(max_length=500, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    read = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "event_key"], name="operations_unique_notice")]


class NotificationPreference(models.Model):
    CATEGORY_CHOICES = [(value, value.title()) for value in ("work", "meetings", "programs", "innovation", "community", "people", "reminders")]
    CHANNEL_CHOICES = [("in_app", "In-app"), ("email", "Email")]
    workspace = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="notification_preferences")
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    channel = models.CharField(max_length=12, choices=CHANNEL_CHOICES)
    enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "category", "channel"], name="operations_unique_notification_preference")]


class NotificationEmail(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        ACCEPTED = "accepted", "Provider accepted"
        DELIVERED = "delivered", "Delivered"
        FAILED = "failed", "Failed"
        SUPPRESSED = "suppressed", "Suppressed"
    notice = models.ForeignKey(Notice, on_delete=models.CASCADE, related_name="email_deliveries")
    recipient = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE)
    dedupe_key = models.CharField(max_length=180, unique=True)
    status = models.CharField(max_length=16, choices=Status, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    scheduled_for = models.DateTimeField(default=timezone.now)
    last_attempt = models.DateTimeField(null=True, blank=True)
    next_retry = models.DateTimeField(null=True, blank=True)
    provider_id = models.CharField(max_length=160, blank=True)
    error = models.CharField(max_length=500, blank=True)
    created = models.DateTimeField(auto_now_add=True)


class ProviderWebhookEvent(models.Model):
    event_id = models.CharField(max_length=180, unique=True)
    provider = models.CharField(max_length=24, default="resend")
    event_type = models.CharField(max_length=80)
    provider_id = models.CharField(max_length=160, blank=True)
    payload = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)



class ProjectUpdate(models.Model):
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="updates")
    author = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    category = models.CharField(max_length=16, choices=[
        ("support", "Support"), ("mentoring", "Mentoring"), ("pilot", "Pilot"), ("incubation", "Incubation"),
    ])
    notes = models.TextField(max_length=4000)
    created = models.DateTimeField(auto_now_add=True)


class CampaignInvitation(models.Model):
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name="invitations")
    invitation = models.ForeignKey("people.Invitation", on_delete=models.PROTECT)
    recorded_by = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    recorded = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["campaign", "invitation"], name="operations_unique_campaign_invite")]


class CoordinationNote(models.Model):
    meeting = models.ForeignKey(Meeting, null=True, blank=True, on_delete=models.PROTECT, related_name="coordination_notes")
    cohort = models.ForeignKey(Cohort, null=True, blank=True, on_delete=models.PROTECT, related_name="coordination_notes")
    author = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    category = models.CharField(max_length=16, choices=[
        ("update", "Coordination update"), ("report", "Operations report"), ("escalation", "Escalation"),
    ])
    notes = models.TextField(max_length=4000)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=(
            models.Q(meeting__isnull=False, cohort__isnull=True) | models.Q(meeting__isnull=True, cohort__isnull=False)
        ), name="operations_coordination_single_parent")]


class Referral(models.Model):
    opportunity = models.ForeignKey(Publication, on_delete=models.PROTECT, related_name="referrals")
    member = models.ForeignKey(Membership, on_delete=models.PROTECT)
    actor = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    outcome = models.CharField(max_length=300)
    created = models.DateTimeField(auto_now_add=True)


class SharedMail(models.Model):
    key = models.UUIDField(unique=True)
    folder = models.CharField(max_length=12, db_index=True)
    address = models.EmailField(max_length=320)
    subject = models.CharField(max_length=255)
    body = models.TextField()
    created = models.DateTimeField(auto_now_add=True)
    provider_id = models.CharField(max_length=100, blank=True)
    author = models.ForeignKey("accounts.EmailIdentity", null=True, on_delete=models.PROTECT)
    recipients = models.JSONField(default=list)
    cc = models.JSONField(default=list)
    bcc = models.JSONField(default=list)
    flagged = models.BooleanField(default=False)
    unread = models.BooleanField(default=True)
    original_folder = models.CharField(max_length=12, blank=True)
    attachment = models.BinaryField(null=True)
    filename = models.CharField(max_length=200, blank=True)
    thread = models.UUIDField(null=True, db_index=True)
    internet_id = models.CharField(max_length=512, blank=True, db_index=True)
    incoming_files = models.JSONField(default=list)
    scheduled = models.DateTimeField(null=True)
    # The designed message, as written in Compose: safe HTML in which smart fields are still placeholders.
    html = models.TextField(blank=True)
    # Everything else Compose needs to reopen a draft exactly: recipient groups, people left out,
    # chosen records, design and document settings, and fallback values for fields.
    compose = models.JSONField(default=dict, blank=True)
    individual = models.BooleanField(default=False)
    workspace = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated = models.DateTimeField(auto_now=True, null=True)
    version = models.PositiveIntegerField(default=0)


class MailFolder(models.Model):
    def __str__(self):
        return self.name

    name = models.CharField(max_length=70, unique=True)


class MailRule(models.Model):
    sender = models.EmailField()
    target = models.ForeignKey(MailFolder, on_delete=models.CASCADE)


class MailContact(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)


class ContactAcquisition(models.Model):
    contact = models.OneToOneField(MailContact, on_delete=models.CASCADE, related_name="acquisition")
    source = models.CharField(max_length=160)
    imported_at = models.DateTimeField(auto_now_add=True)
    phone = models.CharField(max_length=64, blank=True)
    institution = models.CharField(max_length=160, blank=True)
    location = models.CharField(max_length=160, blank=True)
    interest = models.CharField(max_length=160, blank=True)


class MailAppointment(models.Model):
    title = models.CharField(max_length=160)
    starts = models.DateTimeField()
    ends = models.DateTimeField()
    location = models.CharField(max_length=200, blank=True)


class MailDelivery(models.Model):
    """One email on its way to one person, or to everyone on a conversation, with what happened to it."""
    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        QUEUED = "queued", "Waiting to send"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        DELIVERED = "delivered", "Delivered"
        FAILED = "failed", "Failed"
        BOUNCED = "bounced", "Bounced"
        SKIPPED = "skipped", "Skipped"
        CANCELLED = "cancelled", "Cancelled"

    mail = models.ForeignKey(SharedMail, on_delete=models.CASCADE, related_name="deliveries")
    email = models.CharField(max_length=320, blank=True)  # Empty for one conversation sent to To, Cc and Bcc together.
    name = models.CharField(max_length=200, blank=True)
    identity = models.ForeignKey("accounts.EmailIdentity", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    context = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=12, choices=Status, db_index=True)
    reason = models.CharField(max_length=300, blank=True)
    # The mail service may have sent it: a retry reuses the same request key, so the service drops a second copy.
    uncertain = models.BooleanField(default=False)
    key = models.UUIDField(default=uuid4, unique=True, editable=False)
    attempt = models.PositiveSmallIntegerField(default=0)
    tries = models.PositiveSmallIntegerField(default=0)
    due = models.DateTimeField(db_index=True)
    next_try = models.DateTimeField(null=True, blank=True)
    claimed = models.DateTimeField(null=True, blank=True)
    provider_id = models.CharField(max_length=100, blank=True, db_index=True)
    subject = models.CharField(max_length=255, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["mail", "email"], name="operations_unique_mail_delivery")]

    WAITING = (Status.SCHEDULED, Status.QUEUED, Status.SENDING)
    DONE = (Status.SENT, Status.DELIVERED)
    PROBLEM = (Status.FAILED, Status.BOUNCED)


class MailFile(models.Model):
    """A file attached to a message, or a picture shown inside one. Pictures have a public link, since mail apps fetch them."""
    key = models.UUIDField(default=uuid4, unique=True, editable=False)
    owner = models.ForeignKey("accounts.EmailIdentity", on_delete=models.CASCADE, related_name="+")
    mail = models.ForeignKey(SharedMail, null=True, blank=True, on_delete=models.CASCADE, related_name="files")
    filename = models.CharField(max_length=200)
    content_type = models.CharField(max_length=100, default="application/octet-stream")
    size = models.PositiveIntegerField()
    received = models.PositiveIntegerField(default=0)
    inline = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)

    @property
    def complete(self):
        return self.received >= self.size

    def read(self):
        return b"".join(bytes(part.data) for part in self.parts.order_by("index"))


class MailFilePart(models.Model):
    """Files arrive in small pieces, so a large file never needs one large upload."""
    file = models.ForeignKey(MailFile, on_delete=models.CASCADE, related_name="parts")
    index = models.PositiveIntegerField()
    data = models.BinaryField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["file", "index"], name="operations_unique_mail_file_part")]


class MailTemplate(models.Model):
    """A layout someone saved to start the next message from. Shared ones are open to the whole mail team."""
    owner = models.ForeignKey("accounts.EmailIdentity", on_delete=models.CASCADE, related_name="+")
    shared = models.BooleanField(default=False)
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=250, blank=True)
    category = models.CharField(max_length=40, blank=True)
    subject = models.CharField(max_length=255, blank=True)
    html = models.TextField()
    design = models.JSONField(default=dict, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)


class MailSnippet(models.Model):
    """A reusable block of content, or an email signature."""
    class Kind(models.TextChoices):
        BLOCK = "block", "Content block"
        SIGNATURE = "signature", "Signature"

    owner = models.ForeignKey("accounts.EmailIdentity", on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=12, choices=Kind)
    shared = models.BooleanField(default=False)
    name = models.CharField(max_length=120)
    html = models.TextField()
    default = models.BooleanField(default=False)
    created = models.DateTimeField(auto_now_add=True)


class OutreachCampaign(models.Model):
    mail = models.OneToOneField(SharedMail, on_delete=models.PROTECT)
    delay_days = models.PositiveSmallIntegerField(default=0)
    reminder_mail = models.OneToOneField(SharedMail, on_delete=models.PROTECT, null=True, related_name="reminder_campaign")


class OutreachRecipient(models.Model):
    campaign = models.ForeignKey(OutreachCampaign, related_name="audience", on_delete=models.CASCADE)
    contact = models.ForeignKey(MailContact, on_delete=models.PROTECT)
    delivery = models.OneToOneField(MailDelivery, on_delete=models.PROTECT)
    reminder = models.OneToOneField(MailDelivery, on_delete=models.PROTECT, null=True, related_name="reminder_recipient")
    token = models.UUIDField(default=uuid4, unique=True)
    received = models.DateTimeField(null=True)
    clicked = models.DateTimeField(null=True)
    registration = models.OneToOneField("people.ApplicantIntake", null=True, on_delete=models.SET_NULL)
    registered = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["campaign","contact"],name="outreach_unique_contact")]


class OutreachOptOut(models.Model):
    email = models.EmailField(unique=True)
    created = models.DateTimeField(auto_now_add=True)


class SavedMailAudience(models.Model):
    name = models.CharField(max_length=160)
    metric = models.CharField(max_length=30)
    source_label = models.CharField(max_length=255)
    contacts = models.ManyToManyField(MailContact)
    created = models.DateTimeField(auto_now_add=True)


class EventPage(models.Model):
    """A public page where anyone can register for one or more meetings at once, like an event page on Luma:
    diginorth.net/events/<slug>/. Members register with one tap (a Registration for each meeting); people without a
    DigiNorth account register with a name and an email address (an EventGuest). The joining link is never on the page:
    people see it once they have registered."""
    slug = models.SlugField(max_length=60, unique=True)
    title = models.CharField(max_length=160)
    meetings = models.ManyToManyField(Meeting, related_name="event_pages")
    open = models.BooleanField("Taking registrations", default=True)
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class EventGuest(models.Model):
    """Someone without a DigiNorth account who registered on an event page. Their email is used only for this event."""
    class Joining(models.TextChoices):
        IN_PERSON = "in_person", "In person"
        ONLINE = "online", "Online"

    page = models.ForeignKey(EventPage, on_delete=models.PROTECT, related_name="guests")
    name = models.CharField(max_length=120)
    email = models.EmailField(max_length=254)   # kept in lower case, one registration per address and page
    joining = models.CharField(max_length=12, choices=Joining, blank=True)
    source = models.CharField(max_length=40, blank=True)   # the ?from= word on the link they came from, such as whatsapp
    key = models.UUIDField(default=uuid4, unique=True, editable=False)   # their own page, calendar file and cancel button
    created = models.DateTimeField(auto_now_add=True)
    cancelled = models.DateTimeField(null=True, blank=True)
    emailed = models.DateTimeField(null=True, blank=True)   # when the mail service accepted the confirmation email

    class Meta:
        constraints = [models.UniqueConstraint(fields=["page", "email"], name="operations_unique_event_guest")]
        ordering = ("-created", "-pk")

    def __str__(self):
        return self.name
