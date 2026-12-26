"""Catalogue forms."""
from django import forms
from django.utils.translation import gettext_lazy as _

from .models import CatalogueCategory, CatalogueProduct


class CatalogueCategoryForm(forms.ModelForm):
    class Meta:
        model = CatalogueCategory
        fields = ["name", "description", "sort_order"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")
        self.fields["sort_order"].help_text = _("Lower numbers are listed first.")

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if CatalogueCategory.objects.filter(name__iexact=name).exclude(pk=self.instance.pk):
            raise forms.ValidationError(_("This category already exists."))
        return name


class CatalogueProductForm(forms.ModelForm):
    """Adds or corrects a catalogue entry."""

    class Meta:
        model = CatalogueProduct
        fields = [
            "generic_name", "brand_name", "strength", "dosage_form", "route",
            "atc_code", "category", "schedule", "product_type", "default_unit",
            "pack_size", "manufacturer", "country_of_origin",
            "efda_registration_number", "barcode", "is_essential",
            "requires_cold_chain", "notes", "is_active",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from apps.medicine.models import ProductType, Unit

        # Free text on the model; a typo here would break Add Medicine.
        for name, choices in (("product_type", ProductType.choices),
                              ("default_unit", Unit.choices)):
            self.fields[name] = forms.ChoiceField(
                choices=choices, label=self.fields[name].label,
                initial=self.fields[name].initial)
        self.fields["category"].required = True
        for name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.setdefault("class", "form-check-input")
            elif isinstance(field.widget, forms.Select):
                field.widget.attrs.setdefault("class", "form-select")
            else:
                field.widget.attrs.setdefault("class", "form-control")
        self.fields["efda_registration_number"].help_text = _(
            "Only fill this in from the EFDA register. Leave blank if you do not "
            "have the number — a wrong registration number is worse than none."
        )
