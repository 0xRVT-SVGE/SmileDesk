from datetime import date, datetime, time, timedelta
import re
from urllib.parse import quote

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from audit.services import log
from patients.models import Patient

from .models import Appointment

OVERLAP_CONSTRAINT_NAME = "appointment_no_overlap_per_dentist"
IN_TREATMENT_CONSTRAINT_NAME = "appointment_one_in_treatment_per_dentist"
OVERLAP_ERROR_MESSAGE = "Ce dentiste a déjà un rendez-vous sur ce créneau."
REACTIVATION_OVERLAP_ERROR_MESSAGE = (
    "Impossible de réactiver ce rendez-vous : ce dentiste a déjà un rendez-vous sur ce créneau."
)
IN_TREATMENT_CONFLICT_MESSAGE = "Ce dentiste a déjà un patient en soins."
AGENDA_LOCKED_STATUSES = frozenset(
    {Appointment.Status.IN_TREATMENT, Appointment.Status.AWAITING_PAYMENT}
)
AGENDA_STATUS_CHOICES = [
    (value, label)
    for value, label in Appointment.Status.choices
    if value not in AGENDA_LOCKED_STATUSES
]
AGENDA_LOCKED_EDIT_MESSAGE = (
    "Ce rendez-vous est en soins ou en attente de paiement : "
    "il ne peut pas être modifié depuis l'agenda."
)
AGENDA_LOCKED_STATUS_MESSAGE = (
    "Ce rendez-vous est en soins ou en attente de paiement : "
    "son statut se gère depuis le tableau de bord."
)
AGENDA_FORBIDDEN_TARGET_STATUS_MESSAGE = (
    "Les statuts « En soins » et « Attente de paiement » "
    "ne peuvent pas être choisis depuis l'agenda."
)
INVALID_TRANSITION_MESSAGE = "Cette transition de statut n'est pas autorisée."
FLOW_TARGET_STATUS_CHOICES = [
    (Appointment.Status.ARRIVED, "Arrivé"),
    (Appointment.Status.IN_TREATMENT, "En soins"),
    (Appointment.Status.AWAITING_PAYMENT, "Attente de paiement"),
    (Appointment.Status.DONE, "Terminé"),
]
FLOW_ALLOWED_TRANSITIONS = frozenset(
    {
        (Appointment.Status.SCHEDULED, Appointment.Status.ARRIVED),
        (Appointment.Status.ARRIVED, Appointment.Status.IN_TREATMENT),
        (Appointment.Status.IN_TREATMENT, Appointment.Status.ARRIVED),
        (Appointment.Status.IN_TREATMENT, Appointment.Status.AWAITING_PAYMENT),
        (Appointment.Status.AWAITING_PAYMENT, Appointment.Status.DONE),
    }
)
MIN_AGENDA_YEAR = 2000
MAX_AGENDA_YEAR = 2100
MAX_BIGINT_ID = 9_223_372_036_854_775_807
DEFAULT_APPOINTMENT_START_TIME = time(9, 0)
PAST_APPOINTMENT_GRACE_MINUTES = 15
PAST_APPOINTMENT_ERROR_MESSAGE = "Impossible de fixer un rendez-vous dans le passé."
_WHATSAPP_STRIP_RE = re.compile(r"[ .-]+")
_DZ_LOCAL_MOBILE_RE = re.compile(r"0([567][0-9]{8})")
_DZ_INTL_MOBILE_RE = re.compile(r"\+213([567][0-9]{8})")


def _is_overlap_integrity_error(exc: IntegrityError) -> bool:
    cause = exc.__cause__
    diag = getattr(cause, "diag", None)
    constraint_name = getattr(diag, "constraint_name", None)
    return (
        constraint_name == OVERLAP_CONSTRAINT_NAME
        or OVERLAP_CONSTRAINT_NAME in str(exc)
    )


def _is_in_treatment_integrity_error(exc: IntegrityError) -> bool:
    cause = exc.__cause__
    diag = getattr(cause, "diag", None)
    constraint_name = getattr(diag, "constraint_name", None)
    return (
        constraint_name == IN_TREATMENT_CONSTRAINT_NAME
        or IN_TREATMENT_CONSTRAINT_NAME in str(exc)
    )


def _check_transition_permission(
    user: User, appointment: Appointment, target_status: str
) -> None:
    """Vérifie que l'utilisateur peut effectuer la transition vers target_status."""
    role = getattr(user, "role", "")
    if target_status in (Appointment.Status.ARRIVED, Appointment.Status.DONE):
        if role != User.Role.SECRETARY:
            raise PermissionDenied(
                "Seule la secrétaire peut effectuer cette action."
            )
    elif target_status == Appointment.Status.IN_TREATMENT:
        is_own_dentist = (
            role == User.Role.DENTIST and appointment.dentist_id == user.pk
        )
        if role != User.Role.SECRETARY and not is_own_dentist:
            raise PermissionDenied(
                "Seule la secrétaire ou le dentiste du rendez-vous peut faire entrer ce patient."
            )
    elif target_status == Appointment.Status.AWAITING_PAYMENT:
        if not (role == User.Role.DENTIST and appointment.dentist_id == user.pk):
            raise PermissionDenied(
                "Seul le dentiste du rendez-vous peut terminer la séance."
            )
    else:
        raise ValidationError(INVALID_TRANSITION_MESSAGE)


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


def parse_agenda_view(raw_view: str | None) -> str:
    """Retourne 'week' ou 'day' (par défaut) selon le paramètre GET view."""
    if raw_view and raw_view.strip().lower() == "week":
        return "week"
    return "day"


def get_week_bounds(target_date: date) -> tuple[date, date]:
    """Retourne le couple (dimanche, samedi) de la semaine contenant target_date."""
    days_since_sunday = (target_date.weekday() + 1) % 7
    week_start = target_date - timedelta(days=days_since_sunday)
    week_end = week_start + timedelta(days=6)
    return week_start, week_end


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


def get_week_appointments(
    week_start: date, dentist: User | None = None
) -> list[dict]:
    """Retourne les 7 jours (dimanche à samedi) avec leurs rendez-vous (heure locale)."""
    tz = timezone.get_current_timezone()
    range_start = timezone.make_aware(datetime.combine(week_start, time.min), tz)
    range_end = timezone.make_aware(
        datetime.combine(week_start + timedelta(days=7), time.min), tz
    )

    queryset = (
        Appointment.objects.select_related("patient", "dentist")
        .filter(start__gte=range_start, start__lt=range_end)
        .order_by("start", "id")
    )
    if dentist is not None:
        queryset = queryset.filter(dentist=dentist)

    grouped: dict[date, list[Appointment]] = {
        week_start + timedelta(days=offset): [] for offset in range(7)
    }
    for appointment in queryset:
        local_day = timezone.localtime(appointment.start, tz).date()
        if local_day in grouped:
            grouped[local_day].append(appointment)

    today = timezone.localdate()
    return [
        {
            "date": day_date,
            "appointments": day_appointments,
            "is_today": day_date == today,
        }
        for day_date, day_appointments in grouped.items()
    ]


def normalize_dz_whatsapp_phone(phone: str | None) -> str | None:
    """Convertit un mobile algérien (0[567]... ou +213[567]...) au format wa.me 213XXXXXXXXX."""
    if not phone:
        return None

    cleaned = _WHATSAPP_STRIP_RE.sub("", phone.strip())
    match = _DZ_LOCAL_MOBILE_RE.fullmatch(cleaned) or _DZ_INTL_MOBILE_RE.fullmatch(
        cleaned
    )
    if not match:
        return None
    return f"213{match.group(1)}"


def build_whatsapp_reminder_url(
    appointment: Appointment,
    now: datetime | None = None,
) -> str | None:
    """Construit le lien wa.me de rappel si toutes les conditions sont réunies, sinon None."""
    if appointment.status != Appointment.Status.SCHEDULED:
        return None

    current_time = timezone.now() if now is None else now
    if appointment.start is None or appointment.start < current_time:
        return None

    patient = appointment.patient
    if patient.is_archived or patient.consent_date is None:
        return None

    wa_number = normalize_dz_whatsapp_phone(patient.phone)
    if wa_number is None:
        return None

    local_start = timezone.localtime(appointment.start)
    message = (
        "Bonjour, nous vous rappelons votre rendez-vous au cabinet dentaire "
        f"le {local_start.strftime('%d/%m/%Y')} à {local_start.strftime('%H:%M')}."
    )
    return f"https://wa.me/{wa_number}?text={quote(message, safe='')}"


def get_upcoming_patient_appointments(patient: Patient):
    """Retourne les rendez-vous à venir et non annulés d'un patient, triés par début."""
    return (
        Appointment.objects.select_related("dentist")
        .filter(patient=patient, start__gte=timezone.now())
        .exclude(status=Appointment.Status.CANCELLED)
        .order_by("start", "id")
    )


def get_appointment_initial(
    raw_patient: str | None = None,
    raw_date: str | None = None,
) -> dict:
    """Construit les valeurs initiales GET du formulaire de création sans erreur 500."""
    initial = {}

    cleaned_patient = (raw_patient or "").strip()
    if cleaned_patient.isdecimal():
        patient_id = int(cleaned_patient)
        if 1 <= patient_id <= MAX_BIGINT_ID:
            patient = Patient.objects.filter(
                pk=patient_id, is_archived=False
            ).first()
            if patient is not None:
                initial["patient"] = patient.pk

    cleaned_date = (raw_date or "").strip()
    if cleaned_date:
        try:
            parsed_date = date.fromisoformat(cleaned_date)
        except ValueError:
            parsed_date = None
        if parsed_date is not None and (
            MIN_AGENDA_YEAR <= parsed_date.year <= MAX_AGENDA_YEAR
        ):
            tz = timezone.get_current_timezone()
            now_local = timezone.localtime(timezone.now(), tz)
            today = now_local.date()
            if parsed_date > today:
                initial["start"] = timezone.make_aware(
                    datetime.combine(parsed_date, DEFAULT_APPOINTMENT_START_TIME),
                    tz,
                )
            elif parsed_date == today:
                default_start = timezone.make_aware(
                    datetime.combine(today, DEFAULT_APPOINTMENT_START_TIME),
                    tz,
                )
                if now_local <= default_start:
                    initial["start"] = default_start
                else:
                    minutes_to_next_quarter = 15 - (now_local.minute % 15)
                    next_quarter = now_local.replace(
                        second=0, microsecond=0
                    ) + timedelta(minutes=minutes_to_next_quarter)
                    if next_quarter.date() == today:
                        initial["start"] = next_quarter

    return initial


def create_appointment(form, created_by: User) -> Appointment:
    """Enregistre un rendez-vous en protégeant contre les chevauchements simultanés."""
    try:
        with transaction.atomic():
            appointment = form.save(commit=False)
            appointment.created_by = created_by
            appointment.save()
            log(created_by, AuditLog.Action.APPOINTMENT_CREATED, appointment)
            return appointment
    except IntegrityError as exc:
        if _is_overlap_integrity_error(exc):
            raise ValidationError(OVERLAP_ERROR_MESSAGE) from exc
        raise


def get_dashboard_appointments(today: date, user: User) -> list[Appointment]:
    """Retourne les RDV du jour plus tout RDV resté IN_TREATMENT ou AWAITING_PAYMENT.

    N'expose aucune note clinique ni antécédent médical ; allergies chargées uniquement
    pour le dentiste (alerte du patient en cours).
    """
    tz = timezone.get_current_timezone()
    day_start = timezone.make_aware(datetime.combine(today, time.min), tz)
    day_end = timezone.make_aware(
        datetime.combine(today + timedelta(days=1), time.min), tz
    )

    fields = [
        "id",
        "start",
        "end",
        "reason",
        "status",
        "patient_id",
        "patient__id",
        "patient__first_name",
        "patient__last_name",
        "patient__is_archived",
        "dentist_id",
        "dentist__id",
        "dentist__first_name",
        "dentist__last_name",
        "dentist__username",
    ]
    if getattr(user, "role", "") == User.Role.DENTIST:
        fields.append("patient__allergies")

    queryset = (
        Appointment.objects.select_related("patient", "dentist")
        .filter(
            Q(start__gte=day_start, start__lt=day_end)
            | Q(status__in=AGENDA_LOCKED_STATUSES)
        )
        .only(*fields)
        .order_by("start", "id")
    )

    appointments = list(queryset)
    for appointment in appointments:
        appointment.is_previous_day = (
            timezone.localtime(appointment.start, tz).date() != today
        )
    return appointments


def update_appointment(form, user: User) -> Appointment:
    """Met à jour un rendez-vous en protégeant contre les chevauchements simultanés."""
    try:
        with transaction.atomic():
            if form.instance.pk is not None:
                locked = Appointment.objects.select_for_update(of=("self",)).get(
                    pk=form.instance.pk
                )
                if locked.status in AGENDA_LOCKED_STATUSES:
                    raise ValidationError(AGENDA_LOCKED_EDIT_MESSAGE)
            appointment = form.save()
            log(user, AuditLog.Action.APPOINTMENT_UPDATED, appointment)
            return appointment
    except IntegrityError as exc:
        if _is_overlap_integrity_error(exc):
            raise ValidationError(OVERLAP_ERROR_MESSAGE) from exc
        raise


def update_appointment_status(
    appointment: Appointment, new_status: str, user: User
) -> Appointment:
    """Met à jour le statut d'un rendez-vous depuis l'agenda.

    Refuse d'entrer ou de quitter IN_TREATMENT et AWAITING_PAYMENT, et empêche
    une réactivation sur un créneau occupé.
    """
    if new_status not in Appointment.Status.values:
        raise ValidationError("Statut de rendez-vous invalide.")

    try:
        with transaction.atomic():
            locked = Appointment.objects.select_for_update(of=("self",)).get(
                pk=appointment.pk
            )
            previous_status = locked.status
            if previous_status in AGENDA_LOCKED_STATUSES:
                raise ValidationError(AGENDA_LOCKED_STATUS_MESSAGE)
            if new_status in AGENDA_LOCKED_STATUSES:
                raise ValidationError(AGENDA_FORBIDDEN_TARGET_STATUS_MESSAGE)
            if new_status == previous_status:
                appointment.status = previous_status
                return appointment

            is_reactivation = (
                previous_status == Appointment.Status.CANCELLED
                and new_status != Appointment.Status.CANCELLED
            )
            if is_reactivation:
                has_conflict = (
                    Appointment.objects.filter(
                        dentist_id=locked.dentist_id,
                        start__lt=locked.end,
                        end__gt=locked.start,
                    )
                    .exclude(status=Appointment.Status.CANCELLED)
                    .exclude(pk=locked.pk)
                    .exists()
                )
                if has_conflict:
                    raise ValidationError(REACTIVATION_OVERLAP_ERROR_MESSAGE)

            locked.status = new_status
            locked.save(update_fields=["status"])
            log(user, AuditLog.Action.APPOINTMENT_STATUS_CHANGED, locked)
            appointment.status = new_status
            return appointment
    except IntegrityError as exc:
        if _is_overlap_integrity_error(exc):
            raise ValidationError(REACTIVATION_OVERLAP_ERROR_MESSAGE) from exc
        raise


def transition_appointment_status(
    appointment_id: int, target_status: str, user: User
) -> Appointment:
    """Effectue une transition contrôlée du flux cabinet avec verrous et audit.

    Ordre constant des verrous : User puis Appointment (of=("self",)) afin d'éviter
    les deadlocks et d'assurer l'unicité d'un patient IN_TREATMENT par dentiste.
    """
    valid_targets = {value for value, _ in FLOW_TARGET_STATUS_CHOICES}
    if target_status not in valid_targets:
        raise ValidationError(INVALID_TRANSITION_MESSAGE)

    try:
        with transaction.atomic():
            locked = None
            for _ in range(3):
                dentist_id = (
                    Appointment.objects.filter(pk=appointment_id)
                    .values_list("dentist_id", flat=True)
                    .first()
                )
                if dentist_id is None:
                    raise Appointment.DoesNotExist("Rendez-vous introuvable.")
                User.objects.select_for_update().get(pk=dentist_id)
                candidate = (
                    Appointment.objects.select_for_update(of=("self",))
                    .select_related("patient", "dentist")
                    .only(
                        "id",
                        "status",
                        "dentist_id",
                        "patient_id",
                        "patient__id",
                        "patient__first_name",
                        "patient__last_name",
                        "dentist__id",
                        "dentist__username",
                    )
                    .get(pk=appointment_id)
                )
                if candidate.dentist_id == dentist_id:
                    locked = candidate
                    break
            if locked is None:
                raise ValidationError(
                    "Le rendez-vous a été modifié simultanément. Veuillez réessayer."
                )

            _check_transition_permission(user, locked, target_status)

            if (locked.status, target_status) not in FLOW_ALLOWED_TRANSITIONS:
                raise ValidationError(INVALID_TRANSITION_MESSAGE)

            if target_status == Appointment.Status.IN_TREATMENT:
                has_in_treatment = (
                    Appointment.objects.filter(
                        dentist_id=locked.dentist_id,
                        status=Appointment.Status.IN_TREATMENT,
                    )
                    .exclude(pk=locked.pk)
                    .exists()
                )
                if has_in_treatment:
                    raise ValidationError(IN_TREATMENT_CONFLICT_MESSAGE)

            locked.status = target_status
            locked.save(update_fields=["status"])
            log(user, AuditLog.Action.APPOINTMENT_STATUS_CHANGED, locked)
            return locked
    except IntegrityError as exc:
        if _is_in_treatment_integrity_error(exc):
            raise ValidationError(IN_TREATMENT_CONFLICT_MESSAGE) from exc
        raise
