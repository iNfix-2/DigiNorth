from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("operations", "0011_notice_body_notice_link")]

    operations = [
        migrations.AlterField(
            model_name="notificationpreference",
            name="category",
            field=models.CharField(
                choices=[
                    ("work", "Work"), ("meetings", "Meetings"), ("programs", "Programs"),
                    ("innovation", "Innovation"), ("community", "Community"), ("people", "People"),
                    ("reminders", "Reminders"),
                ],
                max_length=20,
            ),
        ),
    ]
