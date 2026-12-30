from decimal import Decimal

from django import forms

from .models import Payment


class PaymentForm(forms.ModelForm):
    """Formulaire d'enregistrement d'un paiement."""

    amount = forms.DecimalField(
        label="Montant (DA)",
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
        error_messages={
            "min_value": "Le montant doit être strictement positif.",
        },
        widget=forms.NumberInput(
            attrs={"class": "form-control", "step": "0.01", "min": "0.01"}
        ),
    )

    class Meta:
        model = Payment
        fields = ["amount", "method"]
        widgets = {
            "method": forms.Select(attrs={"class": "form-select"}),
        }


CANCEL_PAYMENT_REASON_CHOICES = [
    ("Erreur de saisie", "Erreur de saisie"),
    ("Erreur de montant", "Erreur de montant"),
    ("Erreur de mode de paiement", "Erreur de mode de paiement"),
    ("Doublon", "Doublon"),
    ("Remboursement", "Remboursement"),
    ("Autre motif administratif", "Autre motif administratif"),
]


class CancelPaymentForm(forms.Form):
    """Formulaire d'annulation d'un paiement avec motif administratif prédéfini."""

    reason = forms.ChoiceField(
        label="Motif d'annulation",
        required=True,
        choices=[("", "— Choisir un motif —"), *CANCEL_PAYMENT_REASON_CHOICES],
        widget=forms.Select(
            attrs={"class": "form-select", "required": "required"}
        ),
        error_messages={
            "required": "Le motif d'annulation est obligatoire.",
            "invalid_choice": "Veuillez choisir un motif d'annulation valide.",
        },
    )
