from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from accounts.models import User


class Payment(models.Model):
    class Method(models.TextChoices):
        CASH = "CASH", "Espèces"
        CARD = "CARD", "Carte (CIB/Edahabia)"
        OTHER = "OTHER", "Autre"

    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name="patient",
    )
    amount = models.DecimalField(
        "montant",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    method = models.CharField(
        "mode de paiement",
        max_length=10,
        choices=Method.choices,
    )
    paid_at = models.DateTimeField("payé le", default=timezone.now)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="received_payments",
        verbose_name="encaissé par",
    )
    cancelled_at = models.DateTimeField("annulé le", null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cancelled_payments",
        verbose_name="annulé par",
    )
    cancel_reason = models.TextField("motif d'annulation", blank=True, default="")

    class Meta:
        ordering = ["-paid_at", "-id"]
        verbose_name = "paiement"
        verbose_name_plural = "paiements"
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="payment_amount_positive",
            ),
        ]

    @property
    def is_cancelled(self) -> bool:
        return self.cancelled_at is not None

    def clean(self) -> None:
        super().clean()
        errors = {}

        if self.received_by_id and self.received_by.role not in (
            User.Role.DENTIST,
            User.Role.SECRETARY,
        ):
            errors["received_by"] = (
                "Le paiement doit être encaissé par un dentiste ou une secrétaire."
            )

        has_reason = bool(self.cancel_reason.strip())
        if self.cancelled_at is not None:
            if self.cancelled_by_id is None:
                errors["cancelled_by"] = (
                    "L'auteur de l'annulation est requis lorsque le paiement est annulé."
                )
            if not has_reason:
                errors["cancel_reason"] = (
                    "Le motif d'annulation est requis lorsque le paiement est annulé."
                )
        else:
            if self.cancelled_by_id is not None:
                errors["cancelled_by"] = (
                    "Renseigner la date d'annulation pour indiquer qui a annulé le paiement."
                )
            if has_reason:
                errors["cancel_reason"] = (
                    "Renseigner la date d'annulation pour indiquer un motif."
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self) -> str:
        paid_date = (
            timezone.localtime(self.paid_at).strftime("%d/%m/%Y")
            if self.paid_at
            else "—"
        )
        return f"{self.amount} DA - {self.patient} ({paid_date})"
