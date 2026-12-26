from django.db import migrations


class Migration(migrations.Migration):
    """Attributes alerts to a pharmacy. Alerts with no branch cannot be attributed, so they are removed; they are recreated on the next refresh."""

    dependencies = [
        ("notifications", "0003_v26_tenancy_and_expiry"),
        ("branches", "0003_branch_organization"),
    ]

    operations = [
        migrations.RunSQL(
            "UPDATE notifications_notification SET organization_id = (SELECT b.organization_id "
            "FROM branches_branch b WHERE b.id = notifications_notification.branch_id) "
            "WHERE organization_id IS NULL AND branch_id IS NOT NULL",
            migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            "DELETE FROM notifications_notificationread WHERE notification_id IN "
            "(SELECT id FROM notifications_notification WHERE organization_id IS NULL)",
            migrations.RunSQL.noop,
        ),
        migrations.RunSQL(
            "DELETE FROM notifications_notification WHERE organization_id IS NULL",
            migrations.RunSQL.noop,
        ),
    ]
