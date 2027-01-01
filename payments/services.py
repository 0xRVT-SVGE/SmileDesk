from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from audit.services import log
from care.models import PerformedAct
from patients.models import Patient

from .models import Payment

ZERO_AMOUNT = Decimal("0.00")
MIN_SUMMARY_YEAR = 2000
MAX_SUMMARY_YEAR = 2100


def parse_summary_date(raw_date: str | None) -> tuple[date, bool]:
    """Convertit un paramètre GET date (YYYY-MM-DD) sans lever d'erreur 500."""
    if not raw_date or not raw_date.strip():
        return timezone.localdate(), False

    try:
        parsed = date.fromisoformat(raw_date.strip())
    except ValueError:
        return timezone.localdate(), True

    if not (MIN_SUMMARY_YEAR <= parsed.year <= MAX_SUMMARY_YEAR):
        return timezone.localdate(), True

    return parsed, False


def _day_bounds(target_date: date) -> tuple[datetime, datetime]:
    """Retourne les bornes [début, fin[ d'une journée en heure locale."""
    tz = timezone.get_current_timezone()
    day_start = timezone.make_aware(datetime.combine(target_date, time.min), tz)
    day_end = timezone.make_aware(
        datetime.combine(target_date + timedelta(days=1), time.min), tz
    )
    return day_start, day_end


def get_daily_summary(target_date: date) -> dict:
    """Retourne les encaissements non annulés d'une journée (heure locale) et leurs totaux."""
    day_start, day_end = _day_bounds(target_date)
    aggregate_field = DecimalField(max_digits=12, decimal_places=2)

    base_qs = Payment.objects.filter(
        paid_at__gte=day_start,
        paid_at__lt=day_end,
        cancelled_at__isnull=True,
    )
    method_rows = base_qs.values("method").annotate(
        total=Coalesce(Sum("amount"), Value(ZERO_AMOUNT), output_field=aggregate_field),
        count=Count("id"),
    )
    totals_by_method_map = {
        row["method"]: (row["total"].quantize(ZERO_AMOUNT), row["count"])
        for row in method_rows
    }
    by_method = []
    grand_total = ZERO_AMOUNT
    total_count = 0
    for value, label in Payment.Method.choices:
        method_total, method_count = totals_by_method_map.get(value, (ZERO_AMOUNT, 0))
        by_method.append(
            {
                "method": value,
                "label": label,
                "total": method_total,
                "count": method_count,
            }
        )
        grand_total += method_total
        total_count += method_count

    payments = list(
        base_qs.select_related("patient", "received_by")
        .only(
            "id",
            "paid_at",
            "amount",
            "method",
            "patient__id",
            "patient__last_name",
            "patient__first_name",
            "patient__is_archived",
            "received_by__id",
            "received_by__username",
            "received_by__first_name",
            "received_by__last_name",
        )
        .order_by("paid_at", "id")
    )
    return {
        "total": grand_total.quantize(ZERO_AMOUNT),
        "count": total_count,
        "by_method": by_method,
        "payments": payments,
    }


def get_cancelled_payments_for_day(target_date: date) -> list[Payment]:
    """Retourne les paiements annulés au cours d'une journée (heure locale)."""
    day_start, day_end = _day_bounds(target_date)
    return list(
        Payment.objects.filter(
            cancelled_at__gte=day_start,
            cancelled_at__lt=day_end,
        )
        .select_related("patient", "cancelled_by")
        .only(
            "id",
            "cancelled_at",
            "paid_at",
            "amount",
            "cancel_reason",
            "patient__id",
            "patient__last_name",
            "patient__first_name",
            "patient__is_archived",
            "cancelled_by__id",
            "cancelled_by__username",
            "cancelled_by__first_name",
            "cancelled_by__last_name",
        )
        .order_by("cancelled_at", "id")
    )


def get_patients_with_balance_due() -> list[dict]:
    """Retourne les patients ayant un reste dû > 0, triés du plus grand au plus petit.

    Utilise deux agrégations séparées (sans produit cartésien actes × paiements)
    et un nombre constant de requêtes, sans charger de champ clinique.
    """
    aggregate_field = DecimalField(max_digits=12, decimal_places=2)

    acts_rows = (
        PerformedAct.objects.filter(cancelled_at__isnull=True)
        .values("patient_id")
        .annotate(
            total=Coalesce(Sum("price"), Value(ZERO_AMOUNT), output_field=aggregate_field)
        )
        .values_list("patient_id", "total")
    )
    acts_by_patient = {
        patient_id: total.quantize(ZERO_AMOUNT) for patient_id, total in acts_rows
    }
    if not acts_by_patient:
        return []

    payments_rows = (
        Payment.objects.filter(
            cancelled_at__isnull=True,
            patient_id__in=acts_by_patient.keys(),
        )
        .values("patient_id")
        .annotate(
            total=Coalesce(
                Sum("amount"), Value(ZERO_AMOUNT), output_field=aggregate_field
            )
        )
        .values_list("patient_id", "total")
    )
    payments_by_patient = {
        patient_id: total.quantize(ZERO_AMOUNT) for patient_id, total in payments_rows
    }

    due_by_patient = {}
    for patient_id, acts_total in acts_by_patient.items():
        payments_total = payments_by_patient.get(patient_id, ZERO_AMOUNT)
        due = (acts_total - payments_total).quantize(ZERO_AMOUNT)
        if due > ZERO_AMOUNT:
            due_by_patient[patient_id] = (acts_total, payments_total, due)

    if not due_by_patient:
        return []

    patients = Patient.objects.filter(pk__in=due_by_patient.keys()).only(
        "id",
        "last_name",
        "first_name",
        "is_archived",
    )
    debtors = [
        {
            "patient": patient,
            "acts_total": due_by_patient[patient.pk][0],
            "payments_total": due_by_patient[patient.pk][1],
            "balance_due": due_by_patient[patient.pk][2],
        }
        for patient in patients
    ]
    debtors.sort(
        key=lambda row: (
            -row["balance_due"],
            row["patient"].last_name.lower(),
            row["patient"].first_name.lower(),
            row["patient"].pk,
        )
    )
    return debtors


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


def get_patient_balances(patient_ids) -> dict[int, Decimal]:
    """Calcule le solde (actes - paiements non annulés) de plusieurs patients.

    Utilise deux agrégations séparées (sans produit cartésien actes × paiements)
    et un nombre constant de requêtes, sans charger de champ clinique.
    """
    unique_ids = list({pid for pid in patient_ids if pid is not None})
    if not unique_ids:
        return {}

    aggregate_field = DecimalField(max_digits=12, decimal_places=2)
    acts_rows = (
        PerformedAct.objects.filter(
            patient_id__in=unique_ids,
            cancelled_at__isnull=True,
        )
        .values("patient_id")
        .annotate(
            total=Coalesce(
                Sum("price"), Value(ZERO_AMOUNT), output_field=aggregate_field
            )
        )
        .values_list("patient_id", "total")
    )
    acts_by_patient = {
        patient_id: total.quantize(ZERO_AMOUNT) for patient_id, total in acts_rows
    }

    payments_rows = (
        Payment.objects.filter(
            patient_id__in=unique_ids,
            cancelled_at__isnull=True,
        )
        .values("patient_id")
        .annotate(
            total=Coalesce(
                Sum("amount"), Value(ZERO_AMOUNT), output_field=aggregate_field
            )
        )
        .values_list("patient_id", "total")
    )
    payments_by_patient = {
        patient_id: total.quantize(ZERO_AMOUNT)
        for patient_id, total in payments_rows
    }

    return {
        patient_id: (
            acts_by_patient.get(patient_id, ZERO_AMOUNT)
            - payments_by_patient.get(patient_id, ZERO_AMOUNT)
        ).quantize(ZERO_AMOUNT)
        for patient_id in unique_ids
    }


def get_payment_receipt_data(payment_id: int) -> dict | None:
    """Retourne un paiement (patient non archivé) et son solde actuel, sans champ clinique."""
    payment = (
        Payment.objects.filter(pk=payment_id, patient__is_archived=False)
        .select_related("patient", "received_by", "cancelled_by")
        .only(
            "id",
            "amount",
            "method",
            "paid_at",
            "cancelled_at",
            "cancel_reason",
            "patient__id",
            "patient__last_name",
            "patient__first_name",
            "patient__is_archived",
            "received_by__id",
            "received_by__username",
            "received_by__first_name",
            "received_by__last_name",
            "cancelled_by__id",
            "cancelled_by__username",
            "cancelled_by__first_name",
            "cancelled_by__last_name",
        )
        .first()
    )
    if payment is None:
        return None

    patient_balance = balance(payment.patient)
    return {
        "payment": payment,
        "patient": payment.patient,
        "patient_balance": patient_balance,
        "patient_balance_abs": abs(patient_balance),
    }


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
