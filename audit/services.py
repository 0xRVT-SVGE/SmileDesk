from .models import AuditLog

_OBJECT_TYPE_BY_MODEL_LABEL = {
    "patients.patient": AuditLog.ObjectType.PATIENT,
    "care.performedact": AuditLog.ObjectType.PERFORMED_ACT,
    "payments.payment": AuditLog.ObjectType.PAYMENT,
    "appointments.appointment": AuditLog.ObjectType.APPOINTMENT,
}


def log(user, action: str, obj) -> AuditLog:
    """Enregistre une entrée d'audit sans donnée médicale, note ni motif."""
    model_label = obj._meta.label_lower
    object_type = _OBJECT_TYPE_BY_MODEL_LABEL.get(model_label)
    if object_type is None:
        raise ValueError(f"Type d'objet non audité : {model_label}")
    if obj.pk is None:
        raise ValueError("L'objet audité doit être enregistré (id manquant).")

    entry = AuditLog(
        user=user,
        action=action,
        object_type=object_type,
        object_id=obj.pk,
    )
    entry.full_clean()
    entry.save()
    return entry
