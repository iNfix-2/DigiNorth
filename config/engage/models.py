"""What brings people back to DigiNorth, and whether it works.

Visits record which pages signed-in people open and for how long they are active there. Emails are the weekly summary,
the note for people who have been away and the reminder to finish setting up an account; each is written down before it
is sent, so management can see exactly what went out. Openings are projects that members may ask to join.

The community side: posts, comments and cheers on the feed, weekly challenges, and whether someone shows in the member
directory. Points, streaks and badges are worked out from these records (points.py), never stored, so they cannot drift.
"""
from django.db import models
from django.utils import timezone

from config.accounts.models import RoleAssignment
from config.operations.models import Project
from config.people.models import ApplicantIntake


class Visit(models.Model):
    """One page someone opened while signed in, and how many seconds they were active on it."""
    workspace = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="visits")
    page = models.CharField(max_length=60, blank=True)
    path = models.CharField(max_length=300)
    title = models.CharField(max_length=160, blank=True)
    source = models.CharField(max_length=16, blank=True, help_text="The email that brought them, if any.")
    started = models.DateTimeField(default=timezone.now, db_index=True)
    seconds = models.PositiveIntegerField(default=0)
    # db_default keeps a default in the database itself, so the code before Release 1 can still add visits after an undo.
    device = models.CharField(max_length=8, blank=True, default="", db_default="",
                              help_text="phone, tablet or computer, from the browser's own description. The description itself is not kept.")

    class Meta:
        indexes = [models.Index(fields=["workspace", "started"])]


class Switch(models.Model):
    """One kind of email that brings people back, which management turns on or off."""
    key = models.CharField(max_length=16, unique=True)
    on = models.BooleanField(default=False)
    changed_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    changed = models.DateTimeField(auto_now=True)


class Email(models.Model):
    class Kind(models.TextChoices):
        WEEKLY = "weekly", "Weekly summary"
        QUIET = "quiet", "While you were away"
        SETUP = "setup", "Finish setting up your account"
        REPLIES = "replies", "Replies to your posts"
        NEWS = "news", "What's new on DigiNorth"
        ALERT = "alert", "Something for you (a reply or a change)"
        PERSONAL = "personal", "A personal note from the team"
        BRAINBREAK = "brainbreak", "Daily Brain Break"

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting to send"
        SENDING = "sending", "Sending"
        ACCEPTED = "accepted", "Sent"
        DELIVERED = "delivered", "Delivered"
        BOUNCED = "bounced", "Bounced"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Not sent"

    kind = models.CharField(max_length=12, choices=Kind)
    key = models.CharField(max_length=80, unique=True, help_text="One email per person per occasion, however often the job runs.")
    workspace = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.CASCADE, related_name="engage_emails")
    intake = models.ForeignKey(ApplicantIntake, null=True, blank=True, on_delete=models.CASCADE, related_name="engage_emails")
    address = models.EmailField()
    subject = models.CharField(max_length=200)
    html = models.TextField()
    text = models.TextField()
    status = models.CharField(max_length=12, choices=Status, default=Status.PENDING, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    provider_id = models.CharField(max_length=160, blank=True, db_index=True)
    error = models.CharField(max_length=300, blank=True)
    queued_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    sent = models.DateTimeField(null=True, blank=True)
    clicked = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created",)


class Unsubscribe(models.Model):
    """Someone who asked not to get one kind of these emails."""
    workspace = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=12, choices=Email.Kind)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("workspace", "kind"), name="engage_unsubscribe_once")]


class Opening(models.Model):
    """A project that members can see and ask to join."""
    project = models.OneToOneField(Project, on_delete=models.CASCADE, related_name="opening")
    looking_for = models.CharField("Who the team is looking for", max_length=300, blank=True)
    roles = models.TextField("Roles the team needs", max_length=600, blank=True, help_text="One role per line.")
    first_task = models.TextField("A first task for someone new", max_length=600, blank=True)
    opened_by = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="+")
    opened = models.DateTimeField(default=timezone.now)
    closed = models.DateTimeField(null=True, blank=True)
    responder = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                  help_text="Who answers members for this team. Empty means the project lead.")
    backup = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                               help_text="Who answers when the responder has been away for two days or more.")
    waiting_check = models.BooleanField(default=False, db_default=False, help_text="Started by a member and not yet looked at by the DigiNorth team, so it "
                                                                 "isn't listed in Projects. The team's own space works meanwhile.")
    capacity = models.PositiveSmallIntegerField(null=True, blank=True, help_text="How many more people the team can take. Empty means no limit.")


class JoinRequest(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="join_requests")
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="join_requests")
    message = models.TextField("Why you want to join", max_length=600, blank=True)
    role = models.CharField("The role they'd like", max_length=80, blank=True, default="", db_default="")
    created = models.DateTimeField(auto_now_add=True)
    decided = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    accepted = models.BooleanField(null=True)
    invited_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                   help_text="Set when the team invited this member: the member says yes or no, not the lead.")

    class Meta:
        ordering = ("-created",)
        constraints = [models.UniqueConstraint(fields=("project", "member"), name="engage_one_request_per_project")]


class ProjectTodo(models.Model):
    """One thing a project team needs to do. Kept deliberately small: a line, who's on it, and whether it's done."""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="todos")
    title = models.CharField(max_length=200)
    owner = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                              help_text="Who's doing it. Empty means anyone on the team can pick it up.")
    done = models.DateTimeField(null=True, blank=True)
    done_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_by = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("done", "created", "pk")

    def __str__(self):
        return self.title


# ---- Community: the feed, challenges and the member directory ----------------------------------------------------------

class Challenge(models.Model):
    """A small thing to do this week, open to every member. Taking part means sharing a post about it on the feed."""
    title = models.CharField(max_length=140)
    brief = models.TextField("What to do", max_length=2000)
    starts = models.DateTimeField()
    ends = models.DateTimeField()
    points = models.PositiveSmallIntegerField(default=10)
    created_by = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="+")
    created = models.DateTimeField(auto_now_add=True)
    announced = models.DateTimeField(null=True, blank=True, help_text="When members were told it had started.")

    class Meta:
        ordering = ("-starts", "-pk")
        constraints = [models.CheckConstraint(condition=models.Q(ends__gt=models.F("starts")), name="engage_challenge_valid_times")]

    def __str__(self):
        return self.title

    def is_open(self, now=None):
        now = now or timezone.now()
        return self.starts <= now < self.ends


class Post(models.Model):
    """Something a person shared on the community feed: news, a question, their work, a challenge entry or a project update."""
    class Kind(models.TextChoices):
        UPDATE = "update", "Update"
        QUESTION = "question", "Question"
        SHOWCASE = "showcase", "Show and tell"
        ENTRY = "entry", "Challenge entry"
        PROJECT = "project", "Project update"

    author = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="community_posts")
    kind = models.CharField(max_length=12, choices=Kind, default=Kind.UPDATE)
    body = models.TextField(max_length=3000)
    link = models.URLField(max_length=500, blank=True)
    image = models.BinaryField(null=True, editable=False)
    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.SET_NULL, related_name="community_posts")
    challenge = models.ForeignKey(Challenge, null=True, blank=True, on_delete=models.SET_NULL, related_name="entries")
    pinned = models.BooleanField(default=False)
    hidden = models.DateTimeField(null=True, blank=True)
    hidden_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created", "-pk")
        # One entry per person per challenge. Posts without a challenge are not limited (NULLs never clash).
        constraints = [models.UniqueConstraint(fields=("author", "challenge"), name="engage_one_entry_per_challenge")]


class Comment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="community_comments")
    body = models.TextField(max_length=1500)
    created = models.DateTimeField(auto_now_add=True, db_index=True)
    hidden = models.DateTimeField(null=True, blank=True)
    useful = models.DateTimeField(null=True, blank=True, help_text="When the post's author marked this reply as useful.")

    class Meta:
        ordering = ("created", "pk")


class Cheer(models.Model):
    """A quick "well done" on a post. One per person per post."""
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="cheers")
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("post", "member"), name="engage_one_cheer_per_post")]


class DirectoryChoice(models.Model):
    """Whether someone asked to be left out of the member directory. Everyone shows unless they say otherwise."""
    workspace = models.OneToOneField(RoleAssignment, on_delete=models.CASCADE, related_name="directory_choice")
    hidden = models.BooleanField(default=False)
    changed = models.DateTimeField(auto_now=True)


# ---- A reason to come back: drafts, project questions, what changed, portfolios and who did what ---------------------

class Contribution(models.Model):
    """One useful thing a member did: a saved answer, a reply, a draft started, work handed in, a project question answered.

    Used to count first and repeat contributions. Page views, cheers, sign-ins and autosaves are never written here.
    The key makes each action count once, however often it is saved or retried. No text is copied here."""
    workspace = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="contributions")
    kind = models.CharField(max_length=20)
    object_type = models.CharField(max_length=20)
    object_id = models.PositiveIntegerField()
    at = models.DateTimeField(default=timezone.now, db_index=True)
    source = models.CharField(max_length=16, blank=True, help_text="The email that brought them, if any.")
    key = models.CharField(max_length=120, unique=True)

    class Meta:
        indexes = [models.Index(fields=["workspace", "at"])]


class Draft(models.Model):
    """A member's private, unfinished answer to a task. Only they can see it until they hand it in."""
    task = models.ForeignKey("operations.Task", on_delete=models.CASCADE, related_name="drafts")
    author = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="drafts")
    form = models.CharField(max_length=16, default="general")
    step = models.PositiveSmallIntegerField(default=0)
    data = models.JSONField(default=dict, blank=True)
    version = models.PositiveIntegerField(default=1, help_text="Goes up with each save, so two devices never overwrite each other.")
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    handed_in = models.PositiveIntegerField(null=True, blank=True, help_text="The submission version it last became.")

    class Meta:
        constraints = [models.UniqueConstraint(fields=("task", "author"), name="engage_one_draft_per_task")]


class Question(models.Model):
    """A small question a project team (or the community team) asks members. Answering takes a minute or two."""
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft: only the team can see it"
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.CASCADE, related_name="questions")
    prompt = models.CharField(max_length=200)
    detail = models.TextField(max_length=600, blank=True, help_text="Why it matters, in a sentence or two.")
    choices = models.TextField(max_length=600, blank=True, help_text="Answers to choose from, one per line. Leave empty for a written answer.")
    allow_text = models.BooleanField(default=True, help_text="Members can add a few words of their own.")
    minutes = models.PositiveSmallIntegerField(default=2)
    owner = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="+", help_text="Who reads the answers and replies.")
    backup = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    cohort = models.ForeignKey("operations.Cohort", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                               help_text="Only members of this cohort see it (for a pilot). Empty means every member.")
    day = models.CharField(max_length=40, blank=True, help_text="For the weekly rhythm, for example 'Monday: find a problem'.")
    opens = models.DateTimeField(default=timezone.now)
    closes = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=8, choices=Status, default=Status.DRAFT, db_index=True)
    created_by = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-opens", "-pk")

    def __str__(self):
        return self.prompt

    def options(self):
        return [line.strip(" -•*\t") for line in (self.choices or "").splitlines() if line.strip(" -•*\t")][:6]

    def is_live(self, now=None):
        now = now or timezone.now()
        return self.status == self.Status.OPEN and self.opens <= now and (self.closes is None or self.closes > now)


class Answer(models.Model):
    """One member's answer to a question. Only the team that asked can read it."""
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="answers")
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="answers")
    choice = models.CharField(max_length=200, blank=True)
    text = models.TextField(max_length=1000, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("created", "pk")
        constraints = [models.UniqueConstraint(fields=("question", "member"), name="engage_one_answer_per_question")]


class Change(models.Model):
    """What the team did with the answers: a change they made, or a note that they are still looking into it."""
    class Kind(models.TextChoices):
        CHANGE = "change", "We made a change"
        LOOKING = "looking", "Still investigating"

    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="changes")
    author = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=8, choices=Kind, default=Kind.CHANGE)
    summary = models.TextField("What changed", max_length=1000)
    sample = models.TextField("The updated version", max_length=1500, blank=True)
    link = models.URLField(max_length=500, blank=True)
    follow_up = models.CharField("One question for the people who answered", max_length=300, blank=True)
    used = models.ManyToManyField(Answer, blank=True, related_name="used_in")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created", "-pk")


class ChangeReply(models.Model):
    """A member's feedback on a change, seen by the team."""
    change = models.ForeignKey(Change, on_delete=models.CASCADE, related_name="replies")
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    body = models.TextField(max_length=1000)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created", "pk")


class Follow(models.Model):
    """Someone who wants to hear when a project changes, without joining the team."""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="followers")
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("project", "member"), name="engage_follow_once")]


class Dismissal(models.Model):
    """A suggestion a member said "Not for me" to. It stays away until they change their interests."""
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=10)
    target = models.PositiveIntegerField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("member", "kind", "target"), name="engage_dismiss_once")]


class PortfolioEntry(models.Model):
    """Something a member learnt, made or contributed, with who confirmed it. Private until the member shares it."""
    class Source(models.TextChoices):
        SELF = "self", "Added by the member"
        WORK = "work", "Approved work"
        ANSWER = "answer", "A project used their idea"
        PROJECT = "project", "Project team member"

    class Verified(models.TextChoices):
        SELF = "self", "Self-reported"
        LEAD = "lead", "Confirmed by the project lead"
        REVIEWER = "reviewer", "Verified by a reviewer"

    class Visibility(models.TextChoices):
        PRIVATE = "private", "Only me"
        MEMBERS = "members", "DigiNorth members"

    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="portfolio")
    source = models.CharField(max_length=8, choices=Source, default=Source.SELF)
    source_id = models.PositiveIntegerField(default=0)
    title = models.CharField(max_length=160)
    summary = models.TextField(max_length=1000, blank=True)
    role = models.CharField("Your role", max_length=120, blank=True)
    happened = models.DateField(default=timezone.localdate)
    outcome = models.CharField(max_length=300, blank=True)
    verified = models.CharField(max_length=8, choices=Verified, default=Verified.SELF)
    verified_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    visibility = models.CharField(max_length=8, choices=Visibility, default=Visibility.PRIVATE)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-happened", "-pk")
        constraints = [models.UniqueConstraint(fields=("member", "source", "source_id"), condition=~models.Q(source="self"),
                                               name="engage_portfolio_once_per_source")]


class OutreachNote(models.Model):
    """The team got in touch with a member outside DigiNorth (a call, WhatsApp, an email). Counted as contact, never as taking part."""
    class Channel(models.TextChoices):
        EMAIL = "email", "Personal email"
        WHATSAPP = "whatsapp", "WhatsApp"
        PHONE = "phone", "Phone call"
        PERSON = "person", "In person"

    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    issue = models.CharField(max_length=20)
    channel = models.CharField(max_length=10, choices=Channel)
    note = models.CharField(max_length=300, blank=True)
    replied = models.BooleanField(default=False)
    follow_up = models.DateField(null=True, blank=True)
    by = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created", "-pk")


class FeedbackRequest(models.Model):
    """A member asked someone to look at one extract of a private draft. Only the extract is shared, never the whole draft."""
    class State(models.TextChoices):
        REQUESTED = "requested", "Requested"
        REPLIED = "replied", "Replied"
        HELP = "help", "Needs help"
        WITHDRAWN = "withdrawn", "Withdrawn"

    draft = models.ForeignKey(Draft, on_delete=models.CASCADE, related_name="feedback_requests")
    extract = models.TextField("The part you want feedback on", max_length=1500)
    question = models.CharField("What you'd like to know", max_length=300)
    recipient = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="feedback_asked",
                                  help_text="Empty means 'Find someone for me': a facilitator picks someone.")
    state = models.CharField(max_length=10, choices=State, default=State.REQUESTED, db_index=True)
    reply = models.TextField(max_length=1500, blank=True)
    replied = models.DateTimeField(null=True, blank=True)
    added = models.DateTimeField(null=True, blank=True, help_text="When the author added the reply to their draft.")
    history = models.JSONField(default=list, blank=True, help_text="Who it was passed to, and when.")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created", "-pk")


# ---- Release 1: the two-minute first step and the people who answer first posts ------------------------------------------

class FirstStep(models.Model):
    """A member's two-minute first contribution from Home: a problem they noticed, and who they chose to show it to.

    One per member, so pressing the button twice can never make two posts. It becomes part 1 of their Week 1 draft; a
    post is made only when they chose to share it."""
    class Audience(models.TextChoices):
        COMMUNITY = "community", "Members and staff, in Community"
        PRIVATE = "private", "Only me, in my Week 1 draft"

    workspace = models.OneToOneField(RoleAssignment, on_delete=models.CASCADE, related_name="first_step")
    task = models.ForeignKey("operations.Task", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    audience = models.CharField(max_length=10, choices=Audience)
    post = models.OneToOneField(Post, null=True, blank=True, on_delete=models.SET_NULL, related_name="first_step")
    created = models.DateTimeField(auto_now_add=True)


class Responder(models.Model):
    """Someone who answers members' posts while they wait for a first reply, on the days of the week they cover.

    Nobody counts as covering a day until they have agreed (CONFIRMED): a proposed or asked row is a plan, not a promise."""
    class Kind(models.TextChoices):
        PRIMARY = "primary", "Primary"
        BACKUP = "backup", "Backup"

    class Status(models.TextChoices):
        PROPOSED = "proposed", "Proposed, not asked yet"
        ASKED = "asked", "Asked, no answer yet"
        CONFIRMED = "confirmed", "Agreed"
        DECLINED = "declined", "Declined"
        ENDED = "ended", "Stopped"

    person = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="responder_rows")
    kind = models.CharField(max_length=8, choices=Kind, default=Kind.PRIMARY)
    cohort = models.ForeignKey("operations.Cohort", null=True, blank=True, on_delete=models.CASCADE, related_name="+",
                               help_text="Empty: posts from any member.")
    weekdays = models.CharField(max_length=7, default="0123456", help_text="Days of the week covered: 0 is Monday, 6 is Sunday.")
    starts = models.DateField()
    ends = models.DateField(null=True, blank=True, help_text="Empty: until stopped. The same as the start: one day only.")
    status = models.CharField(max_length=10, choices=Status, default=Status.PROPOSED, db_index=True)
    note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(auto_now_add=True)
    changed = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("starts", "kind", "pk")


class ResponderAway(models.Model):
    """Days a responder can't answer. Their posts go to whoever else is on duty, and the queue says so."""
    person = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="responder_away")
    starts = models.DateField()
    ends = models.DateField()
    note = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(auto_now_add=True)


class ReplyAssignment(models.Model):
    """A waiting post handed to one person by hand. Without one, the post belongs to whoever the rota has on duty."""
    post = models.OneToOneField(Post, on_delete=models.CASCADE, related_name="reply_assignment")
    responder = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.CharField(max_length=160, blank=True)
    assigned = models.DateTimeField(default=timezone.now)


class ShareLink(models.Model):
    """A short address staff share in one place, such as a WhatsApp group: diginorth.net/j/<slug>/.
    It counts who opened it and, for people who then register or sign in, who they are. Nothing else is kept about them."""
    slug = models.SlugField(max_length=40, unique=True)
    label = models.CharField(max_length=120)
    created_by = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT, related_name="+")
    created = models.DateTimeField(auto_now_add=True)
    closed = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created", "-pk")

    def __str__(self):
        return self.label


class ShareVisit(models.Model):
    """One browser that opened a shared link. `browser` is a random number kept in that browser's own cookie, so opening
    the link again counts as the same visitor. No address, device or network details are stored. A visit gets a person
    only when that browser signs in (workspace) or starts registering (intake)."""
    link = models.ForeignKey(ShareLink, on_delete=models.CASCADE, related_name="visits")
    browser = models.CharField(max_length=32, db_index=True)
    first_seen = models.DateTimeField(default=timezone.now, db_index=True)
    last_seen = models.DateTimeField(default=timezone.now)
    opens = models.PositiveIntegerField(default=1)
    workspace = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="share_visits")
    signed_in = models.DateTimeField(null=True, blank=True)
    intake = models.ForeignKey(ApplicantIntake, null=True, blank=True, on_delete=models.SET_NULL, related_name="share_visits")
    registered = models.DateTimeField(null=True, blank=True)
    staff = models.BooleanField(default=False, help_text="The browser turned out to be the team's or a test account's. Left out of the figures.")

    class Meta:
        ordering = ("-first_seen", "-pk")
        constraints = [models.UniqueConstraint(fields=("link", "browser"), name="engage_share_visit_once")]
