from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path(
        "patients/<int:patient_id>/payments/new/",
        views.payment_create,
        name="create",
    ),
    path("payments/<int:pk>/cancel/", views.payment_cancel, name="cancel"),
]
