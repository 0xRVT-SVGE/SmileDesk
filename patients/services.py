from django.db import transaction
from django.db.models import Q, QuerySet
from django.shortcuts import redirect
from django.urls import reverse

from accounts.models import User
from audit.models import AuditLog
from audit.services import log

from .forms import DentistPatientForm, PatientForm
from .models import Patient

FROM_PARAM = "from"
FROM_DASHBOARD = "dashboard"
FROM_DASHBOARD_QUERY = "?from=dashboard"


def is_from_dashboard(request) -> bool:
    """Retourne True uniquement si le paramètre from vaut exactement 'dashboard'."""
    if request.method == "POST" and FROM_PARAM in request.POST:
        return request.POST.get(FROM_PARAM) == FROM_DASHBOARD
    return request.GET.get(FROM_PARAM) == FROM_DASHBOARD


def redirect_to_patient_detail(patient_pk: int, from_dashboard: bool):
    """Redirige vers la fiche patient en conservant ?from=dashboard si demandé."""
    url = reverse("patients:detail", kwargs={"pk": patient_pk})
    if from_dashboard:
        return redirect(f"{url}{FROM_DASHBOARD_QUERY}")
    return redirect(url)


def search_patients(query: str = "") -> QuerySet[Patient]:
    """Retourne les patients non archivés, filtrés par nom, prénom ou téléphone."""
    queryset = Patient.objects.filter(is_archived=False)
    cleaned_query = (query or "").replace("\x00", "")
    for word in cleaned_query.split():
        queryset = queryset.filter(
            Q(last_name__icontains=word)
            | Q(first_name__icontains=word)
            | Q(phone__icontains=word)
        )
    return queryset


def get_archived_patients() -> QuerySet[Patient]:
    """Retourne les patients archivés avec uniquement nom, prénom et téléphone."""
    return Patient.objects.filter(is_archived=True).only(
        "id", "last_name", "first_name", "phone"
    )


def get_patient_form_class(user) -> type[PatientForm]:
    """Sélectionne le formulaire patient selon le rôle de l'utilisateur."""
    if getattr(user, "role", "") == User.Role.DENTIST:
        return DentistPatientForm
    return PatientForm


def create_patient(form: PatientForm, user: User) -> Patient:
    """Crée un patient et journalise l'opération."""
    with transaction.atomic():
        patient = form.save()
        log(user, AuditLog.Action.PATIENT_CREATED, patient)
        return patient


def update_patient(form: PatientForm, user: User) -> Patient:
    """Met à jour un patient et journalise l'opération."""
    with transaction.atomic():
        patient = form.save()
        log(user, AuditLog.Action.PATIENT_UPDATED, patient)
        return patient


def archive_patient(patient: Patient, user: User) -> Patient:
    """Archive un patient sans le supprimer et journalise l'opération."""
    with transaction.atomic():
        patient.is_archived = True
        patient.save(update_fields=["is_archived"])
        log(user, AuditLog.Action.PATIENT_ARCHIVED, patient)
        return patient


def unarchive_patient(patient: Patient, user: User) -> Patient:
    """Désarchive un patient et journalise l'opération."""
    with transaction.atomic():
        patient.is_archived = False
        patient.save(update_fields=["is_archived"])
        log(user, AuditLog.Action.PATIENT_UNARCHIVED, patient)
        return patient
