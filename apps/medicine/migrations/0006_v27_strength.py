from django.db import migrations, models

#: Linked medicines take the entry's strength, except where the entry lists
#: several: only the pharmacy knows which one it stocks, so the form asks.
BACKFILL = """
UPDATE medicine_medicine SET strength = (
    SELECT c.strength FROM catalogue_catalogueproduct c
    WHERE c.id = medicine_medicine.catalogue_product_id
) WHERE catalogue_product_id IN (
    SELECT id FROM catalogue_catalogueproduct
    WHERE strength NOT LIKE '%,%' AND strength NOT LIKE '%;%'
);
"""


class Migration(migrations.Migration):

    dependencies = [
        ("medicine", "0005_v26_tenancy_and_expiry"),
        ("catalogue", "0002_alter_catalogueproduct_strength"),
    ]

    operations = [
        migrations.AddField(
            model_name="medicine",
            name="strength",
            field=models.CharField(
                blank=True, max_length=200, verbose_name="Strength", default="",
                help_text="The strength printed on the pack, e.g. 500mg.",
            ),
            preserve_default=False,
        ),
        migrations.RunSQL(BACKFILL, migrations.RunSQL.noop),
    ]
