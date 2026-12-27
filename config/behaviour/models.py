"""Behavioural intelligence: the few records that DigiNorth's other tables cannot already answer.

Most measures are worked out from records that exist anyway (posts, replies, visits, drafts, emails, guide events), so
they cannot drift from what happened. Three things need their own rows:

- Event: a moment no other table records, such as a member seeing the two-minute card, or reading the replies to their
  post. Append-only, one row per occasion where a key is given, and deleted after RETENTION_DAYS.
- Finding: the research register. What we noticed, why we think it happens, what we changed, and whether it worked.
- Report: the daily and weekly summaries the background job writes, so nobody has to remember to ask for one.
"""
from django.db import models
from django.utils import timezone

from config.accounts.models import RoleAssignment

RETENTION_DAYS = 400   # about 13 months: enough to compare a period with the same period last year, and no more


class Event(models.Model):
    workspace = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.CASCADE, related_name="behaviour_events")
    kind = models.CharField(max_length=40, db_index=True)
    object_type = models.CharField(max_length=20, blank=True)
    object_id = models.PositiveBigIntegerField(null=True, blank=True)
    detail = models.CharField(max_length=200, blank=True)
    at = models.DateTimeField(default=timezone.now, db_index=True)
    key = models.CharField(max_length=120, unique=True, null=True, blank=True, help_text="Set when an occasion is counted once.")

    class Meta:
        indexes = [models.Index(fields=["kind", "at"])]

    def __str__(self):
        return f"{self.kind} {self.at:%Y-%m-%d %H:%M}"


class Finding(models.Model):
    """One entry in the research register."""
    class Kind(models.TextChoices):
        DISCOVERY = "discovery", "Discovery"
        EXPERIMENT = "experiment", "Experiment"
        RELEASE = "release", "Release"

    class Priority(models.TextChoices):
        P0 = "P0", "P0: now"
        P1 = "P1", "P1: next"
        P2 = "P2", "P2: later"
        P3 = "P3", "P3: watch"

    class Status(models.TextChoices):
        OPEN = "open", "Noticed"
        INVESTIGATING = "investigating", "Investigating"
        PLANNED = "planned", "Planned"
        BUILDING = "building", "Being built"
        READY = "ready", "Ready, waiting for approval"
        LIVE = "live", "Live, being measured"
        DONE = "done", "Reviewed"
        DROPPED = "dropped", "Dropped"

    class Entry(models.TextChoices):
        OBSERVATION = "observation", "Observation"
        HYPOTHESIS = "hypothesis", "Hypothesis"
        RESULT = "result", "Result"

    reference = models.CharField(max_length=12, unique=True, help_text="RR-001, RR-002 and so on.")
    kind = models.CharField(max_length=12, choices=Kind, default=Kind.DISCOVERY)
    title = models.CharField(max_length=160)
    discovered = models.DateField(default=timezone.localdate)
    observation = models.TextField("Observed problem or opportunity", max_length=3000)
    evidence = models.TextField("Supporting evidence", max_length=3000, blank=True)
    population = models.CharField("Affected population", max_length=300, blank=True)
    hypothesis = models.TextField("Behavioural hypothesis", max_length=2000, blank=True)
    intervention = models.TextField("Proposed intervention", max_length=2000, blank=True)
    priority = models.CharField(max_length=2, choices=Priority, default=Priority.P2)
    status = models.CharField(max_length=14, choices=Status, default=Status.OPEN, db_index=True)
    release = models.CharField("Release version", max_length=40, blank=True)
    switch = models.CharField("Feature switch", max_length=16, blank=True, help_text="The switch that turns this change on, if any.")
    baseline = models.TextField("Baseline measurements", max_length=2000, blank=True)
    success = models.TextField("Success criteria", max_length=2000, blank=True)
    deployed = models.DateTimeField("Deployment date", null=True, blank=True)
    results = models.TextField(max_length=4000, blank=True)
    lessons = models.TextField("Lessons learned", max_length=2000, blank=True)
    next_action = models.TextField("Further action required", max_length=2000, blank=True)
    created_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    updated = models.DateTimeField(auto_now=True)
    # Behavioural Intelligence (v2). All optional, so the entries made before it keep working unchanged.
    # The four columns below have database defaults so that the Release 1 code can still add a finding after an undo
    # that keeps the database as it is (rollback.sh without UNDO_DATABASE=1).
    entry = models.CharField("Register type", max_length=12, choices=Entry, blank=True, db_default="",
                             help_text="Observation, hypothesis or result. Empty on older entries: worked out from the kind.")
    issue = models.CharField("Friction point", max_length=20, blank=True, db_default="", help_text="The friction point this is about, if any.")
    owner = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    result_of = models.OneToOneField("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="result_entry",
                                     help_text="For a result: the experiment it reports. One result per experiment.")
    limitations = models.TextField(max_length=2000, blank=True, db_default="")
    test_starts = models.DateTimeField("Test started", null=True, blank=True)
    test_ends = models.DateTimeField("Test ended", null=True, blank=True)
    scope = models.JSONField("Source and scope", default=dict, db_default=models.Value({}, output_field=models.JSONField()), blank=True,
                             help_text="Where it was saved from and the period and group it describes.")
    created = models.DateTimeField(null=True, blank=True)

    def register_type(self):
        """Observation, hypothesis or result, for the register view."""
        if self.entry:
            return self.entry
        return self.Entry.HYPOTHESIS if self.kind in (self.Kind.EXPERIMENT, self.Kind.RELEASE) else self.Entry.OBSERVATION

    def stage(self):
        """For experiments: planned, testing or reviewed."""
        if self.status in (self.Status.DONE, self.Status.DROPPED):
            return "reviewed"
        if self.status in (self.Status.LIVE,) or self.test_starts:
            return "testing"
        return "planned"

    class Meta:
        ordering = ["-discovered", "-reference"]

    def __str__(self):
        return f"{self.reference} {self.title}"


class Report(models.Model):
    class Kind(models.TextChoices):
        DAILY = "daily", "Daily"
        WEEKLY = "weekly", "Weekly"

    kind = models.CharField(max_length=8, choices=Kind)
    starts = models.DateTimeField()
    ends = models.DateTimeField()
    data = models.JSONField(default=dict)
    alerts = models.JSONField(default=list, blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-starts"]
        constraints = [models.UniqueConstraint(fields=["kind", "starts"], name="behaviour_one_report_per_period")]

    def __str__(self):
        return f"{self.get_kind_display()} report from {timezone.localtime(self.starts):%d %b %Y}"


class FollowUp(models.Model):
    """Something someone in the team will do for one member: answer their first post, or a support follow-up.

    A first-reply item belongs to one post (at most one item per post) and is only ever resolved by a real reply on that
    post from someone other than its author: a note, or closing the item by hand, is never a reply. Who answers it is the
    existing engage.ReplyAssignment (or the rota on duty). A support item is resolved and reopened by hand."""
    class Kind(models.TextChoices):
        FIRST_REPLY = "first_reply", "First reply"
        SUPPORT = "support", "Support"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"

    kind = models.CharField(max_length=12, choices=Kind, default=Kind.SUPPORT)
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="bi_followups")
    post = models.OneToOneField("engage.Post", null=True, blank=True, on_delete=models.CASCADE, related_name="bi_followup")
    subject = models.CharField(max_length=200, blank=True)
    note = models.TextField("Internal note", max_length=3000, blank=True, help_text="Staff only. Never shown to the member.")
    owner = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    status = models.CharField(max_length=10, choices=Status, default=Status.OPEN, db_index=True)
    resolution = models.TextField(max_length=3000, blank=True, help_text="Staff only: what was done.")
    reply = models.ForeignKey("engage.Comment", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                              help_text="The community reply that answered it, if it was answered from here.")
    finding = models.ForeignKey(Finding, null=True, blank=True, on_delete=models.SET_NULL, related_name="followups")
    source = models.CharField(max_length=20, blank=True, help_text="Where it was started: journey, assistant, friction, queue.")
    history = models.JSONField(default=list, blank=True, help_text="Who changed what, and when.")
    created = models.DateTimeField(default=timezone.now, db_index=True)
    created_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    resolved = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["created"]
        indexes = [models.Index(fields=["kind", "status"])]

    def log(self, by, what, detail=""):
        self.history = [*(self.history or []), {"at": timezone.now().isoformat(), "by": by.pk if by else None, "what": what,
                                                "detail": str(detail)[:300]}]


class AlertRead(models.Model):
    """When a manager last read an alert in the Behavioural Intelligence bell. Per person, so one person's reading does not
    clear it for the others."""
    workspace = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    key = models.CharField(max_length=80)
    read = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workspace", "key"], name="behaviour_one_read_per_alert")]
