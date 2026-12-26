"""URL configuration for SmileDesk."""
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("patients/", include("patients.urls")),
    path("appointments/", include("appointments.urls")),
    path("", include("accounts.urls")),
    path("", include("care.urls")),
    path("", include("payments.urls")),
]
