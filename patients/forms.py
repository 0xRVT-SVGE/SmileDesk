from django import forms
from django.utils import timezone

from .models import Patient


class PatientForm(forms.ModelForm):
    """Formulaire patient commun (secrétaire : sans données médicales)."""

    class Meta:
        model = Patient
        fields = [
            "last_name",
            "first_name",
            "phone",
            "birth_date",
            "consent_date",
        ]
        widgets = {
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "birth_date": forms.DateInput(
                attrs={"type": "date", "class": "form-control"},
                format="%Y-%m-%d",
            ),
            "consent_date": forms.DateInput(
                attrs={"type": "date", "class": "form-control"},
                format="%Y-%m-%d",
            ),
        }

    def clean_birth_date(self):
        birth_date = self.cleaned_data.get("birth_date")
        if birth_date and birth_date > timezone.localdate():
            raise forms.ValidationError(
                "La date de naissance ne peut pas être dans le futur."
            )
        return birth_date

    def clean_consent_date(self):
        consent_date = self.cleaned_data.get("consent_date")
        if consent_date and consent_date > timezone.localdate():
            raise forms.ValidationError(
                "La date de consentement ne peut pas être dans le futur."
            )
        return consent_date


class DentistPatientForm(PatientForm):
    """Formulaire patient complet réservé au dentiste."""

    class Meta(PatientForm.Meta):
        fields = PatientForm.Meta.fields + ["allergies", "medical_history"]
        widgets = {
            **PatientForm.Meta.widgets,
            "allergies": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "medical_history": forms.Textarea(
                attrs={"class": "form-control", "rows": 3}
            ),
        }
