from django.db import migrations


class Migration(migrations.Migration):
    """Attributes existing entries to a pharmacy through the person who made them."""

    dependencies = [
        ("audit", "0002_v26_tenancy_and_expiry"),
        ("accounts", "0003_user_organization_alter_user_role"),
    ]

    operations = [
        migrations.RunSQL(
            "UPDATE audit_auditlog SET organization_id = (SELECT u.organization_id "
            "FROM accounts_user u WHERE u.id = audit_auditlog.user_id) "
            "WHERE organization_id IS NULL AND user_id IS NOT NULL",
            migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            "UPDATE audit_auditlog SET organization_id = (SELECT u.organization_id "
            "FROM accounts_user u WHERE u.username = audit_auditlog.username) "
            "WHERE organization_id IS NULL AND username <> ''",
            migrations.RunSQL.noop,
        ),
    ]
