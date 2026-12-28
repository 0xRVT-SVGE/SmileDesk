from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from accounts.decorators import role_required
from accounts.models import User

from .models import Patient
from .services import get_patient_form_class, search_patients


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
@require_http_methods(["GET", "POST"])
def patient_create(request):
    form_class = get_patient_form_class(request.user)
    if request.method == "POST":
        form = form_class(request.POST)
        if form.is_valid():
            patient = form.save()
            messages.success(request, f"Le patient {patient} a été créé.")
            return redirect("patients:list")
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
            patient = form.save()
            messages.success(request, f"Le patient {patient} a été mis à jour.")
            return redirect("patients:list")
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
