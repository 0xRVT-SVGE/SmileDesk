"""URL configuration for SmileDesk."""
from django.contrib import admin
from django.contrib.auth.decorators import login_not_required
from django.urls import include, path
from django.views.generic import RedirectView

from appointments import views as appointments_views

urlpatterns = [
    path(
        "admin/login/",
        login_not_required(RedirectView.as_view(url="/login/?next=/admin/")),
    ),
    path("admin/", admin.site.urls),
    path("dashboard/", appointments_views.dashboard, name="dashboard"),
    path("patients/", include("patients.urls")),
    path("appointments/", include("appointments.urls")),
    path("", include("accounts.urls")),
    path("", include("care.urls")),
    path("", include("payments.urls")),
]
