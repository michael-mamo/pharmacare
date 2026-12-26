-- PharmaCare v25 -> v26 database upgrade (PostgreSQL / Neon)
-- Take a Neon branch or backup first. Run once, as one script, BEFORE deploying the v26 code.
-- Everything is in one transaction: if any line fails, nothing changes.
BEGIN;

-- ==== purchases.0005_v26_tenancy_and_expiry
--
-- Add field batch_number to purchaseitem
--
ALTER TABLE "purchases_purchaseitem" ADD COLUMN "batch_number" varchar(60) DEFAULT '' NOT NULL;
--
-- Add field expiry_date to purchaseitem
--
ALTER TABLE "purchases_purchaseitem" ADD COLUMN "expiry_date" date NULL;
INSERT INTO django_migrations (app, name, applied) VALUES ('purchases', '0005_v26_tenancy_and_expiry', now());

-- ==== audit.0002_v26_tenancy_and_expiry
--
-- Add field organization to auditlog
--
ALTER TABLE "audit_auditlog" ADD COLUMN "organization_id" bigint NULL;
CREATE INDEX "audit_auditlog_organization_id_991bcef6" ON "audit_auditlog" ("organization_id");
INSERT INTO django_migrations (app, name, applied) VALUES ('audit', '0002_v26_tenancy_and_expiry', now());

-- ==== audit.0003_v26_backfill_organization
--
-- Raw SQL operation
--
UPDATE audit_auditlog SET organization_id = (SELECT u.organization_id FROM accounts_user u WHERE u.id = audit_auditlog.user_id) WHERE organization_id IS NULL AND user_id IS NOT NULL;
--
-- Raw SQL operation
--
UPDATE audit_auditlog SET organization_id = (SELECT u.organization_id FROM accounts_user u WHERE u.username = audit_auditlog.username) WHERE organization_id IS NULL AND username <> '';
INSERT INTO django_migrations (app, name, applied) VALUES ('audit', '0003_v26_backfill_organization', now());

-- ==== branches.0004_v26_tenancy_and_expiry
--
-- Alter field name on branch
--
ALTER TABLE "branches_branch" DROP CONSTRAINT "branches_branch_name_key";
DROP INDEX IF EXISTS "branches_branch_name_2cf4114b_like";
--
-- Create constraint unique_branch_name_per_organization on model branch
--
ALTER TABLE "branches_branch" ADD CONSTRAINT "unique_branch_name_per_organization" UNIQUE ("organization_id", "name");
INSERT INTO django_migrations (app, name, applied) VALUES ('branches', '0004_v26_tenancy_and_expiry', now());

-- ==== customers.0004_v26_tenancy_and_expiry
--
-- Alter field phone on customer
--
ALTER TABLE "customers_customer" DROP CONSTRAINT "customers_customer_phone_01182399_uniq";
CREATE INDEX "customers_customer_phone_01182399" ON "customers_customer" ("phone");
--
-- Create constraint unique_customer_phone_per_organization on model customer
--
ALTER TABLE "customers_customer" ADD CONSTRAINT "unique_customer_phone_per_organization" UNIQUE ("organization_id", "phone");
INSERT INTO django_migrations (app, name, applied) VALUES ('customers', '0004_v26_tenancy_and_expiry', now());

-- ==== medicine.0005_v26_tenancy_and_expiry
--
-- Alter field name on category
--
ALTER TABLE "medicine_category" DROP CONSTRAINT "medicine_category_name_key";
DROP INDEX IF EXISTS "medicine_category_name_031356a3_like";
--
-- Alter field barcode on medicine
--
ALTER TABLE "medicine_medicine" DROP CONSTRAINT "medicine_medicine_barcode_key";
DROP INDEX IF EXISTS "medicine_medicine_barcode_b3bcd356_like";
--
-- Create constraint unique_category_per_organization on model category
--
ALTER TABLE "medicine_category" ADD CONSTRAINT "unique_category_per_organization" UNIQUE ("organization_id", "name");
--
-- Create constraint unique_barcode_per_organization on model medicine
--
ALTER TABLE "medicine_medicine" ADD CONSTRAINT "unique_barcode_per_organization" UNIQUE ("organization_id", "barcode");
INSERT INTO django_migrations (app, name, applied) VALUES ('medicine', '0005_v26_tenancy_and_expiry', now());

-- ==== notifications.0003_v26_tenancy_and_expiry
--
-- Add field organization to notification
--
ALTER TABLE "notifications_notification" ADD COLUMN "organization_id" bigint NULL CONSTRAINT "notifications_notifi_organization_id_696639cb_fk_organizat" REFERENCES "organizations_organization"("id") DEFERRABLE INITIALLY DEFERRED; SET CONSTRAINTS "notifications_notifi_organization_id_696639cb_fk_organizat" IMMEDIATE;
CREATE INDEX "notifications_notification_organization_id_696639cb" ON "notifications_notification" ("organization_id");
INSERT INTO django_migrations (app, name, applied) VALUES ('notifications', '0003_v26_tenancy_and_expiry', now());

-- ==== notifications.0004_v26_backfill_organization
--
-- Raw SQL operation
--
UPDATE notifications_notification SET organization_id = (SELECT b.organization_id FROM branches_branch b WHERE b.id = notifications_notification.branch_id) WHERE organization_id IS NULL AND branch_id IS NOT NULL;
--
-- Raw SQL operation
--
DELETE FROM notifications_notificationread WHERE notification_id IN (SELECT id FROM notifications_notification WHERE organization_id IS NULL);
--
-- Raw SQL operation
--
DELETE FROM notifications_notification WHERE organization_id IS NULL;
INSERT INTO django_migrations (app, name, applied) VALUES ('notifications', '0004_v26_backfill_organization', now());

-- ==== accounts.0004_v26_lock_out_inactive_staff
--
-- Raw SQL operation
--
UPDATE accounts_user SET is_active = FALSE WHERE is_active_employee = FALSE;
INSERT INTO django_migrations (app, name, applied) VALUES ('accounts', '0004_v26_lock_out_inactive_staff', now());

COMMIT;
