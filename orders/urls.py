
from django.urls import path
from . import views
from .views import order_delete_view
from .views import print_order_list_view
app_name = "orders"

urlpatterns = [
    path("", views.home, name="home"),
    path("login/", views.login_view, name="login"),

    path("orders/new/", views.order_create_view, name="order_create"),

    path(
        "orders/customer-suggestions/",
        views.customer_suggestions_view,
        name="customer_suggestions",
    ),

    path(
        "orders/<int:order_id>/receipt/",
        views.order_receipt_view,
        name="order_receipt",
    ),

    path("records/", views.records_view, name="records"),

    path(
        "orders/<int:order_id>/edit/",
        views.order_edit_view,
        name="order_edit",
    ),

    path("price-list/", views.price_list_view, name="price_list"),

    path(
        "orders/<int:order_id>/toggle-payment/",
        views.toggle_payment_view,
        name="toggle_payment",
    ),

    path("expenses/", views.expenses_view, name="expenses"),

    path(
        "expenses/<int:expense_id>/edit/",
        views.expense_edit_view,
        name="expense_edit",
    ),

    path(
        "expenses/<int:expense_id>/delete/",
        views.expense_delete_view,
        name="expense_delete",
    ),

    path("settings/", views.company_settings_view, name="settings"),
    path("master-admin/", views.master_admin_dashboard, name="master_admin_dashboard"),
    path(
    "orders/<int:order_id>/delete/",
    order_delete_view,
    name="order_delete",
),
    path(
    "orders/<int:order_id>/print-list/",
    print_order_list_view,
    name="print_order_list"
),
]
