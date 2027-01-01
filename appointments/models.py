from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import (
    DateTimeRangeField,
    RangeBoundary,
    RangeOperators,
)
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Func, Q
from django.utils import timezone

from accounts.models import User


class TsTzRange(Func):
    function = "TSTZRANGE"
    output_field = DateTimeRangeField()


class Appointment(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = "SCHEDULED", "Planifié"
        ARRIVED = "ARRIVED", "Arrivé"
        IN_TREATMENT = "IN_TREATMENT", "En soins"
        AWAITING_PAYMENT = "AWAITING_PAYMENT", "Attente de paiement"
        DONE = "DONE", "Terminé"
        ABSENT = "ABSENT", "Absent"
        CANCELLED = "CANCELLED", "Annulé"

    patient = models.ForeignKey(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="appointments",
        verbose_name="patient",
    )
    dentist = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        limit_choices_to={"role": User.Role.DENTIST},
        related_name="appointments",
        verbose_name="dentiste",
    )
    start = models.DateTimeField("début")
    end = models.DateTimeField("fin")
    reason = models.CharField("motif", max_length=255, blank=True, default="")
    status = models.CharField(
        "statut",
        max_length=20,
        choices=Status.choices,
        default=Status.SCHEDULED,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_appointments",
        verbose_name="créé par",
    )

    class Meta:
        ordering = ["start", "id"]
        verbose_name = "rendez-vous"
        verbose_name_plural = "rendez-vous"
        constraints = [
            models.CheckConstraint(
                condition=Q(end__gt=F("start")),
                name="appointment_end_after_start",
            ),
            ExclusionConstraint(
                name="appointment_no_overlap_per_dentist",
                expressions=[
                    (
                        TsTzRange(
                            "start",
                            "end",
                            RangeBoundary(inclusive_lower=True, inclusive_upper=False),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                    ("dentist", RangeOperators.EQUAL),
                ],
                condition=~Q(status="CANCELLED"),
            ),
            models.UniqueConstraint(
                fields=["dentist"],
                condition=Q(status="IN_TREATMENT"),
                name="appointment_one_in_treatment_per_dentist",
            ),
        ]

    def clean(self) -> None:
        super().clean()
        errors = {}

        if self.dentist_id and self.dentist.role != User.Role.DENTIST:
            errors["dentist"] = "Le praticien doit avoir le rôle dentiste."

        if self.start and self.end and self.end <= self.start:
            errors["end"] = "La date de fin doit être postérieure à la date de début."

        if errors:
            raise ValidationError(errors)

    def __str__(self) -> str:
        start_label = (
            timezone.localtime(self.start).strftime("%d/%m/%Y %H:%M")
            if self.start
            else "—"
        )
        return f"{start_label} - {self.patient}"
