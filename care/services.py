from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from audit.services import log

from .models import PerformedAct


def _format_dentist_name(first_name: str, last_name: str, username: str) -> str:
    full_name = f"{first_name} {last_name}".strip()
    return full_name or username


def get_patient_acts(patient, user) -> list[dict]:
    """Retourne les actes d'un patient adaptés au rôle de l'utilisateur.

    La note clinique n'est ni sélectionnée en base ni présente dans le contexte
    lorsque l'utilisateur n'a pas le rôle DENTIST.
    """
    is_dentist = getattr(user, "role", "") == User.Role.DENTIST
    queryset = PerformedAct.objects.filter(patient=patient).order_by("-date", "-id")

    if is_dentist:
        acts = queryset.select_related("act_type", "dentist", "cancelled_by")
        return [
            {
                "id": act.id,
                "date": act.date,
                "act_type_label": act.act_type.label,
                "tooth": act.tooth,
                "dentist_name": _format_dentist_name(
                    act.dentist.first_name,
                    act.dentist.last_name,
                    act.dentist.username,
                ),
                "price": act.price,
                "is_cancelled": act.is_cancelled,
                "cancelled_at": act.cancelled_at,
                "cancelled_by_name": (
                    _format_dentist_name(
                        act.cancelled_by.first_name,
                        act.cancelled_by.last_name,
                        act.cancelled_by.username,
                    )
                    if act.cancelled_by_id
                    else ""
                ),
                "cancel_reason": act.cancel_reason,
                "clinical_note": act.clinical_note,
            }
            for act in acts
        ]

    rows = queryset.values(
        "id",
        "date",
        "act_type__label",
        "tooth",
        "dentist__first_name",
        "dentist__last_name",
        "dentist__username",
        "price",
        "cancelled_at",
        "cancelled_by__first_name",
        "cancelled_by__last_name",
        "cancelled_by__username",
        "cancel_reason",
    )
    return [
        {
            "id": row["id"],
            "date": row["date"],
            "act_type_label": row["act_type__label"],
            "tooth": row["tooth"],
            "dentist_name": _format_dentist_name(
                row["dentist__first_name"],
                row["dentist__last_name"],
                row["dentist__username"],
            ),
            "price": row["price"],
            "is_cancelled": row["cancelled_at"] is not None,
            "cancelled_at": row["cancelled_at"],
            "cancelled_by_name": (
                _format_dentist_name(
                    row["cancelled_by__first_name"] or "",
                    row["cancelled_by__last_name"] or "",
                    row["cancelled_by__username"] or "",
                )
                if row["cancelled_at"] is not None
                else ""
            ),
            "cancel_reason": row["cancel_reason"],
        }
        for row in rows
    ]


def create_performed_act(
    *,
    patient,
    dentist,
    act_type,
    date,
    tooth="",
    price=None,
    clinical_note="",
) -> PerformedAct:
    """Enregistre un acte réalisé avec prix figé depuis le catalogue si vide."""
    if getattr(dentist, "role", "") != User.Role.DENTIST:
        raise ValidationError({"dentist": "Seul un dentiste peut enregistrer un acte."})
    if patient.is_archived:
        raise ValidationError("Impossible d'ajouter un acte à un patient archivé.")
    if not act_type.is_active:
        raise ValidationError({"act_type": "Ce type d'acte est inactif."})
    if date and date > timezone.localdate():
        raise ValidationError(
            {"date": "La date de l'acte ne peut pas être dans le futur."}
        )

    resolved_price = act_type.default_price if price is None else price
    act = PerformedAct(
        patient=patient,
        dentist=dentist,
        act_type=act_type,
        date=date,
        tooth=tooth or "",
        price=resolved_price,
        clinical_note=clinical_note or "",
    )
    act.full_clean()
    with transaction.atomic():
        act.save()
        log(dentist, AuditLog.Action.ACT_CREATED, act)
    return act


def cancel_performed_act(*, act_id: int, user, reason: str) -> PerformedAct:
    """Annule un acte réalisé avec motif obligatoire, auteur et date."""
    if getattr(user, "role", "") != User.Role.DENTIST:
        raise ValidationError("Seul un dentiste peut annuler un acte.")

    cleaned_reason = (reason or "").strip()
    if not cleaned_reason:
        raise ValidationError(
            {"cancel_reason": "Le motif d'annulation est obligatoire."}
        )

    with transaction.atomic():
        act = (
            PerformedAct.objects.select_for_update(of=("self",))
            .select_related("patient")
            .get(pk=act_id, patient__is_archived=False)
        )
        if act.is_cancelled:
            raise ValidationError("Cet acte est déjà annulé.")

        act.cancelled_at = timezone.now()
        act.cancelled_by = user
        act.cancel_reason = cleaned_reason
        act.full_clean()
        act.save(update_fields=["cancelled_at", "cancelled_by", "cancel_reason"])
        log(user, AuditLog.Action.ACT_CANCELLED, act)
        return act
