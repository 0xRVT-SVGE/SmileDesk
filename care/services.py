from accounts.models import User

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
        acts = queryset.select_related("act_type", "dentist")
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
        }
        for row in rows
    ]
