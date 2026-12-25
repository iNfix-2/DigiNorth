"""Learning and mentoring: a learning path per track, a member's own plan, mentors who volunteer, and the shared space
where a mentor and a learner work together.

What members see is only what staff approved: a drafted learning step stays hidden until someone in management
approves it. Nobody is listed as a mentor until they have said yes themselves. A mentorship's space is read by the
two people in it, and by DigiNorth staff if there is a concern; the page says so. Phone numbers are never shown.
"""
from django.db import models
from django.db.models import F, Q

from config.accounts.models import RoleAssignment
from config.operations.models import Track


class Level(models.TextChoices):
    BEGINNER = "beginner", "New to this"
    EXPOSURE = "exposure", "Tried a little"
    INTERMEDIATE = "intermediate", "Built things before"


class LearningStep(models.Model):
    """One step of a track's path: something to learn, where to learn it free, and a small thing to make."""
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"
        RETIRED = "retired", "Retired"

    track = models.ForeignKey(Track, on_delete=models.PROTECT, related_name="learning_steps")
    position = models.PositiveIntegerField()
    title = models.CharField(max_length=160)
    why = models.TextField(max_length=600, help_text="What the member can do after this step.")
    resource = models.CharField(max_length=160, help_text="Where to learn it, e.g. the course or page name.")
    url = models.URLField(max_length=500)
    minutes = models.PositiveSmallIntegerField(default=30)
    practice = models.TextField(max_length=600, blank=True, help_text="A small thing to make or try, to show it worked.")
    status = models.CharField(max_length=10, choices=Status, default=Status.DRAFT, db_index=True)
    source = models.CharField(max_length=20, default="staff")          # "starter" (drafted for review) or "staff"
    created_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    approved = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("track", "position", "pk")

    def __str__(self):
        return self.title


class LearningPlan(models.Model):
    """What a member is learning: one track, where they're starting from, their goal and the time they have."""
    member = models.OneToOneField(RoleAssignment, on_delete=models.CASCADE, related_name="learning_plan")
    track = models.ForeignKey(Track, on_delete=models.PROTECT, related_name="+")
    level = models.CharField(max_length=14, choices=Level, default=Level.BEGINNER)
    goal = models.CharField(max_length=300, blank=True)
    hours = models.PositiveSmallIntegerField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)


class StepProgress(models.Model):
    """A step a member finished (or already knew), with a line on what they made or learned."""
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="learning_progress")
    step = models.ForeignKey(LearningStep, on_delete=models.CASCADE, related_name="progress")
    note = models.CharField(max_length=500, blank=True)
    link = models.URLField(max_length=500, blank=True)
    knew = models.BooleanField(default=False)
    done = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("member", "step"), name="learning_one_progress_per_step")]


class MentorProfile(models.Model):
    """A member (or staff member) who mentors. Invited people are not mentors until they accept."""
    class Status(models.TextChoices):
        INVITED = "invited", "Invited"
        ACTIVE = "active", "Mentoring"
        PAUSED = "paused", "Paused"
        DECLINED = "declined", "Said no"

    member = models.OneToOneField(RoleAssignment, on_delete=models.CASCADE, related_name="mentor_profile")
    status = models.CharField(max_length=10, choices=Status, default=Status.INVITED, db_index=True)
    tracks = models.ManyToManyField(Track, blank=True, related_name="+")
    other_topics = models.CharField(max_length=200, blank=True)
    about = models.TextField(max_length=600, blank=True)
    capacity = models.PositiveSmallIntegerField(default=2)
    availability = models.CharField(max_length=150, blank=True)
    offer = models.TextField(max_length=2000, blank=True)               # their own words from the application
    invited_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    invited = models.DateTimeField(null=True, blank=True)
    answered = models.DateTimeField(null=True, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)


class MentorshipRequest(models.Model):
    """A learner asking for a mentor. Staff read it and propose someone."""
    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for a mentor"
        MATCHED = "matched", "Matched"
        CLOSED = "closed", "Closed"
        WITHDRAWN = "withdrawn", "Withdrawn"

    class Mode(models.TextChoices):
        ONLINE = "online", "Online, on DigiNorth"
        PERSON = "person", "In person when possible"
        EITHER = "either", "Either"

    learner = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="mentor_requests")
    track = models.ForeignKey(Track, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    topic = models.CharField(max_length=150, blank=True)
    goal = models.TextField(max_length=600)
    help = models.JSONField(default=list, blank=True)
    when = models.CharField(max_length=150, blank=True)
    mode = models.CharField(max_length=8, choices=Mode, default=Mode.ONLINE)
    status = models.CharField(max_length=10, choices=Status, default=Status.WAITING, db_index=True)
    staff_note = models.TextField(max_length=1000, blank=True)        # staff only
    handled_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created", "pk")
        constraints = [models.UniqueConstraint(fields=("learner",), condition=Q(status="waiting"),
                                               name="learning_one_waiting_request")]


class Mentorship(models.Model):
    """A mentor and a learner working together. Proposed by staff; active once the mentor accepts."""
    class Status(models.TextChoices):
        PROPOSED = "proposed", "Waiting for the mentor"
        ACTIVE = "active", "Active"
        DECLINED = "declined", "Mentor said no"
        ENDED = "ended", "Ended"

    request = models.ForeignKey(MentorshipRequest, on_delete=models.CASCADE, related_name="matches")
    mentor = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="mentoring")
    learner = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="mentored")
    status = models.CharField(max_length=10, choices=Status, default=Status.PROPOSED, db_index=True)
    note_to_mentor = models.TextField(max_length=600, blank=True)
    proposed_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    proposed = models.DateTimeField(auto_now_add=True)
    started = models.DateTimeField(null=True, blank=True)
    ended = models.DateTimeField(null=True, blank=True)
    end_reason = models.CharField(max_length=300, blank=True)
    next_meeting = models.DateTimeField(null=True, blank=True)
    next_where = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ("-proposed", "-pk")
        constraints = [
            models.CheckConstraint(condition=~Q(mentor=F("learner")), name="learning_mentor_is_not_learner"),
            models.UniqueConstraint(fields=("mentor", "learner"), condition=Q(status__in=("proposed", "active")),
                                    name="learning_one_open_mentorship_per_pair"),
        ]

    @property
    def is_open(self):
        return self.status in (self.Status.PROPOSED, self.Status.ACTIVE)


class MentorshipEntry(models.Model):
    """Something written in a mentorship's space: a note, a question, a check-in, the plan, or a line DigiNorth adds."""
    class Kind(models.TextChoices):
        NOTE = "note", "Note"
        QUESTION = "question", "Question"
        CHECKIN = "checkin", "Check-in"
        PLAN = "plan", "Plan"
        SYSTEM = "system", "DigiNorth"

    mentorship = models.ForeignKey(Mentorship, on_delete=models.CASCADE, related_name="entries")
    author = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=10, choices=Kind, default=Kind.NOTE)
    body = models.TextField(max_length=2000)
    step = models.ForeignKey(LearningStep, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("created", "pk")


class HelpQuestion(models.Model):
    """A Community question asked from Learn, so mentors on that track hear about it."""
    post = models.OneToOneField("engage.Post", on_delete=models.CASCADE, related_name="help_question")
    track = models.ForeignKey(Track, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    asked_by = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    step = models.ForeignKey(LearningStep, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    told = models.PositiveSmallIntegerField(default=0)
    created = models.DateTimeField(auto_now_add=True)
