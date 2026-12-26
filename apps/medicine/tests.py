"""Registering medicines from the catalogue, and the standard category list."""
from datetime import timedelta

from django.urls import reverse

from apps.catalogue.models import CatalogueCategory, CatalogueProduct
from apps.inventory.stocktake import StockTake
from apps.organizations.test_isolation_and_stock import TwoPharmacyCase

from .models import Category, Medicine


class CatalogueCase(TwoPharmacyCase):
    def setUp(self):
        super().setUp()
        self.analgesics = CatalogueCategory.objects.create(name="Analgesics")
        self.care = CatalogueCategory.objects.create(name="Personal Care")
        self.aspirin = CatalogueProduct.objects.create(
            generic_name="Aspirin", strength="300mg", category=self.analgesics, schedule="POM")
        self.ibuprofen = CatalogueProduct.objects.create(
            generic_name="Ibuprofen", strength="200mg, 400mg", category=self.analgesics)

    def payload(self, entry=None, **extra):
        return {"catalogue_product": entry.pk if entry else "", "product_type": "MEDICINE",
                "purchase_price": 1, "selling_price": 2, "tax_percent": 0,
                "discount_percent": 0, "quantity": 5, "reorder_level": 1, "unit": "TABLET",
                "is_active": "on", "expiry_date": self.today + timedelta(days=90), **extra}

    def add(self, entry=None, side=None, **extra):
        return self.as_((side or self.a)["manager"]).post(
            reverse("medicine:medicine_create"), self.payload(entry, **extra))

    def errors(self, response):
        self.assertEqual(response.status_code, 200)
        return response.context["form"].errors


class RegisterMedicineTests(CatalogueCase):
    def test_identity_and_category_come_from_the_catalogue(self):
        response = self.add(self.aspirin, name="My own name", generic_name="Wrong",
                            category=self.care.pk)
        self.assertEqual(response.status_code, 302)
        medicine = Medicine.all_objects.get()
        self.assertEqual((medicine.name, medicine.generic_name, medicine.strength),
                         ("Aspirin 300mg", "Aspirin", "300mg"))
        self.assertEqual(medicine.category.name, "Analgesics")
        self.assertEqual(medicine.category.organization, self.a["org"])
        self.assertTrue(medicine.requires_prescription)

    def test_a_medicine_cannot_be_typed_in(self):
        self.assertIn("catalogue_product",
                      self.errors(self.add(name="PCM", category=self.analgesics.pk)))
        self.assertFalse(Medicine.all_objects.exists())

    def test_other_products_may_be_typed_in(self):
        self.assertEqual(self.add(name="Hand cream", product_type="COSMETIC",
                                  category=self.care.pk).status_code, 302)
        self.assertIn("category", self.errors(self.add(name="X", product_type="COSMETIC")))
        self.assertIn("name", self.errors(
            self.add(product_type="COSMETIC", category=self.care.pk)))

    def test_strength_is_asked_for_and_each_may_be_stocked_once(self):
        self.assertIn("strength", self.errors(self.add(self.ibuprofen)))
        self.assertEqual(self.add(self.ibuprofen, strength="200mg").status_code, 302)
        self.assertEqual(self.add(self.ibuprofen, strength="400mg").status_code, 302)
        self.assertIn("catalogue_product",
                      self.errors(self.add(self.ibuprofen, strength="400 MG")))
        self.assertEqual(self.add(self.ibuprofen, strength="400mg", brand="Brufen").status_code, 302)
        self.assertEqual(set(Medicine.all_objects.values_list("name", flat=True)),
                         {"Ibuprofen 200mg", "Ibuprofen 400mg", "Ibuprofen 400mg (Brufen)"})

    def test_an_entry_stocked_by_one_pharmacy_is_open_to_the_next(self):
        for side in (self.a, self.b):
            self.assertEqual(self.add(self.aspirin, side=side).status_code, 302)
        self.assertEqual(Medicine.all_objects.filter(name="Aspirin 300mg").count(), 2)

    def test_old_typed_in_medicine_stays_editable_until_linked(self):
        old = Medicine.objects.create(
            name="PCM", category=self.a["category"], organization=self.a["org"],
            purchase_price=1, selling_price=2, expiry_date=self.today + timedelta(days=9))
        client, url = self.as_(self.a["manager"]), reverse("medicine:medicine_update", args=[old.pk])
        self.assertContains(client.get(url), "Keep: Alpha Cat")
        self.assertEqual(client.post(url, self.payload(name="PCM", selling_price=3)).status_code, 302)
        old.refresh_from_db()
        self.assertEqual((old.selling_price, old.category), (3, self.a["category"]))
        self.assertEqual(client.post(url, self.payload(self.aspirin, name="PCM")).status_code, 302)
        old.refresh_from_db()
        self.assertEqual((old.name, old.category.name), ("Aspirin 300mg", "Analgesics"))
        self.assertIn("catalogue_product", self.errors(client.post(url, self.payload(name="PCM"))))

    def test_info_endpoint_and_prefilled_form(self):
        client = self.as_(self.a["manager"])
        info = client.get(reverse("medicine:catalogue_info", args=[self.ibuprofen.pk])).json()
        self.assertEqual((info["strengths"], info["category"]), (["200mg", "400mg"], "Analgesics"))
        page = client.get(reverse("medicine:medicine_create"), {"catalogue": self.aspirin.pk})
        self.assertContains(page, f'<option value="{self.aspirin.pk}" selected>')
        self.assertEqual(self.as_(self.a["cashier"]).get(
            reverse("medicine:catalogue_info", args=[self.aspirin.pk])).status_code, 403)

    def test_strength_suggestions_keep_their_units(self):
        for text, expected in {
            "100mg, 200mg (tab); 50mg/ml (inj)": ["100mg (tab)", "200mg (tab)", "50mg/ml (inj)"],
            "125,250mg/5ml (syrup)": ["125mg/5ml (syrup)", "250mg/5ml (syrup)"],
            "250+125,500+125mg": ["250+125mg", "500+125mg"],
            "5%": ["5%"], "": [],
        }.items():
            with self.subTest(text=text):
                self.assertEqual(CatalogueProduct(strength=text).strength_options, expected)


class StandardCategoryTests(CatalogueCase):
    def setUp(self):
        super().setUp()
        for side in (self.a, self.b):
            self.add(self.aspirin, side=side)
        self.admin = self.as_(self.platform)

    def test_rename_reaches_every_pharmacy(self):
        # Beta already has its own category under the new name: they merge.
        clash = Category.objects.create(name="Pain relief", organization=self.b["org"])
        response = self.admin.post(
            reverse("catalogue:category_update", args=[self.analgesics.pk]),
            {"name": "Pain relief", "sort_order": 1})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(set(Medicine.all_objects.values_list("category__name", flat=True)),
                         {"Pain relief"})
        self.assertEqual(Medicine.all_objects.get(organization=self.b["org"]).category, clash)
        self.assertFalse(Category.all_objects.filter(name="Analgesics").exists())

    def test_only_unused_categories_can_be_deleted(self):
        for category, remains in ((self.analgesics, True), (self.care, False)):
            self.admin.post(reverse("catalogue:category_delete", args=[category.pk]))
            self.assertEqual(CatalogueCategory.objects.filter(pk=category.pk).exists(), remains)

    def test_duplicate_name_is_refused(self):
        self.assertIn("name", self.errors(self.admin.post(
            reverse("catalogue:category_create"), {"name": "analgesics", "sort_order": 1})))

    def test_correcting_an_entry_updates_linked_medicines(self):
        entry = self.aspirin
        response = self.admin.post(reverse("catalogue:product_update", args=[entry.pk]), {
            "generic_name": "Acetylsalicylic acid", "strength": "325mg", "dosage_form": "TABLET",
            "route": "ORAL", "category": self.care.pk, "schedule": "POM",
            "product_type": "MEDICINE", "default_unit": "TABLET", "is_active": "on"})
        self.assertEqual(response.status_code, 302)
        for medicine in Medicine.all_objects.all():
            self.assertEqual((medicine.name, medicine.category.name, medicine.category.organization),
                             ("Acetylsalicylic acid 325mg", "Personal Care", medicine.organization))

    def test_pharmacy_moves_its_old_category_to_a_standard_one(self):
        old = self.a["category"]
        Medicine.all_objects.filter(organization=self.a["org"]).update(category=old)
        stocktake = StockTake.objects.create(branch=self.a["branches"][0], category=old)
        client = self.as_(self.a["manager"])
        self.assertContains(client.get(reverse("medicine:category_list")), "Move to standard")
        url = reverse("medicine:category_move", args=[old.pk])
        self.assertEqual(self.as_(self.b["manager"]).get(url).status_code, 404)
        self.assertEqual(self.as_(self.a["cashier"]).get(url).status_code, 403)
        self.assertEqual(client.get(url).status_code, 200)
        self.assertEqual(client.post(url, {"target": self.care.pk}).status_code, 302)
        self.assertFalse(Category.all_objects.filter(pk=old.pk).exists())
        medicine = Medicine.all_objects.get(organization=self.a["org"])
        stocktake.refresh_from_db()
        self.assertEqual((medicine.category.name, stocktake.category),
                         ("Personal Care", medicine.category))

    def test_platform_pages_open(self):
        for name, args in (("category_list", []), ("category_create", []), ("product_list", []),
                           ("product_create", []), ("category_update", [self.care.pk]),
                           ("category_delete", [self.care.pk]),
                           ("product_update", [self.aspirin.pk]),
                           ("product_detail", [self.aspirin.pk])):
            with self.subTest(page=name):
                self.assertEqual(self.admin.get(
                    reverse(f"catalogue:{name}", args=args)).status_code, 200)
