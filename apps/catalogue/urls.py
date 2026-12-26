from django.urls import path

from . import views

app_name = "catalogue"

urlpatterns = [
    path("", views.CatalogueListView.as_view(), name="product_list"),
    path("_seed/", views.SeedCatalogueTriggerView.as_view(), name="seed_trigger"),
    path("add/", views.CatalogueProductCreateView.as_view(), name="product_create"),
    path("<int:pk>/", views.CatalogueDetailView.as_view(), name="product_detail"),
    path("<int:pk>/edit/", views.CatalogueProductUpdateView.as_view(), name="product_update"),
    path("categories/", views.CategoryListView.as_view(), name="category_list"),
    path("categories/add/", views.CategoryCreateView.as_view(), name="category_create"),
    path("categories/<int:pk>/edit/", views.CategoryUpdateView.as_view(), name="category_update"),
    path("categories/<int:pk>/delete/", views.CategoryDeleteView.as_view(), name="category_delete"),
]
