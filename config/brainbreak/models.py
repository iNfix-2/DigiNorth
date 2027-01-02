"""Brain Break records. Nothing here changes Week 1, projects or any other DigiNorth record: it only adds its own tables.

One progress row per member and stage keeps the best result, so a weaker replay never takes anything away. An attempt
is the stage in play: its moves are saved after each meaningful move, so a game resumes on another device, and the
server replays them to judge a win. A daily pick fixes, for one member and one Lagos date, the stage that email, push
and Home all point to.
"""
from django.db import models
from django.db.models import Q

from config.accounts.models import RoleAssignment


class StageProgress(models.Model):
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="brainbreak_progress")
    game = models.CharField(max_length=24)
    level = models.PositiveSmallIntegerField()
    stage = models.PositiveSmallIntegerField()
    version = models.PositiveIntegerField(help_text="The catalogue version the best result was earned on.")
    stars = models.PositiveSmallIntegerField(default=1)
    fewest_moves = models.PositiveIntegerField()
    fewest_hints = models.PositiveSmallIntegerField(default=0)
    solves = models.PositiveIntegerField(default=1)
    first_solved = models.DateTimeField()
    best_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=("member", "game", "level", "stage"), name="brainbreak_one_progress_per_stage")]
        indexes = [models.Index(fields=("member", "game"))]


class Attempt(models.Model):
    """A stage being played, or played. Only one open attempt per member and stage."""
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="brainbreak_attempts")
    game = models.CharField(max_length=24)
    level = models.PositiveSmallIntegerField()
    stage = models.PositiveSmallIntegerField()
    version = models.PositiveIntegerField()
    moves = models.JSONField(default=list, blank=True)
    hints = models.PositiveSmallIntegerField(default=0)
    seconds = models.PositiveIntegerField(default=0, help_text="Time with the game on screen; paused in the background.")
    revision = models.PositiveIntegerField(default=1, help_text="Goes up with each save, so a stale device never overwrites a newer one.")
    device = models.CharField(max_length=8, blank=True)
    source = models.CharField(max_length=16, blank=True, help_text="What opened it: email, push, home, library, level map.")
    started = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    finished = models.DateTimeField(null=True, blank=True)
    stars = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("member", "game", "level", "stage"), condition=Q(finished=None),
                                               name="brainbreak_one_open_attempt")]
        indexes = [models.Index(fields=("member", "updated"))]


class DailyPick(models.Model):
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="brainbreak_picks")
    day = models.DateField(help_text="Africa/Lagos date.")
    game = models.CharField(max_length=24)
    level = models.PositiveSmallIntegerField()
    stage = models.PositiveSmallIntegerField()
    replay = models.BooleanField(default=False, help_text="They had cleared the game, so this is a replay challenge.")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("member", "day"), name="brainbreak_one_pick_per_day")]


class Reminder(models.Model):
    """At most one Brain Break reminder per member per Lagos date, across email and push."""
    class Channel(models.TextChoices):
        EMAIL = "email", "Email"
        PUSH = "push", "Push"

    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    day = models.DateField()
    channel = models.CharField(max_length=8, choices=Channel)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("member", "day"), name="brainbreak_one_reminder_per_day")]


class Preference(models.Model):
    member = models.OneToOneField(RoleAssignment, on_delete=models.CASCADE, related_name="brainbreak_preference")
    email = models.BooleanField(default=True, help_text="The daily Brain Break email.")
    push = models.BooleanField(default=True, help_text="The daily Brain Break phone notification.")
    sound = models.BooleanField(default=False)
    changed = models.DateTimeField(auto_now=True)


class Featured(models.Model):
    """Management's choice of game for a date. Without one, the games take turns."""
    day = models.DateField(unique=True)
    game = models.CharField(max_length=24)
    chosen_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created = models.DateTimeField(auto_now_add=True)


class GameState(models.Model):
    """Published or retired, per game and optionally per stage (level and stage 0 means the whole game)."""
    game = models.CharField(max_length=24)
    level = models.PositiveSmallIntegerField(default=0)
    stage = models.PositiveSmallIntegerField(default=0)
    retired = models.DateTimeField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)
    changed_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    changed = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("game", "level", "stage"), name="brainbreak_one_state")]


class PilotCohort(models.Model):
    """When any are listed, only members in these cohorts see Brain Break. None listed: every member does."""
    cohort = models.OneToOneField("operations.Cohort", on_delete=models.CASCADE, related_name="+")
    added_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    added = models.DateTimeField(auto_now_add=True)


class ProjectMatch(models.Model):
    """Management's link from a game to a real project, used before the word match."""
    game = models.CharField(max_length=24)
    project = models.ForeignKey("operations.Project", on_delete=models.CASCADE, related_name="+")
    added_by = models.ForeignKey(RoleAssignment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    added = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("game", "project"), name="brainbreak_one_match")]


class FirstTask(models.Model):
    """A new team member's first task (switch team_first): the team's own first task, with a named reviewer and a short
    thread that only the team sees."""
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    project = models.ForeignKey("operations.Project", on_delete=models.CASCADE, related_name="+")
    todo = models.ForeignKey("engage.ProjectTodo", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewer = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    prompt = models.TextField(max_length=600)
    created = models.DateTimeField(auto_now_add=True)
    answered = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("member", "project"), name="brainbreak_one_first_task")]


class FirstTaskMessage(models.Model):
    task = models.ForeignKey(FirstTask, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE, related_name="+")
    body = models.TextField(max_length=1500)
    token = models.CharField(max_length=40, unique=True, help_text="From the form, so a repeated tap sends once.")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created", "pk")
