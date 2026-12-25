import uuid

from django.db import migrations, models


def populate_references(apps, schema_editor):
    Invitation = apps.get_model("people", "Invitation")
    for item in Invitation.objects.filter(reference__isnull=True).iterator():
        item.reference = uuid.uuid4()
        item.save(update_fields=("reference",))


class Migration(migrations.Migration):
    dependencies = [("people", "0005_remove_invitation_people_unique_invitation_and_more")]

    operations = [
        migrations.RunPython(populate_references, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="invitation", name="reference",
            field=models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
        ),
    ]
