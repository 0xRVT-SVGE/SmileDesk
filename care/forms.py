from decimal import Decimal

from django import forms
from django.utils import timezone

from .models import FDI_TOOTH_CHOICES, ActType, PerformedAct


class PerformedActForm(forms.ModelForm):
    """Formulaire de saisie d'un acte réalisé (réservé au dentiste)."""

    price = forms.DecimalField(
        label="Tarif (DA)",
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.00"),
        required=False,
        help_text="Laisser vide pour appliquer le tarif du catalogue.",
        widget=forms.NumberInput(
            attrs={"class": "form-control", "step": "0.01", "min": "0"}
        ),
    )

    class Meta:
        model = PerformedAct
        fields = ["act_type", "date", "tooth", "price", "clinical_note"]
        widgets = {
            "act_type": forms.Select(attrs={"class": "form-select"}),
            "date": forms.DateInput(
                attrs={"type": "date", "class": "form-control"},
                format="%Y-%m-%d",
            ),
            "tooth": forms.Select(
                choices=[("", "—"), *FDI_TOOTH_CHOICES],
                attrs={"class": "form-select"},
            ),
            "clinical_note": forms.Textarea(
                attrs={"class": "form-control", "rows": 3}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["act_type"].queryset = ActType.objects.filter(is_active=True)
        self.fields["act_type"].empty_label = "— Choisir un acte —"
        if not self.is_bound and not self.initial.get("date"):
            self.initial["date"] = timezone.localdate()

    def clean_date(self):
        act_date = self.cleaned_data.get("date")
        if act_date and act_date > timezone.localdate():
            raise forms.ValidationError(
                "La date de l'acte ne peut pas être dans le futur."
            )
        return act_date


CANCEL_ACT_REASON_CHOICES = [
    ("Erreur de saisie", "Erreur de saisie"),
    ("Doublon", "Doublon"),
    ("Acte non réalisé", "Acte non réalisé"),
    ("Changement de plan de traitement", "Changement de plan de traitement"),
    ("Autre motif administratif", "Autre motif administratif"),
]


class CancelActForm(forms.Form):
    """Formulaire d'annulation d'un acte réalisé avec motif administratif prédéfini."""

    reason = forms.ChoiceField(
        label="Motif d'annulation",
        required=True,
        choices=[("", "— Choisir un motif —"), *CANCEL_ACT_REASON_CHOICES],
        widget=forms.Select(
            attrs={"class": "form-select", "required": "required"}
        ),
        error_messages={
            "required": "Le motif d'annulation est obligatoire.",
            "invalid_choice": "Veuillez choisir un motif d'annulation valide.",
        },
    )
