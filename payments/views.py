from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.decorators import role_required
from accounts.models import User
from patients.models import Patient
from patients.services import is_from_dashboard, redirect_to_patient_detail

from .forms import CancelPaymentForm, PaymentForm
from .models import Payment
from .services import (
    ZERO_AMOUNT,
    cancel_payment,
    create_payment,
    get_cancelled_payments_for_day,
    get_daily_summary,
    get_patients_with_balance_due,
    get_payment_receipt_data,
    parse_summary_date,
)


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_GET
def payment_summary(request):
    selected_date, is_invalid_date = parse_summary_date(request.GET.get("date"))
    if is_invalid_date:
        messages.warning(
            request,
            "Date invalide. Affichage de la journée d'aujourd'hui.",
        )

    daily_summary = get_daily_summary(selected_date)
    cancelled_payments = get_cancelled_payments_for_day(selected_date)
    debtors = get_patients_with_balance_due()
    total_due = sum((row["balance_due"] for row in debtors), ZERO_AMOUNT).quantize(
        ZERO_AMOUNT
    )

    return render(
        request,
        "payments/summary.html",
        {
            "selected_date": selected_date,
            "today": timezone.localdate(),
            "prev_date": selected_date - timedelta(days=1),
            "next_date": selected_date + timedelta(days=1),
            "daily_summary": daily_summary,
            "cancelled_payments": cancelled_payments,
            "debtors": debtors,
            "total_due": total_due,
        },
    )


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_http_methods(["GET", "POST"])
def payment_create(request, patient_id):
    patient = get_object_or_404(Patient, pk=patient_id, is_archived=False)
    from_dashboard = is_from_dashboard(request)

    if request.method == "POST":
        form = PaymentForm(request.POST)
        if form.is_valid():
            try:
                payment = create_payment(
                    patient=patient,
                    received_by=request.user,
                    amount=form.cleaned_data["amount"],
                    method=form.cleaned_data["method"],
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(
                    request,
                    f"Le paiement de {payment.amount} DA a été enregistré.",
                )
                return redirect_to_patient_detail(patient.pk, from_dashboard)
    else:
        form = PaymentForm()

    return render(
        request,
        "payments/payment_form.html",
        {"form": form, "patient": patient, "from_dashboard": from_dashboard},
    )


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_GET
def payment_receipt(request, pk):
    receipt_data = get_payment_receipt_data(pk)
    if receipt_data is None:
        raise Http404("Paiement introuvable.")
    return render(request, "payments/receipt.html", receipt_data)


@role_required(User.Role.DENTIST)
@require_POST
def payment_cancel(request, pk):
    payment = get_object_or_404(
        Payment,
        pk=pk,
        patient__is_archived=False,
    )
    from_dashboard = is_from_dashboard(request)
    form = CancelPaymentForm(request.POST)
    if not form.is_valid():
        error_text = " ".join(
            error for errors in form.errors.values() for error in errors
        )
        messages.error(request, error_text)
        return redirect_to_patient_detail(payment.patient_id, from_dashboard)

    try:
        cancel_payment(
            payment_id=payment.pk,
            user=request.user,
            reason=form.cleaned_data["reason"],
        )
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(
            request,
            f"Le paiement de {payment.amount} DA a été annulé.",
        )

    return redirect_to_patient_detail(payment.patient_id, from_dashboard)
