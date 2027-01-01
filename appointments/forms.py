from datetime import timedelta, timezone as dt_timezone

from django import forms
from django.db.models import Q
from django.utils import timezone

from patients.models import Patient

from .models import Appointment
from .services import (
    AGENDA_FORBIDDEN_TARGET_STATUS_MESSAGE,
    AGENDA_LOCKED_STATUSES,
    AGENDA_STATUS_CHOICES,
    FLOW_TARGET_STATUS_CHOICES,
    INVALID_TRANSITION_MESSAGE,
    MAX_AGENDA_YEAR,
    MIN_AGENDA_YEAR,
    OVERLAP_ERROR_MESSAGE,
    PAST_APPOINTMENT_ERROR_MESSAGE,
    PAST_APPOINTMENT_GRACE_MINUTES,
    get_dentists,
)


def _truncate_to_minute(value):
    return value.astimezone(dt_timezone.utc).replace(second=0, microsecond=0)


class AppointmentForm(forms.ModelForm):
    duration = forms.IntegerField(
        label="Durée (minutes)",
        min_value=1,
        max_value=480,
        initial=30,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "min": "1", "max": "480"}
        ),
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
        self._original_start = self.instance.start if self.instance.pk else None
        if self.instance.pk and self.instance.patient_id:
            self.fields["patient"].queryset = Patient.objects.filter(
                Q(is_archived=False) | Q(pk=self.instance.patient_id)
            )
        else:
            self.fields["patient"].queryset = Patient.objects.filter(is_archived=False)
        self.fields["patient"].empty_label = "— Choisir un patient —"
        include_dentist_id = (
            self.instance.dentist_id
            if self.instance.pk and self.instance.dentist_id
            else None
        )
        self.fields["dentist"].queryset = get_dentists(
            include_dentist_id=include_dentist_id
        )
        self.fields["dentist"].empty_label = "— Choisir un dentiste —"
        self.fields["start"].input_formats = [
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%d %H:%M",
            "%Y-%m-%d %H:%M:%S",
        ]
        if not self.instance.pk:
            min_start = timezone.localtime(
                timezone.now() - timedelta(minutes=PAST_APPOINTMENT_GRACE_MINUTES)
            )
            self.fields["start"].widget.attrs["min"] = min_start.strftime(
                "%Y-%m-%dT%H:%M"
            )
        if self.instance.pk and self.instance.start and self.instance.end:
            duration_minutes = int(
                (self.instance.end - self.instance.start).total_seconds() // 60
            )
            if duration_minutes >= 1:
                self.initial.setdefault("duration", duration_minutes)

    def clean_start(self):
        start = self.cleaned_data.get("start")
        if start is None:
            return start

        if not (MIN_AGENDA_YEAR <= start.year <= MAX_AGENDA_YEAR):
            raise forms.ValidationError(
                f"La date du rendez-vous doit être comprise entre {MIN_AGENDA_YEAR} et {MAX_AGENDA_YEAR}."
            )

        start_changed = self._original_start is None or (
            _truncate_to_minute(start) != _truncate_to_minute(self._original_start)
        )
        if start_changed:
            min_start = timezone.now() - timedelta(
                minutes=PAST_APPOINTMENT_GRACE_MINUTES
            )
            if start < min_start:
                raise forms.ValidationError(PAST_APPOINTMENT_ERROR_MESSAGE)

        return start

    def clean(self):
        cleaned_data = super().clean()
        dentist = cleaned_data.get("dentist")
        start = cleaned_data.get("start")
        duration = cleaned_data.get("duration")

        if not start or not duration:
            self.instance.end = None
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
        choices=AGENDA_STATUS_CHOICES,
        error_messages={"invalid_choice": "Statut de rendez-vous invalide."},
    )

    def clean_status(self):
        value = self.cleaned_data.get("status")
        if value in AGENDA_LOCKED_STATUSES:
            raise forms.ValidationError(AGENDA_FORBIDDEN_TARGET_STATUS_MESSAGE)
        return value


class AppointmentTransitionForm(forms.Form):
    status = forms.ChoiceField(
        label="Statut",
        choices=FLOW_TARGET_STATUS_CHOICES,
        error_messages={"invalid_choice": INVALID_TRANSITION_MESSAGE},
    )