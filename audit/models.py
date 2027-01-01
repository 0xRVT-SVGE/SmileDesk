from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    class Action(models.TextChoices):
        PATIENT_CREATED = "PATIENT_CREATED", "Patient créé"
        PATIENT_UPDATED = "PATIENT_UPDATED", "Patient modifié"
        PATIENT_ARCHIVED = "PATIENT_ARCHIVED", "Patient archivé"
        PATIENT_UNARCHIVED = "PATIENT_UNARCHIVED", "Patient désarchivé"
        ACT_CREATED = "ACT_CREATED", "Acte créé"
        ACT_CANCELLED = "ACT_CANCELLED", "Acte annulé"
        PAYMENT_CREATED = "PAYMENT_CREATED", "Paiement créé"
        PAYMENT_CANCELLED = "PAYMENT_CANCELLED", "Paiement annulé"
        APPOINTMENT_CREATED = "APPOINTMENT_CREATED", "Rendez-vous créé"
        APPOINTMENT_UPDATED = "APPOINTMENT_UPDATED", "Rendez-vous modifié"
        APPOINTMENT_STATUS_CHANGED = (
            "APPOINTMENT_STATUS_CHANGED",
            "Statut de rendez-vous changé",
        )

    class ObjectType(models.TextChoices):
        PATIENT = "PATIENT", "Patient"
        PERFORMED_ACT = "PERFORMED_ACT", "Acte réalisé"
        PAYMENT = "PAYMENT", "Paiement"
        APPOINTMENT = "APPOINTMENT", "Rendez-vous"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="audit_logs",
        verbose_name="utilisateur",
    )
    action = models.CharField(
        "action",
        max_length=40,
        choices=Action.choices,
    )
    object_type = models.CharField(
        "type d'objet",
        max_length=40,
        choices=ObjectType.choices,
    )
    object_id = models.PositiveBigIntegerField("ID d'objet")
    created_at = models.DateTimeField("date", auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "entrée d'audit"
        verbose_name_plural = "journal d'audit"
        indexes = [
            models.Index(fields=["object_type", "object_id"]),
        ]

    def __str__(self) -> str:
        return f"{self.get_action_display()} ({self.object_type} #{self.object_id})"
