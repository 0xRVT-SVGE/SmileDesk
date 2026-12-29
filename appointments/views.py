from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from accounts.decorators import role_required
from accounts.models import User

from .forms import AppointmentForm
from .services import (
    create_appointment,
    get_day_appointments,
    get_dentists,
    parse_agenda_date,
)


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_GET
def appointment_list(request):
    selected_date, is_invalid_date = parse_agenda_date(request.GET.get("date"))
    if is_invalid_date:
        messages.warning(
            request,
            "Date invalide. Affichage de la journée d'aujourd'hui.",
        )

    dentists = get_dentists()
    raw_dentist = request.GET.get("dentist", "").strip()
    selected_dentist = None
    if raw_dentist.isdigit():
        selected_dentist = dentists.filter(pk=int(raw_dentist)).first()

    appointments = get_day_appointments(selected_date, selected_dentist)
    today = timezone.localdate()

    return render(
        request,
        "appointments/appointment_list.html",
        {
            "appointments": appointments,
            "selected_date": selected_date,
            "prev_date": selected_date - timedelta(days=1),
            "next_date": selected_date + timedelta(days=1),
            "today": today,
            "dentists": dentists,
            "selected_dentist_id": selected_dentist.pk if selected_dentist else None,
        },
    )


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_http_methods(["GET", "POST"])
def appointment_create(request):
    if request.method == "POST":
        form = AppointmentForm(request.POST)
        if form.is_valid():
            try:
                appointment = create_appointment(form, request.user)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                appt_date = timezone.localtime(appointment.start).date().isoformat()
                messages.success(request, "Le rendez-vous a été enregistré.")
                return redirect(f"{reverse('appointments:list')}?date={appt_date}")
    else:
        form = AppointmentForm()

    return render(
        request,
        "appointments/appointment_form.html",
        {"form": form, "is_edit": False},
    )
