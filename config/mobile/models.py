from datetime import timedelta

from django.conf import settings
from django.db import models

from config.accounts.models import RoleAssignment
from config.operations.models import Project


# The app stays signed in while it is used. A browser may be shared, so it keeps the short limit.
APP_SESSION = timedelta(days=30)
WEB_SESSION = timedelta(hours=12)
RENEW_EVERY = timedelta(hours=1)


class DeviceSession(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64, unique=True)
    auth_hash = models.CharField(max_length=128)
    platform = models.CharField(max_length=8)
    expires = models.DateTimeField()
    push_token = models.CharField(max_length=4096, blank=True)
    push_enabled = models.BooleanField(default=False)

    @staticmethod
    def expiry(platform, now):
        return now + (APP_SESSION if platform in ("android", "ios") else WEB_SESSION)

    def renew(self, now):
        """Start the 30 days again because the app was used. Saved at most once an hour."""
        if self.platform not in ("android", "ios"):
            return
        fresh = self.expiry(self.platform, now)
        if fresh - self.expires >= RENEW_EVERY:
            self.expires = fresh
            self.save(update_fields=["expires"])


class Action(models.Model):
    """Receipt and platform attribution only. No request bodies or credentials."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    workspace = models.ForeignKey(RoleAssignment, null=True, on_delete=models.CASCADE)
    key = models.UUIDField()
    kind = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64, blank=True)
    target = models.PositiveBigIntegerField(null=True)
    platform = models.CharField(max_length=8)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "key"], name="mobile_unique_action")
        ]


class Studio(models.Model):
    project = models.OneToOneField(Project, on_delete=models.CASCADE)
    kind = models.CharField(
        max_length=12, choices=[("shuttle", "Practice timetable"), ("report", "Report")]
    )
    brief = models.TextField(max_length=2000)
    reviewer = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)


class Contribution(models.Model):
    studio = models.ForeignKey(Studio, on_delete=models.PROTECT)
    member = models.ForeignKey(RoleAssignment, on_delete=models.PROTECT)
    version = models.PositiveIntegerField(default=0)
    draft = models.JSONField(default=dict)
    reflection = models.TextField(blank=True)
    completed = models.DateTimeField(null=True)
    published_post = models.OneToOneField(
        "engage.Post", null=True, on_delete=models.SET_NULL
    )
    revoked = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["studio", "member"], name="mobile_one_contribution"
            )
        ]


class Revision(models.Model):
    work = models.ForeignKey(
        Contribution, related_name="revisions", on_delete=models.PROTECT
    )
    number = models.PositiveIntegerField()
    snapshot = models.JSONField()
    submitted = models.DateTimeField(auto_now_add=True)
    decision = models.CharField(max_length=10, blank=True)
    reviewer = models.ForeignKey(RoleAssignment, null=True, on_delete=models.PROTECT)
    reviewed = models.DateTimeField(null=True)
    feedback = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["work", "number"], name="mobile_unique_revision"
            )
        ]


class Block(models.Model):
    """One person chose not to see, or hear from, another. It works both ways round until they undo it."""

    blocker = models.ForeignKey("accounts.EmailIdentity", on_delete=models.CASCADE, related_name="+")
    blocked = models.ForeignKey("accounts.EmailIdentity", on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["blocker", "blocked"], name="mobile_block_once")
        ]


class PushReceipt(models.Model):
    notice = models.ForeignKey(
        "operations.Notice", on_delete=models.CASCADE, related_name="mobile_deliveries"
    )
    session = models.ForeignKey(DeviceSession, null=True, on_delete=models.SET_NULL)
    claimed = models.DateTimeField(auto_now_add=True)
    sent = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["notice", "session"], name="mobile_push_once"
            )
        ]
