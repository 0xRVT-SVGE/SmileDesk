from datetime import timedelta

from django import forms
from django.db.models import Q

from patients.models import Patient

from .models import Appointment
from .services import OVERLAP_ERROR_MESSAGE, get_dentists


class AppointmentForm(forms.ModelForm):
    duration = forms.IntegerField(
        label="Durée (minutes)",
        min_value=1,
        initial=30,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "1"}),
    )

    class Meta:
        model = Appointment
        fields = ["patient", "dentist", "start", "reason"]
        widgets = {
            "patient": forms.Select(attrs={"class": "form-select"}),
            "dentist": forms.Select(attrs={"class": "form-select"}),
            "start": forms.DateTimeInput(
                attrs={"type": "datetime-local", "class": "form-control"},
                format="%Y-%m-%dT%H:%M",
            ),
            "reason": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.patient_id:
            self.fields["patient"].queryset = Patient.objects.filter(
                Q(is_archived=False) | Q(pk=self.instance.patient_id)
            )
        else:
            self.fields["patient"].queryset = Patient.objects.filter(is_archived=False)
        self.fields["patient"].empty_label = "— Choisir un patient —"
        self.fields["dentist"].queryset = get_dentists()
        self.fields["dentist"].empty_label = "— Choisir un dentiste —"
        self.fields["start"].input_formats = [
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d %H:%M:%S",
        ]
        if self.instance.pk and self.instance.start and self.instance.end:
            duration_minutes = int(
                (self.instance.end - self.instance.start).total_seconds() // 60
            )
            if duration_minutes >= 1:
                self.initial.setdefault("duration", duration_minutes)

    def clean(self):
        cleaned_data = super().clean()
        dentist = cleaned_data.get("dentist")
        start = cleaned_data.get("start")
        duration = cleaned_data.get("duration")

        if not start or not duration:
            return cleaned_data

        end = start + timedelta(minutes=duration)
        cleaned_data["end"] = end
        self.instance.end = end

        is_cancelled = (
            self.instance.pk is not None
            and self.instance.status == Appointment.Status.CANCELLED
        )
        if dentist and not is_cancelled:
            conflicts = Appointment.objects.filter(
                dentist=dentist,
                start__lt=end,
                end__gt=start,
            ).exclude(status=Appointment.Status.CANCELLED)

            if self.instance.pk:
                conflicts = conflicts.exclude(pk=self.instance.pk)

            if conflicts.exists():
                raise forms.ValidationError(OVERLAP_ERROR_MESSAGE)

        return cleaned_data

    def save(self, commit=True):
        appointment = super().save(commit=False)
        appointment.end = self.cleaned_data["end"]
        if commit:
            appointment.save()
        return appointment


class AppointmentStatusForm(forms.Form):
    status = forms.ChoiceField(
        label="Statut",
        choices=Appointment.Status.choices,
        error_messages={"invalid_choice": "Statut de rendez-vous invalide."},
    )