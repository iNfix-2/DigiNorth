from django.db import migrations

REQUIREMENTS = (
    ("account", "Create account", "Your DigiNorth account has been created."),
    ("personal", "Complete your profile", "Add your name and location."),
    ("interest", "Set program interest", "Tell us which programs or activities interest you."),
    ("education", "Complete your education details", "Add or confirm your education information."),
)


def populate(apps, schema_editor):
    alias = schema_editor.connection.alias
    requirement = apps.get_model("people", "Requirement").objects.using(alias)
    membership = apps.get_model("people", "Membership").objects.using(alias)
    assignments = apps.get_model("accounts", "RoleAssignment").objects.using(alias)
    for scope in ("ecosystem", "academy"):
        for position, (source, title, description) in enumerate(REQUIREMENTS):
            requirement.get_or_create(
                scope=scope, source=source,
                defaults={"title": title, "description": description, "position": position,
                          "required": source != "education" or scope == "academy"},
            )
    for assignment in assignments.filter(active=True, role="member").iterator():
        membership.get_or_create(identity_id=assignment.identity_id, scope=assignment.scope)


class Migration(migrations.Migration):
    dependencies = [("people", "0001_initial")]
    operations = [migrations.RunPython(populate, migrations.RunPython.noop)]

