-- PharmaCare v26 -> v27 database upgrade (PostgreSQL / Neon)
-- Take a Neon branch or backup first. Run once, as one script, BEFORE deploying the v27 code.
-- Requires v26_upgrade.sql to have been run. If any line fails, nothing changes.
BEGIN;

-- ==== medicine.0006_v27_strength
ALTER TABLE "medicine_medicine" ADD COLUMN "strength" varchar(200) DEFAULT '' NOT NULL;
UPDATE medicine_medicine SET strength = (
    SELECT c.strength FROM catalogue_catalogueproduct c
    WHERE c.id = medicine_medicine.catalogue_product_id
) WHERE catalogue_product_id IN (
    SELECT id FROM catalogue_catalogueproduct
    WHERE strength NOT LIKE '%,%' AND strength NOT LIKE '%;%'
);
INSERT INTO django_migrations (app, name, applied) VALUES ('medicine', '0006_v27_strength', now());

COMMIT;
