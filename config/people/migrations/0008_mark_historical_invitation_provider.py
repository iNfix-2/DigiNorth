from django.db import migrations


def mark_legacy(apps, schema_editor):
    Invitation = apps.get_model("people", "Invitation")
    Invitation.objects.filter(email_provider="resend", email_status="not_sent").update(email_provider="legacy")


class Migration(migrations.Migration):
    dependencies = [("people", "0007_alter_invitation_email_status")]

    operations = [migrations.RunPython(mark_legacy, migrations.RunPython.noop)]
