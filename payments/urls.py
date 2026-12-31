from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path(
        "patients/<int:patient_id>/payments/new/",
        views.payment_create,
        name="create",
    ),
    path("payments/summary/", views.payment_summary, name="summary"),
    path("payments/<int:pk>/receipt/", views.payment_receipt, name="receipt"),
    path("payments/<int:pk>/cancel/", views.payment_cancel, name="cancel"),
]
