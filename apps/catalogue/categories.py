"""
Keeps each pharmacy's categories in step with the standard list.

`CatalogueCategory` is the shared list platform staff manage. Stock, reports
and stocktakes point at `medicine.Category`, which belongs to one pharmacy, so
a pharmacy gets its own row the first time it uses a standard category. The
two are matched by name; nothing else may rename them.
"""
from django.db import transaction

from apps.organizations.models import get_current_organization

from .models import CatalogueCategory


def pharmacy_category(standard, organization=None):
    """This pharmacy's row for a standard category, created on first use."""
    from apps.medicine.models import Category

    organization = organization or get_current_organization()
    rows = Category.objects.all() if organization is None else (
        Category.all_objects.filter(organization=organization))
    return rows.filter(name__iexact=standard.name).first() or Category.objects.create(
        name=standard.name, description=standard.description, organization=organization)


def standard_for(category):
    """The standard category a pharmacy's row matches, or None if it is one
    the pharmacy made up before the list was standardised."""
    return CatalogueCategory.objects.filter(name__iexact=category.name).first()


@transaction.atomic
def merge_category(source, target):
    """Moves everything filed under `source` to `target`, then removes it."""
    from apps.inventory.stocktake import StockTake
    from apps.medicine.models import Medicine

    if source.pk == target.pk:
        return 0
    moved = Medicine.all_objects.filter(category=source).update(category=target)
    StockTake._base_manager.filter(category=source).update(category=target)
    source.delete()
    return moved


@transaction.atomic
def rename_everywhere(old_name, new_name):
    """Applies a renamed standard category to every pharmacy using it."""
    from apps.medicine.models import Category

    for row in Category.all_objects.filter(name__iexact=old_name):
        clash = Category.all_objects.filter(
            organization=row.organization, name__iexact=new_name).exclude(pk=row.pk).first()
        if clash:
            merge_category(row, clash)
        else:
            row.name = new_name
            row.save(update_fields=["name", "updated_at"])


@transaction.atomic
def refresh_medicines(product, old_strength):
    """Applies an edited catalogue entry to every medicine linked to it."""
    from apps.medicine.models import Medicine

    for medicine in Medicine.all_objects.filter(catalogue_product=product):
        if medicine.strength == old_strength and not product.has_several_strengths:
            medicine.strength = product.strength
        medicine.catalogue_product = product
        medicine.apply_catalogue_identity()
        if product.category:
            medicine.category = pharmacy_category(product.category, medicine.organization)
        medicine.save()
