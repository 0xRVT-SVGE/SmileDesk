from django.urls import path

from . import views

app_name = "appointments"

urlpatterns = [
    path("", views.appointment_list, name="list"),
    path("new/", views.appointment_create, name="create"),
    path("<int:pk>/edit/", views.appointment_edit, name="edit"),
    path("<int:pk>/status/", views.appointment_status, name="status"),
    path("<int:pk>/transition/", views.appointment_transition, name="transition"),
]
