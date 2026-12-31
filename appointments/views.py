from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.decorators import role_required
from accounts.models import User

from .forms import AppointmentForm, AppointmentStatusForm
from .models import Appointment
from .services import (
    build_whatsapp_reminder_url,
    create_appointment,
    get_appointment_initial,
    get_day_appointments,
    get_dentists,
    get_week_appointments,
    get_week_bounds,
    parse_agenda_date,
    parse_agenda_view,
    update_appointment,
    update_appointment_status,
)


def _redirect_to_appointment_day(appointment: Appointment):
    appt_date = timezone.localtime(appointment.start).date().isoformat()
    return redirect(f"{reverse('appointments:list')}?date={appt_date}")


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_GET
def appointment_list(request):
    selected_date, is_invalid_date = parse_agenda_date(request.GET.get("date"))
    view = parse_agenda_view(request.GET.get("view"))
    if is_invalid_date:
        messages.warning(
            request,
            "Date invalide. Affichage de la période d'aujourd'hui."
            if view == "week"
            else "Date invalide. Affichage de la journée d'aujourd'hui.",
        )

    dentists = get_dentists()
    raw_dentist = request.GET.get("dentist", "").strip()
    selected_dentist = None
    if raw_dentist.isdecimal():
        selected_dentist = dentists.filter(pk=int(raw_dentist)).first()

    today = timezone.localdate()
    context = {
        "view": view,
        "selected_date": selected_date,
        "today": today,
        "dentists": dentists,
        "selected_dentist_id": selected_dentist.pk if selected_dentist else None,
        "status_choices": Appointment.Status.choices,
    }

    now = timezone.now()
    if view == "week":
        week_start, week_end = get_week_bounds(selected_date)
        week_days = get_week_appointments(week_start, selected_dentist)
        for day in week_days:
            for appointment in day["appointments"]:
                appointment.whatsapp_url = build_whatsapp_reminder_url(
                    appointment, now=now
                )
        context.update(
            {
                "week_start": week_start,
                "week_end": week_end,
                "week_days": week_days,
                "has_week_appointments": any(day["appointments"] for day in week_days),
                "prev_date": week_start - timedelta(days=7),
                "next_date": week_start + timedelta(days=7),
            }
        )
    else:
        appointments = list(get_day_appointments(selected_date, selected_dentist))
        for appointment in appointments:
            appointment.whatsapp_url = build_whatsapp_reminder_url(
                appointment, now=now
            )
        context.update(
            {
                "appointments": appointments,
                "prev_date": selected_date - timedelta(days=1),
                "next_date": selected_date + timedelta(days=1),
            }
        )

    return render(request, "appointments/appointment_list.html", context)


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
                messages.success(request, "Le rendez-vous a été enregistré.")
                return _redirect_to_appointment_day(appointment)
    else:
        initial = get_appointment_initial(
            request.GET.get("patient"),
            request.GET.get("date"),
        )
        form = AppointmentForm(initial=initial)

    return render(
        request,
        "appointments/appointment_form.html",
        {"form": form, "is_edit": False},
    )


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_http_methods(["GET", "POST"])
def appointment_edit(request, pk):
    appointment = get_object_or_404(Appointment, pk=pk)
    if request.method == "POST":
        form = AppointmentForm(request.POST, instance=appointment)
        if form.is_valid():
            try:
                appointment = update_appointment(form, request.user)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "Le rendez-vous a été mis à jour.")
                return _redirect_to_appointment_day(appointment)
    else:
        form = AppointmentForm(instance=appointment)

    return render(
        request,
        "appointments/appointment_form.html",
        {"form": form, "is_edit": True, "appointment": appointment},
    )


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_POST
def appointment_status(request, pk):
    appointment = get_object_or_404(Appointment, pk=pk)
    form = AppointmentStatusForm(request.POST)
    if not form.is_valid():
        error_msg = (
            form.errors["status"][0]
            if "status" in form.errors
            else "Statut de rendez-vous invalide."
        )
        messages.error(request, error_msg)
        return _redirect_to_appointment_day(appointment)

    new_status = form.cleaned_data["status"]
    if new_status == appointment.status:
        messages.info(request, "Le statut du rendez-vous n'a pas changé.")
        return _redirect_to_appointment_day(appointment)

    try:
        update_appointment_status(appointment, new_status, request.user)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(
            request,
            f"Statut mis à jour : {appointment.get_status_display()}.",
        )

    return _redirect_to_appointment_day(appointment)
