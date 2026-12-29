from datetime import date, datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import User

from .models import Appointment

OVERLAP_CONSTRAINT_NAME = "appointment_no_overlap_per_dentist"
OVERLAP_ERROR_MESSAGE = "Ce dentiste a déjà un rendez-vous sur ce créneau."
REACTIVATION_OVERLAP_ERROR_MESSAGE = (
    "Impossible de réactiver ce rendez-vous : ce dentiste a déjà un rendez-vous sur ce créneau."
)
MIN_AGENDA_YEAR = 2000
MAX_AGENDA_YEAR = 2100


def _is_overlap_integrity_error(exc: IntegrityError) -> bool:
    cause = exc.__cause__
    diag = getattr(cause, "diag", None)
    constraint_name = getattr(diag, "constraint_name", None)
    return (
        constraint_name == OVERLAP_CONSTRAINT_NAME
        or OVERLAP_CONSTRAINT_NAME in str(exc)
    )


def parse_agenda_date(raw_date: str | None) -> tuple[date, bool]:
    """Convertit un paramètre GET date (YYYY-MM-DD) sans lever d'erreur 500."""
    if not raw_date or not raw_date.strip():
        return timezone.localdate(), False

    try:
        parsed = date.fromisoformat(raw_date.strip())
    except ValueError:
        return timezone.localdate(), True

    if not (MIN_AGENDA_YEAR <= parsed.year <= MAX_AGENDA_YEAR):
        return timezone.localdate(), True

    return parsed, False


def get_dentists(include_dentist_id: int | None = None):
    """Retourne les praticiens actifs ayant le rôle dentiste, triés par nom.

    Si include_dentist_id est fourni, inclut également ce compte même désactivé
    (utile lors de la modification d'un rendez-vous existant).
    """
    condition = Q(role=User.Role.DENTIST, is_active=True)
    if include_dentist_id is not None:
        condition |= Q(role=User.Role.DENTIST, pk=include_dentist_id)
    return User.objects.filter(condition).order_by(
        "last_name", "first_name", "username"
    )


def get_day_appointments(target_date: date, dentist: User | None = None):
    """Retourne les rendez-vous d'une journée (heure locale) filtrés optionnellement par dentiste."""
    tz = timezone.get_current_timezone()
    day_start = timezone.make_aware(datetime.combine(target_date, time.min), tz)
    day_end = timezone.make_aware(
        datetime.combine(target_date + timedelta(days=1), time.min), tz
    )

    queryset = (
        Appointment.objects.select_related("patient", "dentist")
        .filter(start__gte=day_start, start__lt=day_end)
        .order_by("start", "id")
    )
    if dentist is not None:
        queryset = queryset.filter(dentist=dentist)
    return queryset


def create_appointment(form, created_by: User) -> Appointment:
    """Enregistre un rendez-vous en protégeant contre les chevauchements simultanés."""
    try:
        with transaction.atomic():
            appointment = form.save(commit=False)
            appointment.created_by = created_by
            appointment.save()
            return appointment
    except IntegrityError as exc:
        if _is_overlap_integrity_error(exc):
            raise ValidationError(OVERLAP_ERROR_MESSAGE) from exc
        raise


def update_appointment(form) -> Appointment:
    """Met à jour un rendez-vous en protégeant contre les chevauchements simultanés."""
    try:
        with transaction.atomic():
            return form.save()
    except IntegrityError as exc:
        if _is_overlap_integrity_error(exc):
            raise ValidationError(OVERLAP_ERROR_MESSAGE) from exc
        raise


def update_appointment_status(
    appointment: Appointment, new_status: str
) -> Appointment:
    """Met à jour le statut d'un rendez-vous en empêchant une réactivation sur un créneau occupé."""
    if new_status not in Appointment.Status.values:
        raise ValidationError("Statut de rendez-vous invalide.")

    previous_status = appointment.status
    is_reactivation = (
        previous_status == Appointment.Status.CANCELLED
        and new_status != Appointment.Status.CANCELLED
    )
    if is_reactivation:
        has_conflict = (
            Appointment.objects.filter(
                dentist=appointment.dentist,
                start__lt=appointment.end,
                end__gt=appointment.start,
            )
            .exclude(status=Appointment.Status.CANCELLED)
            .exclude(pk=appointment.pk)
            .exists()
        )
        if has_conflict:
            raise ValidationError(REACTIVATION_OVERLAP_ERROR_MESSAGE)

    appointment.status = new_status
    try:
        with transaction.atomic():
            appointment.save(update_fields=["status"])
    except IntegrityError as exc:
        appointment.status = previous_status
        if _is_overlap_integrity_error(exc):
            raise ValidationError(REACTIVATION_OVERLAP_ERROR_MESSAGE) from exc
        raise
    return appointment
