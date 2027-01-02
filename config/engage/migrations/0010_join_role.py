# Brain Break: the role a member asks to join with (a new column with a database default, so the old code keeps working
# beside it), and "Daily Brain Break" as an email kind (a change to the list of choices only: no database change).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('engage', '0009_projects_together'),
    ]

    operations = [
        migrations.AddField(
            model_name='joinrequest',
            name='role',
            field=models.CharField(blank=True, db_default='', default='', max_length=80, verbose_name="The role they'd like"),
        ),
        migrations.AlterField(
            model_name='email',
            name='kind',
            field=models.CharField(choices=[('weekly', 'Weekly summary'), ('quiet', 'While you were away'), ('setup', 'Finish setting up your account'), ('replies', 'Replies to your posts'), ('news', "What's new on DigiNorth"), ('alert', 'Something for you (a reply or a change)'), ('personal', 'A personal note from the team'), ('brainbreak', 'Daily Brain Break')], max_length=12),
        ),
        migrations.AlterField(
            model_name='unsubscribe',
            name='kind',
            field=models.CharField(choices=[('weekly', 'Weekly summary'), ('quiet', 'While you were away'), ('setup', 'Finish setting up your account'), ('replies', 'Replies to your posts'), ('news', "What's new on DigiNorth"), ('alert', 'Something for you (a reply or a change)'), ('personal', 'A personal note from the team'), ('brainbreak', 'Daily Brain Break')], max_length=12),
        ),
    ]
