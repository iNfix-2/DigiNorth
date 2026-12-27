from django.conf import settings
from django.db import models


class DailyClockIn(models.Model):
    """One deliberate Member Hub check-in per authenticated user and local day."""

    SOURCE_CHOICES = (("web", "Web"),)

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="hub_clock_ins",
    )
    date = models.DateField()
    clocked_in_at = models.DateTimeField()
    status = models.CharField(max_length=20, blank=True)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default="web")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-clocked_in_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "date"],
                name="unique_hub_clock_in_per_user_day",
            )
        ]
        indexes = [
            models.Index(
                fields=["date", "user"],
                name="hub_clock_date_user_idx",
            )
        ]

    def __str__(self):
        return f"{self.user} — {self.date} @ {self.clocked_in_at:%H:%M}"
