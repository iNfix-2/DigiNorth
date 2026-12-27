from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("operations", "0010_alter_task_deliverable_alter_task_due_and_more")]

    operations = [
        migrations.AddField(
            model_name="notice",
            name="body",
            field=models.TextField(blank=True, max_length=2000),
        ),
        migrations.AddField(
            model_name="notice",
            name="link",
            field=models.CharField(blank=True, max_length=500),
        ),
    ]
