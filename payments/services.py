from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from audit.services import log
from care.models import PerformedAct

from .models import Payment

ZERO_AMOUNT = Decimal("0.00")


def balance(patient) -> Decimal:
    """Calcule le solde d'un patient : actes non annulés moins paiements non annulés.

    Retourne Decimal("0.00") s'il n'y a rien. Un résultat négatif correspond à une avance.
    """
    aggregate_field = DecimalField(max_digits=12, decimal_places=2)
    acts_total = PerformedAct.objects.filter(
        patient=patient,
        cancelled_at__isnull=True,
    ).aggregate(
        total=Coalesce(Sum("price"), Value(ZERO_AMOUNT), output_field=aggregate_field)
    )["total"]
    payments_total = Payment.objects.filter(
        patient=patient,
        cancelled_at__isnull=True,
    ).aggregate(
        total=Coalesce(Sum("amount"), Value(ZERO_AMOUNT), output_field=aggregate_field)
    )["total"]
    return (acts_total - payments_total).quantize(ZERO_AMOUNT)


def get_patient_payments(patient):
    """Retourne les paiements d'un patient, du plus récent au plus ancien."""
    return (
        Payment.objects.filter(patient=patient)
        .select_related("received_by", "cancelled_by")
        .order_by("-paid_at", "-id")
    )


def create_payment(*, patient, received_by, amount, method) -> Payment:
    """Enregistre un paiement pour un patient actif."""
    if getattr(received_by, "role", "") not in (
        User.Role.DENTIST,
        User.Role.SECRETARY,
    ):
        raise ValidationError(
            {"received_by": "Seul un dentiste ou une secrétaire peut encaisser un paiement."}
        )
    if patient.is_archived:
        raise ValidationError("Impossible d'ajouter un paiement à un patient archivé.")

    payment = Payment(
        patient=patient,
        amount=amount,
        method=method,
        received_by=received_by,
    )
    payment.full_clean()
    with transaction.atomic():
        payment.save()
        log(received_by, AuditLog.Action.PAYMENT_CREATED, payment)
    return payment


def cancel_payment(*, payment_id: int, user, reason: str) -> Payment:
    """Annule un paiement avec motif obligatoire, auteur et date."""
    if getattr(user, "role", "") != User.Role.DENTIST:
        raise ValidationError("Seul un dentiste peut annuler un paiement.")

    cleaned_reason = (reason or "").strip()
    if not cleaned_reason:
        raise ValidationError(
            {"cancel_reason": "Le motif d'annulation est obligatoire."}
        )

    with transaction.atomic():
        payment = (
            Payment.objects.select_for_update(of=("self",))
            .select_related("patient")
            .get(pk=payment_id, patient__is_archived=False)
        )
        if payment.is_cancelled:
            raise ValidationError("Ce paiement est déjà annulé.")

        payment.cancelled_at = timezone.now()
        payment.cancelled_by = user
        payment.cancel_reason = cleaned_reason
        payment.full_clean()
        payment.save(update_fields=["cancelled_at", "cancelled_by", "cancel_reason"])
        log(user, AuditLog.Action.PAYMENT_CANCELLED, payment)
        return payment
