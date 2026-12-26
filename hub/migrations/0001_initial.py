from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="DailyClockIn",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("date", models.DateField()),
                ("clocked_in_at", models.DateTimeField()),
                ("status", models.CharField(blank=True, max_length=20)),
                (
                    "source",
                    models.CharField(
                        choices=[("web", "Web")], default="web", max_length=20
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="hub_clock_ins",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ["-date", "-clocked_in_at"]},
        ),
        migrations.AddConstraint(
            model_name="dailyclockin",
            constraint=models.UniqueConstraint(
                fields=("user", "date"),
                name="unique_hub_clock_in_per_user_day",
            ),
        ),
        migrations.AddIndex(
            model_name="dailyclockin",
            index=models.Index(
                fields=["date", "user"],
                name="hub_clock_date_user_idx",
            ),
        ),
    ]
