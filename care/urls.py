from django.urls import path

from . import views

app_name = "care"

urlpatterns = [
    path("patients/<int:patient_id>/acts/new/", views.act_create, name="create"),
    path("acts/<int:pk>/cancel/", views.act_cancel, name="cancel"),
]
