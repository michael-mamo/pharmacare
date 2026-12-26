from django.db import migrations


class Migration(migrations.Migration):
    """Staff already marked inactive could still log in. Lock them out."""

    dependencies = [
        ("accounts", "0003_user_organization_alter_user_role"),
    ]

    operations = [
        migrations.RunSQL(
            "UPDATE accounts_user SET is_active = FALSE WHERE is_active_employee = FALSE",
            migrations.RunSQL.noop,
        ),
    ]
