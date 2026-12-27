from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("pages", "0004_remove_joinsubmission_username_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="joinsubmission",
            name="phone",
            field=models.CharField(default="", max_length=20),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="joinsubmission",
            name="state",
            field=models.CharField(default="", max_length=30),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="joinsubmission",
            name="city",
            field=models.CharField(default="", max_length=60),
            preserve_default=False,
        ),
    ]
