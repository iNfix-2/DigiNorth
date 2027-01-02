"""The classroom follows the lifetime of a LiveKit room. Media stays off Django."""
from django.db import models
from django.utils import timezone

from config.accounts.models import RoleAssignment


class Lesson(models.Model):
    room = models.CharField(max_length=128, unique=True)
    owner = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE)
    title = models.CharField(max_length=100)
    started = models.DateTimeField(default=timezone.now)
    heartbeat = models.DateTimeField(default=timezone.now)
    ended = models.DateTimeField(null=True, db_index=True)
    # The current guest layer is transient, separate from the instructor's board.
    turn = models.CharField(max_length=32, blank=True)
    artist = models.CharField(max_length=80, blank=True)
    ink = models.JSONField(default=list)
    finished = models.BooleanField(default=False)
    speaker = models.CharField(max_length=80, blank=True)
    until = models.DateTimeField(null=True)
    summary = models.TextField(blank=True)
    exercise = models.TextField(blank=True)


class Seat(models.Model):
    lesson = models.ForeignKey(Lesson, related_name="seats", on_delete=models.CASCADE)
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE)
    identity = models.CharField(max_length=80, unique=True)
    name = models.CharField(max_length=120)
    seen = models.DateTimeField(null=True)
    raised = models.DateTimeField(null=True)
    board_offer = models.BooleanField(default=False)
    mic_offer = models.BooleanField(default=False)
    invited = models.DateTimeField(null=True)


class Activity(models.Model):
    lesson = models.ForeignKey(Lesson, related_name="activities", on_delete=models.CASCADE)
    kind = models.CharField(max_length=10)
    question = models.CharField(max_length=500)
    options = models.JSONField(default=list)
    correct = models.IntegerField(null=True)
    deadline = models.DateTimeField()
    closed = models.BooleanField(default=False)
    shared = models.BooleanField(default=False)


class Answer(models.Model):
    activity = models.ForeignKey(Activity, related_name="answers", on_delete=models.CASCADE)
    member = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE)
    value = models.TextField(max_length=4000)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("activity", "member"), name="live_answer_once")]


class Assignment(models.Model):
    lesson = models.ForeignKey(Lesson, related_name="assignments", on_delete=models.CASCADE)
    recipient = models.ForeignKey(RoleAssignment, on_delete=models.CASCADE)
    task = models.OneToOneField("operations.Task", on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("lesson", "recipient"), name="live_assign_once")]
