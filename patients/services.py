from django.db.models import Q, QuerySet

from accounts.models import User

from .forms import DentistPatientForm, PatientForm
from .models import Patient


def search_patients(query: str = "") -> QuerySet[Patient]:
    """Retourne les patients non archivés, filtrés par nom, prénom ou téléphone."""
    queryset = Patient.objects.filter(is_archived=False)
    term = (query or "").strip()
    if term:
        queryset = queryset.filter(
            Q(last_name__icontains=term)
            | Q(first_name__icontains=term)
            | Q(phone__icontains=term)
        )
    return queryset


def get_patient_form_class(user) -> type[PatientForm]:
    """Sélectionne le formulaire patient selon le rôle de l'utilisateur."""
    if getattr(user, "role", "") == User.Role.DENTIST:
        return DentistPatientForm
    return PatientForm


def archive_patient(patient: Patient) -> Patient:
    """Archive un patient sans le supprimer."""
    patient.is_archived = True
    patient.save(update_fields=["is_archived"])
    return patient
