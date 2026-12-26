# NOTE: Submit buttons are rendered in the templates, not via a crispy
# Submit() in the Layout. The `{{ form|crispy }}` *filter* renders fields
# only and silently ignores FormHelper.layout — a Submit() placed here
# would never appear on the page. (The `{% crispy form %}` *tag* honours
# the layout, but emits its own <form> element, which would nest inside
# the <form> our templates already provide.) Keep buttons in templates.
from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.catalogue.categories import pharmacy_category, standard_for
from apps.catalogue.models import CatalogueCategory, CatalogueProduct
from apps.organizations.formfields import TenantScopedFormMixin

from .models import Medicine, ProductType


class MoveCategoryForm(forms.Form):
    """Files a pharmacy's old, self-made category under a standard one."""

    target = forms.ModelChoiceField(
        queryset=CatalogueCategory.objects.all(), label=_("Standard category"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )


class MedicineForm(TenantScopedFormMixin, forms.ModelForm):
    # Chosen from the shared standard list; clean() turns the choice into this
    # pharmacy's own Category row.
    category = forms.ModelChoiceField(
        queryset=CatalogueCategory.objects.all(), required=False, label=_("Category"),
    )

    class Meta:
        model = Medicine
        fields = [
            "catalogue_product",
            "product_type",
            "name", "generic_name", "strength", "brand", "category", "supplier",
            "barcode", "batch_number", "manufacturing_date", "expiry_date",
            "purchase_price", "selling_price", "tax_percent", "discount_percent",
            "quantity", "reorder_level", "unit",
            "description", "image", "requires_prescription", "is_active",
        ]
        widgets = {
            "manufacturing_date": forms.DateInput(attrs={"type": "date"}),
            "expiry_date": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        # Cost/purchase price is commercially sensitive — only shown on this
        # form to roles that are allowed to see it at all (Administrator /
        # Store Manager). The view layer already blocks Pharmacist/Cashier
        # from reaching create/edit entirely, but this keeps the form
        # correct even if reused elsewhere.
        user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        if user and not user.can_view_cost_price():
            del self.fields["purchase_price"]

        # Every active entry, including ones already stocked: a pharmacy may
        # hold several strengths or brands of one entry. Medicine.clean()
        # rejects a true duplicate.
        self.fields["catalogue_product"].queryset = CatalogueProduct.objects.filter(
            Q(is_active=True) | Q(pk=self.instance.catalogue_product_id)
        ).order_by("generic_name", "strength")
        self.fields["catalogue_product"].label = _("Medicine (from the catalogue)")
        self.fields["catalogue_product"].help_text = _(
            "Search by generic name. The product name, generic name and category "
            "come from the catalogue."
        )
        self.fields["barcode"].help_text = _(
            "The number under the black bars on the pack. Click here and scan it, "
            "or type it. Leave blank if the pack has none."
        )
        # Supplied by the catalogue when an entry is picked; clean() asks for
        # it otherwise.
        self.fields["name"].required = False

        # model_to_dict put the pharmacy's own category id here, which means
        # nothing in the standard list.
        self.initial.pop("category", None)
        if self.instance.category_id:
            standard = standard_for(self.instance.category)
            if standard:
                self.initial["category"] = standard.pk
            else:
                self.fields["category"].empty_label = _("Keep: %(name)s") % {
                    "name": self.instance.category.name}

        for name, field in self.fields.items():
            if name in ("is_active", "requires_prescription"):
                field.widget.attrs["class"] = "form-check-input"
            elif isinstance(field.widget, (forms.Select, forms.SelectMultiple)):
                field.widget.attrs.setdefault("class", "form-select")
            else:
                field.widget.attrs.setdefault("class", "form-control")

    def clean(self):
        cleaned = super().clean()
        product = cleaned.get("catalogue_product")
        if product:
            self._take_from_catalogue(product, cleaned)
        elif "catalogue_product" not in self.errors:
            cleaned["strength"] = ""
            # A medicine typed in before linking was required may stay as it is.
            was_unlinked = self.instance.pk and not self.instance.is_standardized
            if cleaned.get("product_type") == ProductType.MEDICINE and not was_unlinked:
                self.add_error("catalogue_product", _(
                    "Pick the medicine from the catalogue. If it is not there, ask "
                    "the platform administrator to add it."))
            elif not cleaned.get("name"):
                self.add_error("name", _("Enter the product name."))

        standard = (product.category if product else None) or cleaned.get("category")
        if standard is None and self.instance.category_id:
            cleaned["category"] = self.instance.category
        elif standard is None:
            self.add_error("category", _("Choose a category."))
        elif self.errors:
            cleaned.pop("category", None)  # don't create a row for a rejected form
        else:
            cleaned["category"] = pharmacy_category(standard)
        return cleaned

    def _take_from_catalogue(self, product, cleaned):
        """Name, generic name and brand are filled in by the model."""
        cleaned["product_type"] = product.product_type
        self.errors.pop("product_type", None)
        if product.requires_prescription:
            cleaned["requires_prescription"] = True
        if product.has_several_strengths and not cleaned.get("strength"):
            self.add_error("strength", _(
                "This catalogue entry covers several strengths. Choose the one on the pack."))
