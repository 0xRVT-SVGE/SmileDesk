from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.decorators import role_required
from accounts.models import User
from appointments.services import get_upcoming_patient_appointments
from care.forms import CANCEL_ACT_REASON_CHOICES
from care.services import get_patient_acts
from payments.forms import CANCEL_PAYMENT_REASON_CHOICES
from payments.services import balance, get_patient_payments

from .models import Patient
from .services import (
    archive_patient,
    create_patient,
    get_archived_patients,
    get_patient_form_class,
    is_from_dashboard,
    search_patients,
    unarchive_patient,
    update_patient,
)


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_GET
def patient_list(request):
    query = request.GET.get("q", "").strip()
    patients = search_patients(query)
    return render(
        request,
        "patients/patient_list.html",
        {"patients": patients, "q": query},
    )


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_GET
def patient_archived_list(request):
    patients = get_archived_patients()
    return render(
        request,
        "patients/patient_archived_list.html",
        {"patients": patients},
    )


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_GET
def patient_detail(request, pk):
    patient = get_object_or_404(Patient, pk=pk, is_archived=False)
    show_clinical_notes = request.user.role == User.Role.DENTIST
    can_manage_acts = request.user.role == User.Role.DENTIST
    can_cancel_payments = request.user.role == User.Role.DENTIST
    acts = get_patient_acts(patient, request.user)
    upcoming_appointments = list(get_upcoming_patient_appointments(patient))
    payments = get_patient_payments(patient)
    patient_balance = balance(patient)
    from_dashboard = is_from_dashboard(request)
    return render(
        request,
        "patients/patient_detail.html",
        {
            "patient": patient,
            "from_dashboard": from_dashboard,
            "upcoming_appointments": upcoming_appointments,
            "acts": acts,
            "show_clinical_notes": show_clinical_notes,
            "can_manage_acts": can_manage_acts,
            "cancel_act_reason_choices": (
                CANCEL_ACT_REASON_CHOICES if can_manage_acts else ()
            ),
            "payments": payments,
            "patient_balance": patient_balance,
            "patient_balance_abs": abs(patient_balance),
            "can_cancel_payments": can_cancel_payments,
            "cancel_payment_reason_choices": (
                CANCEL_PAYMENT_REASON_CHOICES if can_cancel_payments else ()
            ),
        },
    )


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_POST
def patient_archive(request, pk):
    patient = get_object_or_404(Patient, pk=pk, is_archived=False)
    archive_patient(patient, request.user)
    messages.success(request, f"Le patient {patient} a été archivé.")
    return redirect("patients:list")


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_POST
def patient_unarchive(request, pk):
    patient = get_object_or_404(Patient, pk=pk, is_archived=True)
    unarchive_patient(patient, request.user)
    messages.success(request, f"Le patient {patient} a été désarchivé.")
    return redirect("patients:detail", pk=patient.pk)


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_http_methods(["GET", "POST"])
def patient_create(request):
    form_class = get_patient_form_class(request.user)
    if request.method == "POST":
        form = form_class(request.POST)
        if form.is_valid():
            patient = create_patient(form, request.user)
            messages.success(request, f"Le patient {patient} a été créé.")
            return redirect("patients:detail", pk=patient.pk)
    else:
        form = form_class()

    return render(
        request,
        "patients/patient_form.html",
        {"form": form, "patient": None, "is_edit": False},
    )


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_http_methods(["GET", "POST"])
def patient_edit(request, pk):
    patient = get_object_or_404(Patient, pk=pk, is_archived=False)
    patient_label = str(patient)
    form_class = get_patient_form_class(request.user)
    if request.method == "POST":
        form = form_class(request.POST, instance=patient)
        if form.is_valid():
            patient = update_patient(form, request.user)
            messages.success(request, f"Le patient {patient} a été mis à jour.")
            return redirect("patients:detail", pk=patient.pk)
    else:
        form = form_class(instance=patient)

    return render(
        request,
        "patients/patient_form.html",
        {
            "form": form,
            "patient": patient,
            "patient_label": patient_label,
            "is_edit": True,
        },
    )
