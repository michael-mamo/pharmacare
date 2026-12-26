"""Keeps dropdowns inside one pharmacy."""
from django import forms

from .models import TenantManager


class TenantScopedFormMixin:
    """Re-reads every dropdown's choices for the current pharmacy.

    A ModelForm builds the queryset behind each foreign-key dropdown once,
    when the module is imported. At that moment there is no current pharmacy
    (or, worse, it is whichever one made the first request), so the choices
    were not scoped. Rebuilding them per form instance fixes both the list
    that is shown and what a hand-crafted POST is allowed to submit.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field, forms.ModelChoiceField) and field.queryset is not None:
                manager = field.queryset.model._default_manager
                if isinstance(manager, TenantManager):
                    field.queryset = manager.all()
