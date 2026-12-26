from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from accounts.models import User

FDI_TOOTH_NUMBERS = tuple(
    str(num)
    for start, stop in (
        (11, 19),
        (21, 29),
        (31, 39),
        (41, 49),
        (51, 56),
        (61, 66),
        (71, 76),
        (81, 86),
    )
    for num in range(start, stop)
)
FDI_TOOTH_CHOICES = tuple((num, num) for num in FDI_TOOTH_NUMBERS)


class ActType(models.Model):
    label = models.CharField("libellé", max_length=150, unique=True)
    default_price = models.DecimalField(
        "tarif par défaut",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    is_active = models.BooleanField("actif", default=True)

    class Meta:
        ordering = ["label"]
        verbose_name = "type d'acte"
        verbose_name_plural = "types d'actes"
        constraints = [
            models.CheckConstraint(
                condition=Q(default_price__gte=0),
                name="act_type_default_price_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return self.label


class PerformedAct(models.Model):
    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="performed_acts",
        verbose_name="patient",
    )
    dentist = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        limit_choices_to={"role": User.Role.DENTIST},
        related_name="performed_acts",
        verbose_name="dentiste",
    )
    act_type = models.ForeignKey(
        ActType,
        on_delete=models.PROTECT,
        related_name="performed_acts",
        verbose_name="type d'acte",
    )
    date = models.DateField("date", default=timezone.localdate)
    tooth = models.CharField(
        "dent (FDI)",
        max_length=2,
        choices=FDI_TOOTH_CHOICES,
        blank=True,
        default="",
    )
    price = models.DecimalField(
        "tarif",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    clinical_note = models.TextField("note clinique", blank=True, default="")
    cancelled_at = models.DateTimeField("annulé le", null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cancelled_acts",
        verbose_name="annulé par",
    )
    cancel_reason = models.TextField("motif d'annulation", blank=True, default="")

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "acte réalisé"
        verbose_name_plural = "actes réalisés"
        constraints = [
            models.CheckConstraint(
                condition=Q(price__gte=0),
                name="performed_act_price_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(tooth="") | Q(tooth__in=FDI_TOOTH_NUMBERS),
                name="performed_act_valid_fdi_tooth",
            ),
        ]

    @property
    def is_cancelled(self) -> bool:
        return self.cancelled_at is not None

    def clean(self) -> None:
        super().clean()
        errors = {}

        if self.dentist_id and self.dentist.role != User.Role.DENTIST:
            errors["dentist"] = "Le praticien doit avoir le rôle dentiste."

        has_reason = bool(self.cancel_reason.strip())
        if self.cancelled_at is not None:
            if self.cancelled_by_id is None:
                errors["cancelled_by"] = (
                    "L'auteur de l'annulation est requis lorsque l'acte est annulé."
                )
            if not has_reason:
                errors["cancel_reason"] = (
                    "Le motif d'annulation est requis lorsque l'acte est annulé."
                )
        else:
            if self.cancelled_by_id is not None:
                errors["cancelled_by"] = (
                    "Renseigner la date d'annulation pour indiquer qui a annulé l'acte."
                )
            if has_reason:
                errors["cancel_reason"] = (
                    "Renseigner la date d'annulation pour indiquer un motif."
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self) -> str:
        return f"{self.act_type} - {self.patient} ({self.date})"
