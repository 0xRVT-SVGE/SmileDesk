from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from accounts.decorators import role_required
from accounts.models import User
from patients.models import Patient

from .forms import CancelActForm, PerformedActForm
from .models import PerformedAct
from .services import cancel_performed_act, create_performed_act


@role_required(User.Role.DENTIST)
@require_http_methods(["GET", "POST"])
def act_create(request, patient_id):
    patient = get_object_or_404(Patient, pk=patient_id, is_archived=False)

    if request.method == "POST":
        form = PerformedActForm(request.POST)
        if form.is_valid():
            try:
                act = create_performed_act(
                    patient=patient,
                    dentist=request.user,
                    act_type=form.cleaned_data["act_type"],
                    date=form.cleaned_data["date"],
                    tooth=form.cleaned_data["tooth"],
                    price=form.cleaned_data["price"],
                    clinical_note=form.cleaned_data["clinical_note"],
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(
                    request,
                    f"L'acte {act.act_type.label} a été enregistré.",
                )
                return redirect("patients:detail", pk=patient.pk)
    else:
        form = PerformedActForm()

    return render(
        request,
        "care/act_form.html",
        {"form": form, "patient": patient},
    )


@role_required(User.Role.DENTIST)
@require_POST
def act_cancel(request, pk):
    act = get_object_or_404(
        PerformedAct.objects.select_related("act_type"),
        pk=pk,
        patient__is_archived=False,
    )
    form = CancelActForm(request.POST)
    if not form.is_valid():
        error_text = " ".join(
            error for errors in form.errors.values() for error in errors
        )
        messages.error(request, error_text)
        return redirect("patients:detail", pk=act.patient_id)

    try:
        cancel_performed_act(
            act_id=act.pk,
            user=request.user,
            reason=form.cleaned_data["reason"],
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(request, f"L'acte {act.act_type.label} a été annulé.")

    return redirect("patients:detail", pk=act.patient_id)
