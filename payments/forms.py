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


class CancelPaymentForm(forms.Form):
    """Formulaire d'annulation d'un paiement avec motif obligatoire."""

    reason = forms.CharField(
        label="Motif d'annulation",
        required=True,
        strip=True,
        widget=forms.Textarea(
            attrs={"class": "form-control", "rows": 3, "required": "required"}
        ),
        error_messages={
            "required": "Le motif d'annulation est obligatoire.",
        },
    )
