"""Regression tests for the six critical gaps fixed in v26.

Each test drives the real pages as a signed-in user, with two pharmacies on
the platform, because every one of these gaps was invisible with only one.
"""
import json
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.audit.models import AuditLog
from apps.branches.models import Branch, BranchStock
from apps.customers.models import Customer
from apps.inventory.batches import StockBatch
from apps.inventory.models import StockMovement, StockTake
from apps.catalogue.models import CatalogueCategory
from apps.medicine.models import Category, Medicine
from apps.notifications.models import Notification
from apps.organizations.models import Organization
from apps.purchases.models import PurchaseInvoice
from apps.sales.models import Sale
from apps.suppliers.models import Supplier

PASSWORD = "Test-Pass#2026"


class TwoPharmacyCase(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.platform = User.objects.create_user(
            "platform", password=PASSWORD, role=Role.SYSTEM_ADMIN,
            is_superuser=True, force_password_change=False)
        self.a = self._pharmacy("Alpha", ["Alpha Main", "Alpha Bole"])
        self.b = self._pharmacy("Beta", ["Beta Main"])

    def _pharmacy(self, name, branches):
        org = Organization.objects.create(legal_name=name)
        data = {"org": org, "branches": [
            Branch.objects.create(name=b, organization=org, is_main=(i == 0))
            for i, b in enumerate(branches)]}
        data["category"] = Category.objects.create(name=f"{name} Cat", organization=org)
        data["supplier"] = Supplier.objects.create(
            name=f"{name} Supplier", phone="0911000000", organization=org)
        for key, role, branch in [("admin", Role.ADMINISTRATOR, None),
                                  ("manager", Role.STORE_MANAGER, 0),
                                  ("pharmacist", Role.PHARMACIST, 0),
                                  ("cashier", Role.CASHIER, 0),
                                  ("manager2", Role.STORE_MANAGER, 1)]:
            if branch is not None and branch >= len(branches):
                continue
            data[key] = User.objects.create_user(
                f"{name.lower()}_{key}", password=PASSWORD, role=role, organization=org,
                branch=None if branch is None else data["branches"][branch],
                force_password_change=False)
        return data

    def as_(self, user):
        client = self.client_class()
        client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
        return client

    def product(self, side, name, quantity=100, **extra):
        payload = {
            # Not MEDICINE: those take their name from the shared catalogue.
            "name": name, "product_type": "COSMETIC",
            "category": CatalogueCategory.objects.get_or_create(name="General")[0].pk,
            "purchase_price": 10, "selling_price": 20, "tax_percent": 0,
            "discount_percent": 0, "quantity": quantity, "reorder_level": 10,
            "unit": "TABLET", "is_active": "on",
            "expiry_date": self.today + timedelta(days=300), **extra}
        payload = {k: v for k, v in payload.items() if v is not None}
        response = self.as_(side["manager"]).post(reverse("medicine:medicine_create"), payload)
        self.assertEqual(response.status_code, 302, getattr(response, "context", None)
                         and response.context["form"].errors)
        return Medicine.all_objects.get(name=name, organization=side["org"])

    def sell(self, user, medicine, quantity=1):
        return self.as_(user).post(
            reverse("sales:pos_checkout"),
            json.dumps({"cart": [{"medicine_id": medicine.pk, "quantity": quantity}],
                        "payment_method": "CASH", "amount_paid": "9999"}),
            content_type="application/json")

    def buy(self, side, medicine, quantity=50, user="manager", **line):
        data = {"supplier": side["supplier"].pk, "purchase_date": self.today,
                "items-TOTAL_FORMS": 1, "items-INITIAL_FORMS": 0,
                "items-MIN_NUM_FORMS": 1, "items-MAX_NUM_FORMS": 1000,
                "items-0-medicine": medicine.pk, "items-0-quantity": quantity,
                "items-0-purchase_price": 12, "items-0-discount_percent": 0,
                "items-0-vat_percent": 0}
        data.update({f"items-0-{k}": v for k, v in line.items()})
        return self.as_(side[user]).post(reverse("purchases:purchase_create"), data)

    def stock(self, medicine, branch):
        row = BranchStock.objects.filter(medicine=medicine, branch=branch).first()
        return row.quantity if row else 0

    def move(self, user, medicine, kind, quantity, **extra):
        return self.as_(user).post(reverse("inventory:movement_create"), {
            "medicine": medicine.pk, "movement_type": kind, "quantity": quantity, **extra})


class PharmacyIsolationTests(TwoPharmacyCase):
    """Gap 1: one pharmacy could see and change another's data."""

    def setUp(self):
        super().setUp()
        self.secret = self.product(self.a, "ALPHA-SECRET", quantity=5)
        self.expired = self.product(self.a, "ALPHA-EXPIRED",
                                    expiry_date=self.today - timedelta(days=3))
        self.product(self.b, "BETA-ITEM")
        self.sell(self.a["cashier"], self.secret)
        self.move(self.a["manager"], self.secret, "OUT", 1)
        self.as_(self.a["manager"]).post(reverse("notifications:refresh"))

    def test_no_page_shows_another_pharmacys_data(self):
        pages = [reverse(n) for n in (
            "inventory:overview", "inventory:batch_list", "inventory:movement_list",
            "inventory:ledger", "inventory:aging", "inventory:reorder_plan",
            "inventory:low_stock_report", "inventory:expired_report", "branches:stock",
            "branches:compare", "notifications:list", "audit:list", "sales:sale_list",
            "medicine:medicine_list", "purchases:purchase_list", "purchases:purchase_create",
            "inventory:movement_create", "medicine:medicine_create", "branches:branch_create",
            "accounts:staff_create", "dashboard:home")]
        pages += [reverse("reports:detail", args=[s]) + "?branch=all" for s in (
            "sales", "sales-summary", "profit", "inventory", "low-stock", "expiry",
            "suppliers", "customers", "purchases")]
        pages.append(reverse("notifications:list") + "?show=all")
        client = self.as_(self.b["admin"])
        for page in pages:
            with self.subTest(page=page):
                response = client.get(page)
                self.assertEqual(response.status_code, 200)
                html = response.content.decode().lower()
                self.assertNotIn("alpha", html)

    def test_own_data_is_still_visible(self):
        client = self.as_(self.a["admin"])
        for name in ("inventory:batch_list", "inventory:movement_list", "audit:list",
                     "notifications:list", "purchases:purchase_create"):
            with self.subTest(page=name):
                self.assertIn("ALPHA-SECRET", client.get(reverse(name)).content.decode())

    def test_dropdowns_reject_another_pharmacys_records(self):
        self.buy(self.b, self.secret, expiry_date=self.today + timedelta(days=90))
        self.assertFalse(PurchaseInvoice.all_objects.filter(organization=self.b["org"]).exists())

    def test_another_pharmacys_stocktake_is_unreachable(self):
        self.as_(self.a["manager"]).post(reverse("inventory:stocktake_start"), {})
        stocktake = StockTake.objects.get()
        client = self.as_(self.b["manager"])
        self.assertEqual(client.get(
            reverse("inventory:stocktake_detail", args=[stocktake.pk])).status_code, 404)
        for action in ("save", "post", "cancel"):
            self.assertEqual(client.post(reverse(
                f"inventory:stocktake_{action}", args=[stocktake.pk])).status_code, 404)
        stocktake.refresh_from_db()
        self.assertEqual(stocktake.status, "DRAFT")

    def test_refreshing_alerts_leaves_other_pharmacies_alone(self):
        alert = Notification.all_objects.get(dedupe_key=f"expired:{self.expired.pk}")
        self.as_(self.b["manager"]).post(reverse("notifications:refresh"))
        alert.refresh_from_db()
        self.assertTrue(alert.is_active)

    def test_failed_login_is_logged_to_the_right_pharmacy(self):
        self.client.post(reverse("accounts:login"),
                         {"username": "alpha_cashier", "password": "wrong"})
        entry = AuditLog.objects.get(action="LOGIN_FAILED")
        self.assertEqual(entry.organization_id, self.a["org"].pk)

    def test_platform_staff_see_the_whole_audit_log(self):
        html = self.as_(self.platform).get(reverse("audit:list")).content.decode()
        self.assertIn("ALPHA-SECRET", html)

    def test_pharmacy_administrator_cannot_download_the_database(self):
        self.assertEqual(self.as_(self.a["admin"]).post(
            reverse("settings_app:backup")).status_code, 403)


class SharedNamesTests(TwoPharmacyCase):
    """Gap 5: two pharmacies using the same name, barcode or phone crashed."""

    def test_two_pharmacies_may_share_details_but_one_may_not_repeat(self):
        for side in (self.a, self.b):
            manager, admin = self.as_(side["manager"]), self.as_(side["admin"])
            cases = [
                (admin, "branches:branch_create", {"name": "Piassa", "is_active": "on"}),
                (manager, "customers:customer_create",
                 {"name": "Abebe", "phone": "0911223344", "loyalty_points": 0}),
                (manager, "medicine:medicine_create", {
                    "name": "Amoxicillin", "barcode": "6001234567890",
                    "product_type": "COSMETIC",
                    "category": CatalogueCategory.objects.get_or_create(name="General")[0].pk,
                    "purchase_price": 1, "selling_price": 2, "tax_percent": 0,
                    "discount_percent": 0, "quantity": 1, "reorder_level": 1,
                    "unit": "TABLET", "expiry_date": self.today + timedelta(days=99)}),
            ]
            for client, url, data in cases:
                with self.subTest(pharmacy=side["org"], url=url):
                    self.assertEqual(client.post(reverse(url), data).status_code, 302)
                    again = client.post(reverse(url), data)
                    self.assertEqual(again.status_code, 200)
                    self.assertTrue(again.context["form"].errors)
        self.assertEqual(Customer.all_objects.filter(phone="0911223344").count(), 2)

    def test_products_without_a_barcode_do_not_clash(self):
        self.product(self.a, "One")
        self.product(self.a, "Two")

    def test_each_pharmacy_keeps_its_own_main_branch(self):
        self.assertTrue(Branch.all_objects.get(name="Alpha Main").is_main)
        self.assertTrue(Branch.all_objects.get(name="Beta Main").is_main)


class ExpiryTests(TwoPharmacyCase):
    """Gaps 2 and 3: undated items unsellable; deliveries took the old date."""

    def lookup(self, name):
        return self.as_(self.a["cashier"]).get(
            reverse("sales:medicine_lookup"), {"q": name}).json()["results"][0]

    def test_item_without_expiry_date_can_be_sold_and_bought(self):
        brace = self.product(self.a, "Knee Brace", quantity=5, product_type="DEVICE",
                             expiry_date=None)
        self.assertFalse(self.lookup("Knee Brace")["is_expired"])
        self.assertEqual(self.sell(self.a["cashier"], brace).status_code, 200)
        self.assertEqual(self.buy(self.a, brace, 5).status_code, 302)
        self.assertEqual(self.sell(self.a["cashier"], brace, 9).status_code, 200)

    def test_fresh_delivery_is_sold_while_the_expired_batch_is_not(self):
        syrup = self.product(self.a, "Syrup", quantity=10,
                             expiry_date=self.today - timedelta(days=5), batch_number="OLD")
        self.assertEqual(self.sell(self.a["cashier"], syrup).status_code, 400)
        fresh = self.today + timedelta(days=200)
        self.assertEqual(
            self.buy(self.a, syrup, 50, expiry_date=fresh, batch_number="NEW").status_code, 302)
        batch = StockBatch.objects.get(medicine=syrup, batch_number="NEW")
        self.assertEqual(batch.expiry_date, fresh)
        row = self.lookup("Syrup")
        self.assertEqual((row["quantity_available"], row["is_expired"]), (50, False))
        self.assertEqual(self.sell(self.a["cashier"], syrup, 50).status_code, 200)
        self.assertEqual(self.sell(self.a["cashier"], syrup, 1).status_code, 400)
        self.assertEqual(StockBatch.objects.get(
            medicine=syrup, batch_number="OLD").quantity_remaining, 10)

    def test_product_date_moves_on_once_the_expired_batch_is_written_off(self):
        syrup = self.product(self.a, "Syrup", quantity=10,
                             expiry_date=self.today - timedelta(days=5))
        fresh = self.today + timedelta(days=200)
        self.buy(self.a, syrup, 50, expiry_date=fresh)
        syrup.refresh_from_db()
        self.assertTrue(syrup.is_expired)
        self.assertEqual(self.move(self.a["manager"], syrup, "OUT", 10).status_code, 302)
        syrup.refresh_from_db()
        self.assertEqual(syrup.expiry_date, fresh)

    def test_delivery_needs_a_valid_expiry_date(self):
        pills = self.product(self.a, "Pills")
        for line in ({}, {"expiry_date": self.today - timedelta(days=1)}):
            with self.subTest(line=line):
                response = self.buy(self.a, pills, **line)
                self.assertEqual(response.status_code, 200)
                self.assertIn("expiry_date", response.context["formset"].errors[0])
        self.assertFalse(PurchaseInvoice.all_objects.exists())

    def test_later_delivery_does_not_change_the_date_of_untracked_stock(self):
        """Opening stock has no batch until it is first touched. It must be
        given its own date before a delivery changes the product's."""
        pills = self.product(self.a, "Pills", quantity=10,
                             expiry_date=self.today - timedelta(days=1))
        bole = self.a["branches"][1]
        BranchStock.objects.create(branch=bole, medicine=pills, quantity=7)
        self.buy(self.a, pills, expiry_date=self.today + timedelta(days=100))
        self.assertEqual(StockBatch.objects.get(branch=bole, medicine=pills).expiry_date,
                         self.today - timedelta(days=1))

    def test_stock_in_carries_its_own_expiry_date(self):
        pills = self.product(self.a, "Pills", quantity=0,
                             expiry_date=self.today - timedelta(days=1))
        self.assertEqual(self.move(self.a["manager"], pills, "IN", 5).status_code, 200)
        self.assertEqual(self.move(self.a["manager"], pills, "IN", 5,
                                   expiry_date=self.today + timedelta(days=50)).status_code, 302)
        self.assertEqual(self.sell(self.a["cashier"], pills, 5).status_code, 200)

    def test_voided_sale_still_returns_stock(self):
        pills = self.product(self.a, "Pills", quantity=10)
        self.sell(self.a["cashier"], pills, 4)
        self.as_(self.a["admin"]).post(
            reverse("sales:sale_void", args=[Sale.all_objects.get().pk]), {"reason": "test"})
        self.assertEqual(self.stock(pills, self.a["branches"][0]), 10)


class BranchMovementTests(TwoPharmacyCase):
    """Gap 4: every manual movement hit the main branch."""

    def test_movement_affects_the_branch_the_manager_works_in(self):
        pills = self.product(self.a, "Pills", quantity=50)
        main, bole = self.a["branches"]
        self.as_(self.a["manager"]).post(reverse("branches:transfer"), {
            "medicine": pills.pk, "destination_branch": bole.pk, "quantity": 20})
        self.assertEqual(self.move(self.a["manager2"], pills, "OUT", 5).status_code, 302)
        self.assertEqual((self.stock(pills, main), self.stock(pills, bole)), (30, 15))
        self.assertEqual(StockMovement.objects.latest("pk").branch, bole)


class StaffLockoutTests(TwoPharmacyCase):
    """Gap 6: deactivated staff could still log in."""

    def update(self, user, active):
        data = {"username": user.username, "first_name": "x", "last_name": "y",
                "email": "x@example.com", "role": user.role, "branch": user.branch_id or ""}
        if active:
            data["is_active_employee"] = "on"
        return self.as_(self.a["admin"]).post(
            reverse("accounts:staff_update", args=[user.pk]), data)

    def test_deactivation_ends_the_session_and_blocks_login(self):
        cashier = self.a["cashier"]
        session = self.as_(cashier)
        self.assertEqual(session.get(reverse("sales:pos")).status_code, 200)
        self.assertEqual(self.update(cashier, active=False).status_code, 302)
        self.assertNotEqual(session.get(reverse("sales:pos")).status_code, 200)
        credentials = {"username": cashier.username, "password": PASSWORD}
        self.assertEqual(self.client.post(reverse("accounts:login"), credentials).status_code, 200)
        self.update(cashier, active=True)
        self.assertEqual(self.client.post(reverse("accounts:login"), credentials).status_code, 302)

    def test_administrator_cannot_deactivate_themselves(self):
        self.assertEqual(self.update(self.a["admin"], active=False).status_code, 200)
        self.a["admin"].refresh_from_db()
        self.assertTrue(self.a["admin"].is_active)
