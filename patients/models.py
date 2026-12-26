from django.db import models


class Patient(models.Model):
    last_name = models.CharField("nom", max_length=100)
    first_name = models.CharField("prénom", max_length=100)
    phone = models.CharField("téléphone", max_length=30)
    birth_date = models.DateField("date de naissance", null=True, blank=True)
    allergies = models.TextField("allergies", blank=True, default="")
    medical_history = models.TextField("antécédents médicaux", blank=True, default="")
    consent_date = models.DateField("date de consentement", null=True, blank=True)
    is_archived = models.BooleanField("archivé", default=False)
    created_at = models.DateTimeField("créé le", auto_now_add=True)

    class Meta:
        ordering = ["last_name", "first_name", "id"]
        verbose_name = "patient"
        verbose_name_plural = "patients"

    def __str__(self) -> str:
        return f"{self.last_name} {self.first_name}"
