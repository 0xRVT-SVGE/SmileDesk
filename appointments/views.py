from datetime import timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.decorators import role_required
from accounts.models import User

from patients.services import is_from_dashboard, redirect_to_patient_detail
from payments.services import ZERO_AMOUNT, get_daily_summary, get_patient_balances

from .forms import AppointmentForm, AppointmentStatusForm, AppointmentTransitionForm
from .models import Appointment
from .services import (
    AGENDA_FORBIDDEN_TARGET_STATUS_MESSAGE,
    AGENDA_LOCKED_EDIT_MESSAGE,
    AGENDA_LOCKED_STATUSES,
    AGENDA_STATUS_CHOICES,
    build_whatsapp_reminder_url,
    create_appointment,
    get_appointment_initial,
    get_dashboard_appointments,
    get_day_appointments,
    get_dentists,
    get_week_appointments,
    get_week_bounds,
    parse_agenda_date,
    parse_agenda_view,
    transition_appointment_status,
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
        "status_choices": AGENDA_STATUS_CHOICES,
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
                appointment.is_agenda_locked = (
                    appointment.status in AGENDA_LOCKED_STATUSES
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
            appointment.is_agenda_locked = (
                appointment.status in AGENDA_LOCKED_STATUSES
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
    from_dashboard = is_from_dashboard(request)
    if request.method == "POST":
        return_patient_id = (
            get_appointment_initial(
                raw_patient=request.POST.get("patient") or request.GET.get("patient")
            ).get("patient")
            if from_dashboard
            else None
        )
        form = AppointmentForm(request.POST)
        if form.is_valid():
            try:
                appointment = create_appointment(form, request.user)
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, "Le rendez-vous a été enregistré.")
                if from_dashboard and not appointment.patient.is_archived:
                    return redirect_to_patient_detail(appointment.patient_id, True)
                return _redirect_to_appointment_day(appointment)
    else:
        initial = get_appointment_initial(
            request.GET.get("patient"),
            request.GET.get("date"),
        )
        return_patient_id = initial.get("patient") if from_dashboard else None
        form = AppointmentForm(initial=initial)

    return render(
        request,
        "appointments/appointment_form.html",
        {
            "form": form,
            "is_edit": False,
            "from_dashboard": from_dashboard,
            "return_patient_id": return_patient_id,
        },
    )


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_http_methods(["GET", "POST"])
def appointment_edit(request, pk):
    appointment = get_object_or_404(Appointment, pk=pk)
    if appointment.status in AGENDA_LOCKED_STATUSES:
        messages.error(request, AGENDA_LOCKED_EDIT_MESSAGE)
        return _redirect_to_appointment_day(appointment)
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
    if appointment.status in AGENDA_LOCKED_STATUSES:
        messages.error(
            request,
            "Ce rendez-vous est en soins ou en attente de paiement : "
            "son statut se gère depuis le tableau de bord.",
        )
        return _redirect_to_appointment_day(appointment)

    raw_status = request.POST.get("status", "").strip()
    if raw_status in AGENDA_LOCKED_STATUSES:
        messages.error(request, AGENDA_FORBIDDEN_TARGET_STATUS_MESSAGE)
        return _redirect_to_appointment_day(appointment)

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


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_GET
def dashboard(request):
    today = timezone.localdate()
    appointments = get_dashboard_appointments(today, request.user)

    busy_dentist_ids = {
        appt.dentist_id
        for appt in appointments
        if appt.status == Appointment.Status.IN_TREATMENT
    }
    for appt in appointments:
        appt.dentist_busy = appt.dentist_id in busy_dentist_ids

    context = {
        "today": today,
        "is_secretary": request.user.role == User.Role.SECRETARY,
        "is_dentist": request.user.role == User.Role.DENTIST,
    }

    if request.user.role == User.Role.SECRETARY:
        daily_summary = get_daily_summary(today)
        balances = get_patient_balances(
            {appt.patient_id for appt in appointments}
        )
        for appt in appointments:
            bal = balances.get(appt.patient_id, ZERO_AMOUNT)
            appt.balance = bal
            appt.balance_abs = abs(bal)
        context.update(
            {
                "daily_summary": daily_summary,
                "appointments": appointments,
            }
        )
    else:
        own_appointments = [
            appt for appt in appointments if appt.dentist_id == request.user.pk
        ]
        current_appointment = next(
            (
                appt
                for appt in own_appointments
                if appt.status == Appointment.Status.IN_TREATMENT
            ),
            None,
        )
        waiting_appointments = [
            appt
            for appt in own_appointments
            if appt.status == Appointment.Status.ARRIVED
        ]
        other_appointments = [
            appt
            for appt in own_appointments
            if appt.status
            not in (Appointment.Status.IN_TREATMENT, Appointment.Status.ARRIVED)
        ]
        context.update(
            {
                "current_appointment": current_appointment,
                "waiting_appointments": waiting_appointments,
                "other_appointments": other_appointments,
                "has_patient_in_treatment": current_appointment is not None,
            }
        )

    return render(request, "appointments/dashboard.html", context)


@role_required(User.Role.DENTIST, User.Role.SECRETARY)
@require_POST
def appointment_transition(request, pk):
    form = AppointmentTransitionForm(request.POST)
    if not form.is_valid():
        error_msg = (
            form.errors["status"][0]
            if "status" in form.errors
            else "Cette transition de statut n'est pas autorisée."
        )
        messages.error(request, error_msg)
        return redirect("dashboard")

    try:
        updated = transition_appointment_status(
            appointment_id=pk,
            target_status=form.cleaned_data["status"],
            user=request.user,
        )
    except Appointment.DoesNotExist:
        raise Http404("Rendez-vous introuvable.")
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
    else:
        messages.success(
            request,
            f"Statut mis à jour : {updated.get_status_display()}.",
        )

    return redirect("dashboard")
