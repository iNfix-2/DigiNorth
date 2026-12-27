from uuid import uuid4

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from .utils import save_with_unique_slug
from .validators import validate_public_image
from .storage import private_evidence_storage


class Event(models.Model):
    FORMAT_CHOICES = (("physical", "Physical"), ("online", "Online"), ("hybrid", "Hybrid"))
    STATUS_CHOICES = (("draft", "Draft"), ("published", "Published"), ("archived", "Archived"))
    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True, blank=True, allow_unicode=True)
    summary = models.TextField()
    description = models.TextField(blank=True)
    event_type = models.CharField(max_length=80, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    display_date_label = models.CharField(max_length=80, blank=True, help_text="For example: October 2026")
    date_is_tba = models.BooleanField(default=False, verbose_name="Exact date is to be announced")
    registration_opens_at = models.DateTimeField(null=True, blank=True)
    registration_closes_at = models.DateTimeField(null=True, blank=True)
    location = models.CharField(max_length=220, blank=True)
    city = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=80, blank=True)
    format = models.CharField(max_length=10, choices=FORMAT_CHOICES, default="physical")
    registration_url = models.URLField(blank=True)
    capacity = models.PositiveIntegerField(null=True, blank=True)
    allow_waitlist = models.BooleanField(default=True)
    cover_image = models.FileField(upload_to="events/", blank=True, validators=[validate_public_image])
    cover_image_url = models.URLField(blank=True)
    image_alt = models.CharField(max_length=180, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="published")
    is_published = models.BooleanField(default=True)
    is_featured = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_date", "title"]
        indexes = [models.Index(fields=["status", "start_date"])]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        return save_with_unique_slug(self, self.title, lambda: super(Event, self).save(*args, **kwargs))

    @property
    def public(self):
        return self.is_published and self.status == "published"

    @property
    def registration_is_open(self):
        now = timezone.now()
        if not self.public:
            return False
        if self.registration_opens_at and now < self.registration_opens_at:
            return False
        if self.registration_closes_at and now > self.registration_closes_at:
            return False
        if self.capacity and self.registrations.filter(status="registered").count() >= self.capacity:
            return self.allow_waitlist
        return True

    @property
    def date_label(self):
        if self.display_date_label:
            return self.display_date_label
        if self.date_is_tba or not self.start_date:
            return "Date to be announced"
        return self.start_date.strftime("%d %B %Y")


class GalleryImage(models.Model):
    CATEGORY_CHOICES = (("all", "All"), ("hackdthon", "Hackathon"), ("dinorthfest", "DigiNorth Festival"))
    title = models.CharField(max_length=140)
    image = models.FileField(upload_to="gallery/", blank=True, validators=[validate_public_image])
    image_url = models.URLField(blank=True)
    image_alt = models.CharField(max_length=180, blank=True)
    caption = models.TextField(blank=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="all")
    event = models.ForeignKey(Event, on_delete=models.SET_NULL, null=True, blank=True)
    is_published = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "-created_at"]

    def __str__(self):
        return self.title


class EventSection(models.Model):
    SECTION_CHOICES = (
        ("theme", "Theme"), ("tracks", "Tracks"), ("eligibility", "Eligibility"),
        ("schedule", "Schedule or agenda"), ("speakers", "Speakers, judges, or mentors"),
        ("prizes", "Prizes"), ("partners", "Partners and sponsors"), ("faq", "Frequently asked questions"),
        ("showcase", "Showcase or exhibition"), ("career", "Career programme"),
        ("investment", "Investor engagement"), ("report", "Event report"), ("announcement", "Announcement"),
    )
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="sections")
    section_type = models.CharField(max_length=16, choices=SECTION_CHOICES)
    heading = models.CharField(max_length=160)
    body = models.TextField()
    sort_order = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=False)

    class Meta:
        ordering = ["sort_order", "pk"]

    def __str__(self):
        return f"{self.event.title} — {self.heading}"


class JoinSubmission(models.Model):
    NEW_TO_TECH_CHOICES = (("yes", "Yes"), ("no", "No"))
    STATUS_CHOICES = (("new", "New"), ("reviewing", "Reviewing"), ("accepted", "Accepted"), ("declined", "Declined"), ("archived", "Archived"))
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    email = models.EmailField()
    state = models.CharField(max_length=30)
    city = models.CharField(max_length=60)
    tech_skill = models.CharField(max_length=150, default="Not specified")
    is_new_to_tech = models.CharField(max_length=3, choices=NEW_TO_TECH_CHOICES, default="no")
    learning_goal = models.TextField(default="Not specified")
    consent = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="new")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"])]

    def __str__(self):
        return f"{self.full_name} ({self.email})"


class EventRegistration(models.Model):
    STATUS_CHOICES = (("registered", "Registered"), ("waitlist", "Waitlist"), ("cancelled", "Cancelled"))
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="registrations")
    full_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=40, blank=True)
    note = models.TextField(blank=True)
    privacy_consent = models.BooleanField(default=False)
    reference = models.CharField(max_length=16, unique=True, editable=False, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="registered")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["event", "email"], name="unique_event_email")]

    def __str__(self):
        return f"{self.full_name} — {self.event.title}"

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        if not self.reference:
            self.reference = uuid4().hex[:12].upper()
        super().save(*args, **kwargs)


class BlogPost(models.Model):
    STATUS_CHOICES = (("draft", "Draft"), ("published", "Published"), ("archived", "Archived"))
    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True, blank=True, allow_unicode=True)
    excerpt = models.TextField(blank=True)
    body = models.TextField()
    category = models.CharField(max_length=80, blank=True)
    tags = models.CharField(max_length=240, blank=True, help_text="Comma-separated tags")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    cover_image = models.FileField(upload_to="blog/", blank=True, validators=[validate_public_image])
    cover_image_url = models.URLField(blank=True)
    image_alt = models.CharField(max_length=180, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="published")
    is_published = models.BooleanField(default=True)
    is_featured = models.BooleanField(default=False)
    published_at = models.DateTimeField(default=timezone.now)
    seo_title = models.CharField(max_length=70, blank=True)
    meta_description = models.CharField(max_length=160, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-published_at", "-created_at"]
        indexes = [models.Index(fields=["status", "published_at"])]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        return save_with_unique_slug(self, self.title, lambda: super(BlogPost, self).save(*args, **kwargs))

    @property
    def reading_time(self):
        return max(1, round(len(self.body.split()) / 220))


class SiteMetric(models.Model):
    label = models.CharField(max_length=80)
    value = models.CharField(max_length=40)
    description = models.CharField(max_length=160, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=False)

    class Meta:
        ordering = ["sort_order", "label"]

    def __str__(self):
        return f"{self.label}: {self.value}"


class LeadershipMember(models.Model):
    """A public-facing DigiNorth leadership profile.

    ``portrait_static_path`` permits the editorial team to use a vetted local
    repository image while retaining the safer uploaded-image workflow.
    Uploaded portraits take precedence in templates.
    """

    full_name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=180, unique=True, blank=True, allow_unicode=True)
    role = models.CharField(max_length=120)
    ecosystem_area = models.CharField(max_length=140)
    portrait = models.FileField(upload_to="leadership/", blank=True, validators=[validate_public_image])
    portrait_static_path = models.CharField(max_length=255, blank=True, help_text="Optional vetted image path within static/images/.")
    portrait_alt_text = models.CharField(max_length=180, blank=True)
    portrait_focal_position = models.CharField(max_length=40, default="center center", help_text="CSS object-position, e.g. center 30%.")
    short_bio = models.TextField(blank=True)
    full_bio = models.TextField(blank=True)
    display_order = models.PositiveIntegerField(default=0)
    is_featured = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)
    linkedin_url = models.URLField(blank=True)
    website_url = models.URLField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "full_name"]
        indexes = [models.Index(fields=["is_published", "is_archived", "is_featured"])]

    def __str__(self):
        return f"{self.full_name} — {self.role}"

    def save(self, *args, **kwargs):
        return save_with_unique_slug(self, self.full_name, lambda: super(LeadershipMember, self).save(*args, **kwargs))

    @property
    def initials(self):
        return "".join(part[0].upper() for part in self.full_name.split() if part)[:2]


class Discipline(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.name


class Programme(models.Model):
    TYPE_CHOICES = (("academy", "Emerging Technologies Academy"), ("buildlab", "DigiNorth BuildLab"), ("community", "Community"))
    STATUS_CHOICES = (("planned", "Planned"), ("open", "Applications open"), ("active", "Active"), ("completed", "Completed"), ("archived", "Archived"))
    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True, blank=True, allow_unicode=True)
    programme_type = models.CharField(max_length=12, choices=TYPE_CHOICES)
    summary = models.TextField()
    methodology = models.TextField(blank=True)
    duration = models.CharField(max_length=80, blank=True)
    level = models.CharField(max_length=80, blank=True)
    format = models.CharField(max_length=80, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="planned")
    applications_open = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False)

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        return save_with_unique_slug(self, self.name, lambda: super(Programme, self).save(*args, **kwargs))


class Cohort(models.Model):
    programme = models.ForeignKey(Programme, on_delete=models.CASCADE, related_name="cohorts")
    name = models.CharField(max_length=140)
    slug = models.SlugField(max_length=180, unique=True, blank=True, allow_unicode=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Programme.STATUS_CHOICES, default="planned")
    applications_open = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False)

    class Meta:
        ordering = ["-start_date", "name"]

    def __str__(self):
        return f"{self.programme.name} — {self.name}"

    def save(self, *args, **kwargs):
        return save_with_unique_slug(self, f"{self.programme.name}-{self.name}", lambda: super(Cohort, self).save(*args, **kwargs))


class Project(models.Model):
    STAGE_CHOICES = tuple((value, value) for value in ("Discovery", "Research", "Design", "Prototype", "MVP", "Testing", "Deployed", "Scaling", "Completed", "Archived"))
    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True, blank=True, allow_unicode=True)
    summary = models.TextField()
    problem_statement = models.TextField()
    proposed_solution = models.TextField(blank=True)
    why_it_matters = models.TextField(blank=True)
    target_users = models.CharField(max_length=240, blank=True)
    category = models.CharField(max_length=100, blank=True)
    stage = models.CharField(max_length=20, choices=STAGE_CHOICES, default="Discovery")
    progress = models.PositiveSmallIntegerField(default=0, validators=[MinValueValidator(0), MaxValueValidator(100)])
    lead = models.CharField(max_length=140, blank=True)
    technologies = models.CharField(max_length=240, blank=True, help_text="Comma-separated technologies")
    contribution_details = models.TextField(blank=True)
    accepting_contributors = models.BooleanField(default=False)
    demo_url = models.URLField(blank=True)
    repository_url = models.URLField(blank=True)
    cover_image = models.FileField(upload_to="projects/", blank=True, validators=[validate_public_image])
    image_alt = models.CharField(max_length=180, blank=True)
    programme = models.ForeignKey(Programme, on_delete=models.SET_NULL, null=True, blank=True, related_name="projects")
    cohort = models.ForeignKey(Cohort, on_delete=models.SET_NULL, null=True, blank=True, related_name="projects")
    is_published = models.BooleanField(default=False)
    is_featured = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "title"]
        indexes = [models.Index(fields=["is_published", "is_archived", "stage"])]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        return save_with_unique_slug(self, self.title, lambda: super(Project, self).save(*args, **kwargs))

    @property
    def technology_list(self):
        return [item.strip() for item in self.technologies.split(",") if item.strip()]


class Milestone(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="milestones")
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    target_date = models.DateField(null=True, blank=True)
    completed_at = models.DateField(null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_public = models.BooleanField(default=True)

    class Meta:
        ordering = ["sort_order", "target_date"]

    def __str__(self):
        return f"{self.project.title} — {self.title}"


class ProjectUpdate(models.Model):
    STATUS_CHOICES = (("draft", "Draft"), ("submitted", "Submitted"), ("revision", "Needs revision"), ("approved", "Approved"), ("rejected", "Rejected"), ("published", "Published"), ("archived", "Archived"))
    CATEGORY_CHOICES = (("project", "Project"), ("buildlab", "BuildLab"), ("academy", "Academy"), ("community", "Community"), ("research", "Research"), ("event", "Event"), ("milestone", "Milestone"))
    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True, blank=True, allow_unicode=True)
    summary = models.TextField()
    work_completed = models.TextField(blank=True)
    learning = models.TextField(blank=True)
    blocker = models.TextField(blank=True)
    next_step = models.TextField(blank=True)
    category = models.CharField(max_length=12, choices=CATEGORY_CHOICES, default="project")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True, blank=True, related_name="updates")
    programme = models.ForeignKey(Programme, on_delete=models.SET_NULL, null=True, blank=True, related_name="updates")
    cohort = models.ForeignKey(Cohort, on_delete=models.SET_NULL, null=True, blank=True, related_name="updates")
    milestone = models.ForeignKey(Milestone, on_delete=models.SET_NULL, null=True, blank=True, related_name="updates")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="project_updates")
    external_url = models.URLField(blank=True)
    evidence_image = models.FileField(upload_to="updates/", blank=True, validators=[validate_public_image], storage=private_evidence_storage)
    image_alt = models.CharField(max_length=180, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="draft")
    submitted_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviewed_updates")
    review_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-published_at", "-created_at"]
        indexes = [models.Index(fields=["status", "published_at"])]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        return save_with_unique_slug(self, self.title, lambda: super(ProjectUpdate, self).save(*args, **kwargs))


class Enquiry(models.Model):
    TYPE_CHOICES = (("academy", "Academy application"), ("buildlab", "BuildLab application"), ("mentor", "Mentor application"), ("partner", "Partnership enquiry"), ("sponsor", "Sponsorship enquiry"), ("invest", "Investment enquiry"))
    STATUS_CHOICES = JoinSubmission.STATUS_CHOICES
    enquiry_type = models.CharField(max_length=12, choices=TYPE_CHOICES)
    full_name = models.CharField(max_length=150)
    organisation = models.CharField(max_length=180, blank=True)
    email = models.EmailField()
    phone = models.CharField(max_length=20, blank=True)
    message = models.TextField()
    consent = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="new")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["enquiry_type", "status"])]

    def __str__(self):
        return f"{self.get_enquiry_type_display()} — {self.full_name}"


class FestivalRegistration(models.Model):
    STATUS_CHOICES = (
        ("new", "New"),
        ("approved", "Approved"),
        ("declined", "Declined"),
    )
    full_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=20)
    state = models.CharField(max_length=50)
    city = models.CharField(max_length=100)
    tech_skill = models.CharField(max_length=150, blank=True, help_text="e.g. Frontend developer, UI/UX Designer, etc.")
    interested_in_hackathon = models.CharField(max_length=3, choices=(("yes", "Yes"), ("no", "No")), default="no")
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="new")
    email_sent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self):
        return f"{self.full_name} ({self.email})"


class HackathonInvitation(models.Model):
    token = models.CharField(max_length=64, unique=True, default=uuid4)
    full_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Hackathon Invite for {self.email} ({self.token})"


class HackathonIdeaSubmission(models.Model):
    STATUS_CHOICES = (
        ("submitted", "Submitted"),
        ("under_review", "Under Review"),
        ("shortlisted", "Shortlisted"),
        ("finalist", "Finalist"),
        ("winner", "Winner"),
        ("rejected", "Rejected"),
    )
    # An invitation is single-use. Uninvited submissions remain possible when the
    # public application route is intentionally enabled.
    invitation = models.OneToOneField(HackathonInvitation, on_delete=models.SET_NULL, null=True, blank=True)
    submission_id = models.CharField(max_length=20, unique=True, blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="submitted")
    assigned_judge = models.CharField(max_length=150, blank=True)
    admin_notes = models.TextField(blank=True)
    score = models.FloatField(default=0.0)

    # Step 1: Participant Info
    full_name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=50)
    location = models.CharField(max_length=150)
    submission_type = models.CharField(max_length=20, default="Individual")
    team_name = models.CharField(max_length=150, blank=True)
    team_members = models.TextField(blank=True)
    
    # Step 2: Skills & Team
    roles = models.TextField(blank=True)
    role_other = models.CharField(max_length=150, blank=True)
    experience_level = models.CharField(max_length=50, blank=True)
    need_team_members = models.CharField(max_length=10, default="No")
    looking_for_skills = models.TextField(blank=True)
    
    # Step 3: Hackathon Idea
    idea_title = models.CharField(max_length=250)
    one_sentence_description = models.TextField()
    problem_solved = models.TextField()
    who_experiences_problem = models.TextField()
    current_handling = models.TextField(blank=True)
    proposed_solution = models.TextField()
    main_features = models.TextField()
    differentiation = models.TextField()
    category = models.CharField(max_length=100)
    category_other = models.CharField(max_length=150, blank=True)
    target_beneficiaries = models.TextField()
    impact = models.TextField(blank=True)
    
    # Step 4: Implementation Plan
    top_tasks = models.TextField()
    challenges_risks = models.TextField(blank=True)
    supporting_materials_types = models.TextField(blank=True)
    supporting_materials_link = models.TextField(blank=True)
    supporting_file = models.FileField(upload_to="hackathon_submissions/", blank=True)
    
    # Step 5: Submission & Participation
    worked_on_before = models.CharField(max_length=50, blank=True)
    current_stage = models.CharField(max_length=50, blank=True)
    can_attend_full_period = models.CharField(max_length=20, default="Yes")
    willing_to_present = models.CharField(max_length=20, default="Yes")
    agree_review = models.BooleanField(default=True)
    agree_rules = models.BooleanField(default=True)
    additional_notes = models.TextField(blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.idea_title} by {self.full_name}"

    def save(self, *args, **kwargs):
        if not self.submission_id:
            from secrets import randbelow
            while not self.submission_id:
                candidate = f"DNH26-{randbelow(900000) + 100000}"
                if not type(self).objects.filter(submission_id=candidate).exists():
                    self.submission_id = candidate
        super().save(*args, **kwargs)

    def calculate_score(self):
        reviews = self.reviews.all()
        if not reviews.exists():
            return 0.0
        avg = sum(r.overall_score for r in reviews) / reviews.count()
        self.score = round(avg, 1)
        self.save(update_fields=["score"])
        return self.score

    @property
    def get_structured_team_members(self):
        if not self.team_members:
            return []
        import json
        try:
            parsed = json.loads(self.team_members)
            if isinstance(parsed, list):
                result = []
                for idx, m in enumerate(parsed[:5], 1):
                    if isinstance(m, dict):
                        result.append({"index": idx, "name": m.get("name", ""), "contact": m.get("contact", "")})
                    elif isinstance(m, str):
                        result.append({"index": idx, "name": m, "contact": ""})
                return result
        except Exception:
            pass

        # Fallback for plain text or line-separated list
        result = []
        lines = [line.strip() for line in self.team_members.splitlines() if line.strip()]
        for idx, line in enumerate(lines[:5], 1):
            if " — " in line:
                parts = line.split(" — ", 1)
                result.append({"index": idx, "name": parts[0].strip(), "contact": parts[1].strip()})
            elif " - " in line:
                parts = line.split(" - ", 1)
                result.append({"index": idx, "name": parts[0].strip(), "contact": parts[1].strip()})
            elif "(" in line and line.endswith(")"):
                parts = line.rsplit("(", 1)
                result.append({"index": idx, "name": parts[0].strip(), "contact": parts[1].rstrip(")").strip()})
            else:
                result.append({"index": idx, "name": line, "contact": ""})
        return result


class HackathonReview(models.Model):
    submission = models.ForeignKey(HackathonIdeaSubmission, on_delete=models.CASCADE, related_name="reviews")
    judge_name = models.CharField(max_length=150, default="Admin Judge")
    score_innovation = models.PositiveSmallIntegerField(default=5)
    score_technical = models.PositiveSmallIntegerField(default=5)
    score_impact = models.PositiveSmallIntegerField(default=5)
    score_design = models.PositiveSmallIntegerField(default=5)
    score_presentation = models.PositiveSmallIntegerField(default=5)
    comments = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Review for {self.submission.idea_title} by {self.judge_name}"

    @property
    def overall_score(self):
        total_raw = self.score_innovation + self.score_technical + self.score_impact + self.score_design + self.score_presentation
        return round((total_raw / 25.0) * 100, 1)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.submission.calculate_score()


class ActivityLog(models.Model):
    actor = models.CharField(max_length=150, default="System")
    action = models.TextField()
    icon_type = models.CharField(max_length=50, default="activity")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.actor}: {self.action}"


class Announcement(models.Model):
    title = models.CharField(max_length=200)
    message = models.TextField()
    target = models.CharField(max_length=50, default="all")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title


class AdminProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="admin_profile")
    admin_id = models.CharField(max_length=20, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["admin_id"]

    def __str__(self):
        return f"{self.admin_id} — {self.user.get_full_name() or self.user.username}"

    @property
    def role_name(self):
        groups = set(self.user.groups.values_list("name", flat=True))
        for r in ["Super Admin", "Event Manager", "Judge / Reviewer", "Communication Manager"]:
            if r in groups:
                return r
        if self.user.is_superuser:
            return "Super Admin"
        return "Unassigned"





class CommunityRegistration(models.Model):
    STATUS_CHOICES = (
        ("new", "New"),
        ("reviewing", "Reviewing"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
    )
    # Basic Information
    full_name = models.CharField(max_length=150)
    preferred_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(unique=True)
    location = models.CharField(max_length=200, blank=True)
    preferred_channel = models.CharField(max_length=100, blank=True)
    links = models.TextField(blank=True)

    # Technical Background
    participant_type = models.CharField(max_length=100, blank=True)
    tech_areas = models.TextField(blank=True)
    tools_languages = models.TextField(blank=True)
    tech_experience = models.CharField(max_length=100, blank=True)
    years_in_tech = models.CharField(max_length=50, blank=True)
    current_project = models.TextField(blank=True)
    proud_achievement = models.TextField(blank=True)

    # Interests & Goals
    reasons_joining = models.TextField(blank=True)
    goals = models.TextField(blank=True)
    learning_topics = models.TextField(blank=True)
    activities = models.TextField(blank=True)
    learning_format = models.CharField(max_length=100, blank=True)

    # Contribution
    contributions = models.TextField(blank=True)
    teaching_interest = models.CharField(max_length=50, blank=True)
    teaching_topic = models.TextField(blank=True)
    opportunities = models.TextField(blank=True)

    # Community Expectations
    valuable_expectations = models.TextField(blank=True)
    participation_frequency = models.CharField(max_length=100, blank=True)
    announcement_consent = models.BooleanField(default=False)
    rules_agreement = models.BooleanField(default=False)
    additional_info = models.TextField(blank=True)

    # Hackathon Interest
    hackathon_interest = models.BooleanField(default=False)
    hackathon_areas = models.TextField(blank=True)
    hackathon_other = models.CharField(max_length=150, blank=True)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="new")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.full_name} ({self.email})"


class EmailTemplate(models.Model):
    TRANSACTIONAL = "transactional"
    CAMPAIGN = "campaign"
    TYPE_CHOICES = ((TRANSACTIONAL, "Transactional"), (CAMPAIGN, "Campaign"))
    name = models.CharField(max_length=120)
    key = models.SlugField(max_length=120, unique=True)
    email_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    subject_template = models.CharField(max_length=255)
    html_template = models.TextField()
    text_template = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class EmailCampaign(models.Model):
    STATUS_CHOICES = tuple((value, value.replace("_", " ").title()) for value in ("draft", "scheduled", "queued", "sending", "completed", "partially_failed", "failed", "cancelled"))
    AUDIENCE_CHOICES = tuple((value, value.replace("_", " ").title()) for value in ("one", "selected", "community_all", "community_announcements", "hackathon_interested", "pending_invitation", "invited", "submitters", "under_review", "shortlisted", "finalists", "winners", "rejected"))
    title = models.CharField(max_length=200)
    subject = models.CharField(max_length=255)
    body_html = models.TextField()
    body_text = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="email_campaigns")
    audience_type = models.CharField(max_length=40, choices=AUDIENCE_CHOICES)
    recipient_limit = models.PositiveIntegerField(null=True, blank=True)
    ordering = models.CharField(max_length=12, choices=(("oldest", "Oldest first"), ("newest", "Newest first")), default="oldest")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="draft")
    scheduled_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        permissions = (("send_email_campaign", "Can send email campaigns"), ("manage_email_campaign", "Can manage email campaigns"))

    def counts(self):
        from django.db.models import Count
        return {row["status"]: row["count"] for row in self.recipients.values("status").annotate(count=Count("id"))}


class EmailCampaignRecipient(models.Model):
    STATUS_CHOICES = tuple((value, value.title()) for value in ("pending", "queued", "sending", "sent", "delivered", "failed", "bounced", "complained", "skipped", "cancelled"))
    campaign = models.ForeignKey(EmailCampaign, on_delete=models.CASCADE, related_name="recipients")
    recipient_email = models.EmailField()
    recipient_name = models.CharField(max_length=150, blank=True)
    source_type = models.CharField(max_length=40, blank=True)
    source_object_id = models.PositiveBigIntegerField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="pending")
    provider_message_id = models.CharField(max_length=255, blank=True, db_index=True)
    idempotency_key = models.CharField(max_length=255, unique=True)
    queued_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    failed_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("campaign", "recipient_email"), name="unique_campaign_recipient_email")]
        ordering = ("created_at",)


class EmailMessage(models.Model):
    STATUS_CHOICES = EmailCampaignRecipient.STATUS_CHOICES
    message_type = models.CharField(max_length=80)
    recipient_email = models.EmailField()
    recipient_name = models.CharField(max_length=150, blank=True)
    subject = models.CharField(max_length=255)
    body_html = models.TextField()
    body_text = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="queued")
    provider_message_id = models.CharField(max_length=255, blank=True, db_index=True)
    idempotency_key = models.CharField(max_length=255, unique=True)
    source_type = models.CharField(max_length=40, blank=True)
    source_object_id = models.PositiveBigIntegerField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    failed_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class EmailEvent(models.Model):
    provider = models.CharField(max_length=40)
    provider_event_id = models.CharField(max_length=255, unique=True)
    provider_message_id = models.CharField(max_length=255, blank=True, db_index=True)
    event_type = models.CharField(max_length=80)
    recipient_email = models.EmailField(blank=True)
    payload = models.JSONField(default=dict)
    received_at = models.DateTimeField(auto_now_add=True)


class EmailSuppression(models.Model):
    email = models.EmailField(unique=True)
    reason = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)
