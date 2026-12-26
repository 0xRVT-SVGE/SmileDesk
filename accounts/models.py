from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        DENTIST = "DENTIST", "Dentiste"
        SECRETARY = "SECRETARY", "Secrétaire"

    role = models.CharField(
        "rôle",
        max_length=20,
        choices=Role.choices,
        blank=True,
        default="",
    )
