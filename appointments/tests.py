from datetime import date, datetime, time, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, unquote, urlparse
from zoneinfo import ZoneInfo

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from patients.models import Patient

from .forms import AppointmentForm
from .models import Appointment
from .services import (
    OVERLAP_ERROR_MESSAGE,
    PAST_APPOINTMENT_ERROR_MESSAGE,
    REACTIVATION_OVERLAP_ERROR_MESSAGE,
    build_whatsapp_reminder_url,
    get_appointment_initial,
    get_dentists,
    get_upcoming_patient_appointments,
    get_week_bounds,
    normalize_dz_whatsapp_phone,
)

ALGIERS = ZoneInfo("Africa/Algiers")


class AppointmentModelTests(TestCase):
    def setUp(self):
        self.dentist_a = User.objects.create_user(
            username="dr_appt_a",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Amine",
            last_name="Benali",
        )
        self.dentist_b = User.objects.create_user(
            username="dr_appt_b",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Lina",
            last_name="Toumi",
        )
        self.secretary = User.objects.create_user(
            username="sec_appt",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Sara",
            last_name="Khelifi",
        )
        self.admin_user = User.objects.create_superuser(
            username="admin_appt",
            email="admin_appt@example.test",
            password="test-password-123!",
        )
        self.patient = Patient.objects.create(
            last_name="Mansouri",
            first_name="Karim",
            phone="0550001122",
        )
        self.start = datetime(2026, 12, 30, 9, 0, tzinfo=ALGIERS)
        self.end = self.start + timedelta(minutes=30)

    def _make_appointment(self, **overrides):
        defaults = {
            "patient": self.patient,
            "dentist": self.dentist_a,
            "start": self.start,
            "end": self.end,
            "reason": "Consultation",
            "status": Appointment.Status.SCHEDULED,
            "created_by": self.secretary,
        }
        defaults.update(overrides)
        return Appointment(**defaults)

    def test_default_status_and_str(self):
        appointment = self._make_appointment()
        appointment.full_clean()
        appointment.save()

        self.assertEqual(appointment.status, Appointment.Status.SCHEDULED)
        self.assertIn("30/12/2026 09:00", str(appointment))
        self.assertIn("Mansouri Karim", str(appointment))

    def test_overlapping_appointments_rejected_for_same_dentist(self):
        Appointment.objects.create(
            patient=self.patient,
            dentist=self.dentist_a,
            start=self.start,
            end=self.end,
            created_by=self.secretary,
        )

        overlapping_ranges = [
            (self.start, self.end),
            (self.start + timedelta(minutes=15), self.end + timedelta(minutes=15)),
            (self.start - timedelta(minutes=15), self.start + timedelta(minutes=15)),
            (self.start + timedelta(minutes=5), self.end - timedelta(minutes=5)),
            (self.start - timedelta(minutes=15), self.end + timedelta(minutes=15)),
        ]
        for start, end in overlapping_ranges:
            with self.subTest(start=start, end=end):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        Appointment.objects.create(
                            patient=self.patient,
                            dentist=self.dentist_a,
                            start=start,
                            end=end,
                            status=Appointment.Status.SCHEDULED,
                            created_by=self.secretary,
                        )

    def test_consecutive_appointments_allowed(self):
        first = self._make_appointment(start=self.start, end=self.end)
        second = self._make_appointment(
            start=self.end,
            end=self.end + timedelta(minutes=30),
        )
        first.full_clean()
        first.save()
        second.full_clean()
        second.save()

        self.assertEqual(Appointment.objects.count(), 2)

    def test_same_slot_allowed_for_another_dentist(self):
        first = self._make_appointment(dentist=self.dentist_a)
        second = self._make_appointment(dentist=self.dentist_b)
        first.full_clean()
        first.save()
        second.full_clean()
        second.save()

        self.assertEqual(Appointment.objects.count(), 2)

    def test_cancelled_slot_can_be_reused(self):
        cancelled = self._make_appointment(status=Appointment.Status.CANCELLED)
        cancelled.full_clean()
        cancelled.save()

        replacement = self._make_appointment(status=Appointment.Status.SCHEDULED)
        replacement.full_clean()
        replacement.save()

        extra_cancelled = self._make_appointment(status=Appointment.Status.CANCELLED)
        extra_cancelled.full_clean()
        extra_cancelled.save()

        self.assertEqual(Appointment.objects.count(), 3)

    def test_end_must_be_after_start(self):
        for bad_end in (self.start, self.start - timedelta(minutes=15)):
            with self.subTest(end=bad_end):
                appointment = self._make_appointment(end=bad_end)
                with self.assertRaises(ValidationError) as ctx:
                    appointment.full_clean()
                self.assertIn("end", ctx.exception.message_dict)

                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        Appointment.objects.create(
                            patient=self.patient,
                            dentist=self.dentist_a,
                            start=self.start,
                            end=bad_end,
                            created_by=self.secretary,
                        )

    def test_dentist_must_have_dentist_role(self):
        for invalid_user in (self.secretary, self.admin_user):
            with self.subTest(user=invalid_user.username):
                appointment = self._make_appointment(dentist=invalid_user)
                with self.assertRaises(ValidationError) as ctx:
                    appointment.full_clean()
                self.assertIn("dentist", ctx.exception.message_dict)

    def test_protect_on_foreign_keys(self):
        Appointment.objects.create(
            patient=self.patient,
            dentist=self.dentist_a,
            start=self.start,
            end=self.end,
            created_by=self.secretary,
        )

        with self.assertRaises(ProtectedError):
            self.patient.delete()
        with self.assertRaises(ProtectedError):
            self.dentist_a.delete()
        with self.assertRaises(ProtectedError):
            self.secretary.delete()

    def test_not_registered_in_admin(self):
        self.assertNotIn(Appointment, admin.site._registry)


class AppointmentViewsTests(TestCase):
    def setUp(self):
        self.dentist_a = User.objects.create_user(
            username="dr_view_a",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Amine",
            last_name="Benali",
        )
        self.dentist_b = User.objects.create_user(
            username="dr_view_b",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Lina",
            last_name="Toumi",
        )
        self.secretary = User.objects.create_user(
            username="sec_view",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Sara",
            last_name="Khelifi",
        )
        self.admin_user = User.objects.create_superuser(
            username="admin_view",
            email="admin_view@example.test",
            password="test-password-123!",
        )
        self.patient = Patient.objects.create(
            last_name="Mansouri",
            first_name="Karim",
            phone="0550001122",
        )
        self.archived_patient = Patient.objects.create(
            last_name="Zidane",
            first_name="Nadia",
            phone="0550009988",
            is_archived=True,
        )
        self.today = timezone.localdate()
        self.list_url = reverse("appointments:list")
        self.create_url = reverse("appointments:create")

    def _local_dt(self, target_date, hour, minute=0):
        return timezone.make_aware(
            datetime.combine(target_date, time(hour, minute)),
            ALGIERS,
        )

    def _make_appt(self, patient=None, dentist=None, target_date=None, hour=9, minute=0, duration=30, status=Appointment.Status.SCHEDULED, reason="Consultation"):
        start = self._local_dt(target_date or self.today, hour, minute)
        return Appointment.objects.create(
            patient=patient or self.patient,
            dentist=dentist or self.dentist_a,
            start=start,
            end=start + timedelta(minutes=duration),
            reason=reason,
            status=status,
            created_by=self.secretary,
        )

    def test_anonymous_user_is_redirected_to_login(self):
        for url in (self.list_url, self.create_url):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(response, f"/login/?next={url}")

    def test_admin_without_role_gets_403(self):
        self.client.force_login(self.admin_user)
        for url in (self.list_url, self.create_url):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 403)

    def test_dentist_and_secretary_can_access_list_and_create(self):
        for user in (self.dentist_a, self.secretary):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.list_url).status_code, 200)
                self.assertEqual(self.client.get(self.create_url).status_code, 200)

    def test_list_shows_today_by_default_and_filters_by_date_and_dentist(self):
        today_a = self._make_appt(dentist=self.dentist_a, hour=9, reason="RDV A")
        today_b = self._make_appt(dentist=self.dentist_b, hour=10, reason="RDV B")
        tomorrow = self.today + timedelta(days=1)
        tomorrow_appt = self._make_appt(target_date=tomorrow, hour=11, reason="Demain")

        self.client.force_login(self.secretary)

        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, today_a.reason)
        self.assertContains(response, today_b.reason)
        self.assertNotContains(response, tomorrow_appt.reason)

        by_date = self.client.get(self.list_url, {"date": tomorrow.isoformat()})
        self.assertContains(by_date, tomorrow_appt.reason)
        self.assertNotContains(by_date, today_a.reason)

        by_dentist = self.client.get(self.list_url, {"dentist": self.dentist_a.pk})
        self.assertContains(by_dentist, today_a.reason)
        self.assertNotContains(by_dentist, today_b.reason)

        invalid_dentist = self.client.get(self.list_url, {"dentist": "abc"})
        self.assertEqual(invalid_dentist.status_code, 200)
        self.assertContains(invalid_dentist, today_a.reason)
        self.assertContains(invalid_dentist, today_b.reason)

    def test_non_decimal_dentist_param_does_not_500(self):
        today_a = self._make_appt(dentist=self.dentist_a, hour=9, reason="RDV A")
        today_b = self._make_appt(dentist=self.dentist_b, hour=10, reason="RDV B")
        self.client.force_login(self.secretary)

        response = self.client.get(self.list_url, {"dentist": "²"})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["selected_dentist_id"])
        self.assertContains(response, today_a.reason)
        self.assertContains(response, today_b.reason)

    def test_invalid_date_param_falls_back_to_today_without_500(self):
        today_appt = self._make_appt(reason="RDV du jour")
        self.client.force_login(self.secretary)

        for bad_date in ("pas-une-date", "2026-13-45"):
            with self.subTest(date=bad_date):
                response = self.client.get(self.list_url, {"date": bad_date})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["selected_date"], self.today)
                self.assertContains(response, today_appt.reason)
                self.assertContains(response, "Date invalide")

    def test_archived_patient_shown_without_link(self):
        self._make_appt(patient=self.patient, hour=9, reason="Actif")
        self._make_appt(patient=self.archived_patient, hour=10, reason="Archivé")
        self.client.force_login(self.secretary)

        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, reverse("patients:detail", args=[self.patient.pk])
        )
        self.assertContains(response, f"{self.archived_patient} (archivé)")
        self.assertNotContains(
            response, reverse("patients:detail", args=[self.archived_patient.pk])
        )

    def test_create_appointment_calculates_end_and_sets_created_by(self):
        target_date = self.today + timedelta(days=2)
        start_str = f"{target_date.isoformat()}T09:30"
        self.client.force_login(self.secretary)

        response = self.client.post(
            self.create_url,
            {
                "patient": self.patient.pk,
                "dentist": self.dentist_a.pk,
                "start": start_str,
                "duration": "45",
                "reason": "Détartrage",
            },
            follow=True,
        )
        self.assertRedirects(
            response, f"{self.list_url}?date={target_date.isoformat()}"
        )
        self.assertContains(response, "Le rendez-vous a été enregistré.")

        appt = Appointment.objects.get()
        self.assertEqual(appt.end - appt.start, timedelta(minutes=45))
        self.assertEqual(appt.created_by, self.secretary)
        self.assertEqual(appt.status, Appointment.Status.SCHEDULED)

    def test_create_rejects_archived_patient_and_invalid_duration(self):
        target_date = self.today + timedelta(days=1)
        start_str = f"{target_date.isoformat()}T14:00"
        self.client.force_login(self.dentist_a)

        archived_response = self.client.post(
            self.create_url,
            {
                "patient": self.archived_patient.pk,
                "dentist": self.dentist_a.pk,
                "start": start_str,
                "duration": "30",
                "reason": "Test archivé",
            },
        )
        self.assertEqual(archived_response.status_code, 200)
        self.assertEqual(Appointment.objects.count(), 0)

        for bad_duration in ("0", "-15"):
            with self.subTest(duration=bad_duration):
                response = self.client.post(
                    self.create_url,
                    {
                        "patient": self.patient.pk,
                        "dentist": self.dentist_a.pk,
                        "start": start_str,
                        "duration": bad_duration,
                        "reason": "Test durée",
                    },
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(Appointment.objects.count(), 0)

    def test_overlap_shows_clear_message_and_cancelled_slot_is_reusable(self):
        target_date = self.today + timedelta(days=1)
        self._make_appt(
            dentist=self.dentist_a,
            target_date=target_date,
            hour=9,
            minute=0,
            duration=30,
        )
        self.client.force_login(self.secretary)

        overlap_response = self.client.post(
            self.create_url,
            {
                "patient": self.patient.pk,
                "dentist": self.dentist_a.pk,
                "start": f"{target_date.isoformat()}T09:15",
                "duration": "30",
                "reason": "Chevauchement",
            },
        )
        self.assertEqual(overlap_response.status_code, 200)
        self.assertContains(overlap_response, OVERLAP_ERROR_MESSAGE)
        self.assertEqual(Appointment.objects.count(), 1)

        # Créneau consécutif autorisé
        consecutive_response = self.client.post(
            self.create_url,
            {
                "patient": self.patient.pk,
                "dentist": self.dentist_a.pk,
                "start": f"{target_date.isoformat()}T09:30",
                "duration": "30",
                "reason": "Juste après",
            },
        )
        self.assertEqual(consecutive_response.status_code, 302)
        self.assertEqual(Appointment.objects.count(), 2)

        # Créneau annulé réutilisable
        self._make_appt(
            dentist=self.dentist_a,
            target_date=target_date,
            hour=11,
            minute=0,
            duration=30,
            status=Appointment.Status.CANCELLED,
        )
        reused_response = self.client.post(
            self.create_url,
            {
                "patient": self.patient.pk,
                "dentist": self.dentist_a.pk,
                "start": f"{target_date.isoformat()}T11:00",
                "duration": "30",
                "reason": "Reprise créneau",
            },
        )
        self.assertEqual(reused_response.status_code, 302)
        self.assertEqual(Appointment.objects.count(), 4)

    def test_concurrent_integrity_error_is_handled_without_500(self):
        target_date = self.today + timedelta(days=1)
        self.client.force_login(self.secretary)
        with patch.object(
            Appointment,
            "save",
            side_effect=IntegrityError("appointment_no_overlap_per_dentist"),
        ):
            response = self.client.post(
                self.create_url,
                {
                    "patient": self.patient.pk,
                    "dentist": self.dentist_a.pk,
                    "start": f"{target_date.isoformat()}T15:00",
                    "duration": "30",
                    "reason": "Conflit simultané",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, OVERLAP_ERROR_MESSAGE)
        self.assertEqual(Appointment.objects.count(), 0)

    def test_create_rejects_duration_above_max_without_500(self):
        target_date = self.today + timedelta(days=1)
        start_str = f"{target_date.isoformat()}T14:00"
        self.client.force_login(self.secretary)

        for bad_duration in ("481", "100000", "999999999999"):
            with self.subTest(duration=bad_duration):
                response = self.client.post(
                    self.create_url,
                    {
                        "patient": self.patient.pk,
                        "dentist": self.dentist_a.pk,
                        "start": start_str,
                        "duration": bad_duration,
                        "reason": "Durée excessive",
                    },
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn("duration", response.context["form"].errors)
                self.assertEqual(Appointment.objects.count(), 0)

        ok_response = self.client.post(
            self.create_url,
            {
                "patient": self.patient.pk,
                "dentist": self.dentist_a.pk,
                "start": start_str,
                "duration": "480",
                "reason": "Durée maximale",
            },
        )
        self.assertEqual(ok_response.status_code, 302)
        self.assertEqual(Appointment.objects.count(), 1)

    def test_dates_outside_2000_2100_rejected_without_500(self):
        today_appt = self._make_appt(reason="RDV du jour")
        self.client.force_login(self.secretary)

        for bad_date in ("0001-01-01", "1999-12-31", "2101-01-01", "9999-12-31"):
            with self.subTest(agenda_date=bad_date):
                response = self.client.get(self.list_url, {"date": bad_date})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["selected_date"], self.today)
                self.assertContains(response, today_appt.reason)
                self.assertContains(response, "Date invalide")

            with self.subTest(start_date=bad_date):
                response = self.client.post(
                    self.create_url,
                    {
                        "patient": self.patient.pk,
                        "dentist": self.dentist_a.pk,
                        "start": f"{bad_date}T09:00",
                        "duration": "30",
                        "reason": "Hors plage",
                    },
                )
                self.assertEqual(response.status_code, 200)
                self.assertIn("start", response.context["form"].errors)
                self.assertEqual(Appointment.objects.count(), 1)


class AppointmentEditAndStatusTests(TestCase):
    def setUp(self):
        self.dentist_a = User.objects.create_user(
            username="dr_edit_a",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Amine",
            last_name="Benali",
        )
        self.dentist_b = User.objects.create_user(
            username="dr_edit_b",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Lina",
            last_name="Toumi",
        )
        self.secretary = User.objects.create_user(
            username="sec_edit",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Sara",
            last_name="Khelifi",
        )
        self.admin_user = User.objects.create_superuser(
            username="admin_edit",
            email="admin_edit@example.test",
            password="test-password-123!",
        )
        self.patient = Patient.objects.create(
            last_name="Mansouri",
            first_name="Karim",
            phone="0550001122",
        )
        self.archived_patient = Patient.objects.create(
            last_name="Zidane",
            first_name="Nadia",
            phone="0550009988",
            is_archived=True,
        )
        self.other_archived_patient = Patient.objects.create(
            last_name="Bensaid",
            first_name="Yacine",
            phone="0550007766",
            is_archived=True,
        )
        self.today = timezone.localdate()
        self.future_date = self.today + timedelta(days=1)
        self.list_url = reverse("appointments:list")
        self.appt = self._make_appt(hour=9, minute=0, duration=45, reason="Initial")
        self.edit_url = reverse("appointments:edit", args=[self.appt.pk])
        self.status_url = reverse("appointments:status", args=[self.appt.pk])

    def _local_dt(self, target_date, hour, minute=0):
        return timezone.make_aware(
            datetime.combine(target_date, time(hour, minute)),
            ALGIERS,
        )

    def _make_appt(
        self,
        patient=None,
        dentist=None,
        target_date=None,
        hour=9,
        minute=0,
        duration=30,
        status=Appointment.Status.SCHEDULED,
        reason="Consultation",
        created_by=None,
    ):
        start = self._local_dt(target_date or self.future_date, hour, minute)
        return Appointment.objects.create(
            patient=patient or self.patient,
            dentist=dentist or self.dentist_a,
            start=start,
            end=start + timedelta(minutes=duration),
            reason=reason,
            status=status,
            created_by=created_by or self.secretary,
        )

    def test_permissions_on_edit_and_status(self):
        # Anonyme redirigé vers /login/
        edit_anon = self.client.get(self.edit_url)
        self.assertRedirects(edit_anon, f"/login/?next={self.edit_url}")
        status_anon = self.client.post(
            self.status_url, {"status": Appointment.Status.ARRIVED}
        )
        self.assertRedirects(status_anon, f"/login/?next={self.status_url}")

        # Admin technique sans rôle → 403
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(self.edit_url).status_code, 403)
        self.assertEqual(
            self.client.post(
                self.status_url, {"status": Appointment.Status.ARRIVED}
            ).status_code,
            403,
        )

        # Dentiste et secrétaire autorisés
        for user in (self.dentist_a, self.secretary):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.edit_url).status_code, 200)
                response = self.client.post(
                    self.status_url, {"status": Appointment.Status.ARRIVED}
                )
                self.assertEqual(response.status_code, 302)

    def test_404_on_unknown_appointment(self):
        self.client.force_login(self.secretary)
        self.assertEqual(
            self.client.get(reverse("appointments:edit", args=[99999])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse("appointments:status", args=[99999]),
                {"status": Appointment.Status.ARRIVED},
            ).status_code,
            404,
        )

    def test_edit_prefills_duration_and_start_and_links_appear_in_list(self):
        self.client.force_login(self.secretary)

        list_response = self.client.get(
            self.list_url, {"date": self.future_date.isoformat()}
        )
        self.assertContains(list_response, self.edit_url)
        self.assertContains(list_response, self.status_url)

        response = self.client.get(self.edit_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].initial["duration"], 45)
        self.assertContains(response, f"{self.future_date.isoformat()}T09:00")
        self.assertContains(
            response, f"{self.list_url}?date={self.future_date.isoformat()}"
        )

    def test_edit_updates_fields_preserves_created_by_and_status_and_no_self_overlap(self):
        self.appt.status = Appointment.Status.ARRIVED
        self.appt.created_by = self.secretary
        self.appt.save(update_fields=["status", "created_by"])

        self.client.force_login(self.dentist_a)
        response = self.client.post(
            self.edit_url,
            {
                "patient": self.patient.pk,
                "dentist": self.dentist_a.pk,
                "start": f"{self.future_date.isoformat()}T09:15",
                "duration": "60",
                "reason": "Soin mis à jour",
            },
            follow=True,
        )
        self.assertRedirects(
            response, f"{self.list_url}?date={self.future_date.isoformat()}"
        )
        self.assertContains(response, "Le rendez-vous a été mis à jour.")

        self.appt.refresh_from_db()
        self.assertEqual(self.appt.start, self._local_dt(self.future_date, 9, 15))
        self.assertEqual(self.appt.end - self.appt.start, timedelta(minutes=60))
        self.assertEqual(self.appt.reason, "Soin mis à jour")
        self.assertEqual(self.appt.created_by, self.secretary)
        self.assertEqual(self.appt.status, Appointment.Status.ARRIVED)

    def test_edit_rejects_overlap_with_other_appointment(self):
        self._make_appt(dentist=self.dentist_a, hour=10, minute=0, duration=30)
        self.client.force_login(self.secretary)

        response = self.client.post(
            self.edit_url,
            {
                "patient": self.patient.pk,
                "dentist": self.dentist_a.pk,
                "start": f"{self.future_date.isoformat()}T09:45",
                "duration": "30",
                "reason": "Chevauchement",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, OVERLAP_ERROR_MESSAGE)
        self.appt.refresh_from_db()
        self.assertEqual(self.appt.reason, "Initial")

    def test_edit_handles_concurrent_integrity_error_without_500(self):
        self.client.force_login(self.secretary)
        with patch.object(
            Appointment,
            "save",
            side_effect=IntegrityError("appointment_no_overlap_per_dentist"),
        ):
            response = self.client.post(
                self.edit_url,
                {
                    "patient": self.patient.pk,
                    "dentist": self.dentist_a.pk,
                    "start": f"{self.future_date.isoformat()}T15:00",
                    "duration": "30",
                    "reason": "Conflit simultané",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, OVERLAP_ERROR_MESSAGE)

    def test_edit_keeps_own_archived_patient_selectable_but_rejects_others(self):
        archived_appt = self._make_appt(
            patient=self.archived_patient,
            hour=11,
            minute=0,
            duration=30,
            reason="RDV archivé",
        )
        url = reverse("appointments:edit", args=[archived_appt.pk])
        self.client.force_login(self.secretary)

        # GET : le patient archivé du RDV est présent, l'autre patient archivé ne l'est pas
        get_response = self.client.get(url)
        self.assertEqual(get_response.status_code, 200)
        self.assertContains(get_response, str(self.archived_patient))
        self.assertNotContains(get_response, str(self.other_archived_patient))

        # POST avec le patient archivé du RDV : autorisé
        ok_response = self.client.post(
            url,
            {
                "patient": self.archived_patient.pk,
                "dentist": self.dentist_a.pk,
                "start": f"{self.future_date.isoformat()}T11:00",
                "duration": "30",
                "reason": "RDV archivé modifié",
            },
        )
        self.assertEqual(ok_response.status_code, 302)
        archived_appt.refresh_from_db()
        self.assertEqual(archived_appt.patient, self.archived_patient)
        self.assertEqual(archived_appt.reason, "RDV archivé modifié")

        # POST avec un autre patient archivé : refusé
        bad_response = self.client.post(
            url,
            {
                "patient": self.other_archived_patient.pk,
                "dentist": self.dentist_a.pk,
                "start": f"{self.future_date.isoformat()}T11:00",
                "duration": "30",
                "reason": "Autre archivé",
            },
        )
        self.assertEqual(bad_response.status_code, 200)
        archived_appt.refresh_from_db()
        self.assertEqual(archived_appt.patient, self.archived_patient)

    def test_edit_cancelled_appointment_is_exempt_from_overlap_check(self):
        # Un RDV actif occupe le créneau 13:00-13:30
        self._make_appt(dentist=self.dentist_a, hour=13, minute=0, duration=30)
        cancelled_appt = self._make_appt(
            dentist=self.dentist_a,
            hour=13,
            minute=0,
            duration=30,
            status=Appointment.Status.CANCELLED,
            reason="Annulé",
        )
        url = reverse("appointments:edit", args=[cancelled_appt.pk])
        self.client.force_login(self.secretary)

        response = self.client.post(
            url,
            {
                "patient": self.patient.pk,
                "dentist": self.dentist_a.pk,
                "start": f"{self.future_date.isoformat()}T13:00",
                "duration": "30",
                "reason": "Annulé (motif mis à jour)",
            },
        )
        self.assertEqual(response.status_code, 302)
        cancelled_appt.refresh_from_db()
        self.assertEqual(cancelled_appt.reason, "Annulé (motif mis à jour)")
        self.assertEqual(cancelled_appt.status, Appointment.Status.CANCELLED)

    def test_status_get_is_refused_with_405(self):
        self.client.force_login(self.secretary)
        response = self.client.get(self.status_url)
        self.assertEqual(response.status_code, 405)

    def test_status_update_and_same_status_and_invalid_status(self):
        self.client.force_login(self.secretary)

        # Changement valide
        response = self.client.post(
            self.status_url,
            {"status": Appointment.Status.DONE},
            follow=True,
        )
        self.assertRedirects(
            response, f"{self.list_url}?date={self.future_date.isoformat()}"
        )
        self.assertContains(response, "Statut mis à jour : Terminé.")
        self.appt.refresh_from_db()
        self.assertEqual(self.appt.status, Appointment.Status.DONE)

        # Statut identique
        same_response = self.client.post(
            self.status_url,
            {"status": Appointment.Status.DONE},
            follow=True,
        )
        self.assertContains(
            same_response, "Le statut du rendez-vous n&#x27;a pas changé."
        )

        # Statut invalide
        bad_response = self.client.post(
            self.status_url,
            {"status": "INCONNU"},
            follow=True,
        )
        self.assertRedirects(
            bad_response, f"{self.list_url}?date={self.future_date.isoformat()}"
        )
        self.assertContains(bad_response, "Statut de rendez-vous invalide.")
        self.appt.refresh_from_db()
        self.assertEqual(self.appt.status, Appointment.Status.DONE)

    def test_reactivate_cancelled_appointment_on_free_slot_succeeds(self):
        cancelled = self._make_appt(
            dentist=self.dentist_a,
            hour=16,
            minute=0,
            duration=30,
            status=Appointment.Status.CANCELLED,
        )
        url = reverse("appointments:status", args=[cancelled.pk])
        self.client.force_login(self.secretary)

        response = self.client.post(
            url,
            {"status": Appointment.Status.SCHEDULED},
            follow=True,
        )
        self.assertRedirects(
            response, f"{self.list_url}?date={self.future_date.isoformat()}"
        )
        self.assertContains(response, "Statut mis à jour : Planifié.")
        cancelled.refresh_from_db()
        self.assertEqual(cancelled.status, Appointment.Status.SCHEDULED)

    def test_reactivate_cancelled_appointment_on_occupied_slot_shows_message(self):
        # Créneau 14:00-14:30 occupé par un autre RDV actif
        self._make_appt(dentist=self.dentist_a, hour=14, minute=0, duration=30)
        cancelled = self._make_appt(
            dentist=self.dentist_a,
            hour=14,
            minute=0,
            duration=30,
            status=Appointment.Status.CANCELLED,
        )
        url = reverse("appointments:status", args=[cancelled.pk])
        self.client.force_login(self.secretary)

        response = self.client.post(
            url,
            {"status": Appointment.Status.SCHEDULED},
            follow=True,
        )
        self.assertRedirects(
            response, f"{self.list_url}?date={self.future_date.isoformat()}"
        )
        self.assertContains(response, REACTIVATION_OVERLAP_ERROR_MESSAGE)
        cancelled.refresh_from_db()
        self.assertEqual(cancelled.status, Appointment.Status.CANCELLED)

    def test_reactivate_concurrent_integrity_error_handled_without_500(self):
        cancelled = self._make_appt(
            dentist=self.dentist_a,
            hour=17,
            minute=0,
            duration=30,
            status=Appointment.Status.CANCELLED,
        )
        url = reverse("appointments:status", args=[cancelled.pk])
        self.client.force_login(self.secretary)

        with patch.object(
            Appointment,
            "save",
            side_effect=IntegrityError("appointment_no_overlap_per_dentist"),
        ):
            response = self.client.post(
                url,
                {"status": Appointment.Status.SCHEDULED},
                follow=True,
            )
        self.assertRedirects(
            response, f"{self.list_url}?date={self.future_date.isoformat()}"
        )
        self.assertContains(response, REACTIVATION_OVERLAP_ERROR_MESSAGE)
        cancelled.refresh_from_db()
        self.assertEqual(cancelled.status, Appointment.Status.CANCELLED)

    def test_edit_with_empty_or_zero_duration_and_start_after_old_end_no_500(self):
        self.client.force_login(self.secretary)
        original_start = self.appt.start
        original_end = self.appt.end
        later_start = (self.appt.end + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")

        for bad_duration in ("", "0"):
            with self.subTest(duration=bad_duration):
                response = self.client.post(
                    self.edit_url,
                    {
                        "patient": self.patient.pk,
                        "dentist": self.dentist_a.pk,
                        "start": later_start,
                        "duration": bad_duration,
                        "reason": "Test durée invalide",
                    },
                )
                self.assertEqual(response.status_code, 200)
                self.assertFalse(response.context["form"].is_valid())
                self.assertIn("duration", response.context["form"].errors)
                self.appt.refresh_from_db()
                self.assertEqual(self.appt.start, original_start)
                self.assertEqual(self.appt.end, original_end)

    def test_get_dentists_excludes_inactive_except_current_on_edit(self):
        inactive_dentist = User.objects.create_user(
            username="dr_inactif_1",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Inactif",
            last_name="Un",
            is_active=False,
        )
        other_inactive = User.objects.create_user(
            username="dr_inactif_2",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Inactif",
            last_name="Deux",
            is_active=False,
        )
        inactive_appt = self._make_appt(
            dentist=inactive_dentist,
            hour=11,
            minute=0,
            duration=30,
            reason="RDV dentiste désactivé",
        )
        edit_url = reverse("appointments:edit", args=[inactive_appt.pk])
        create_url = reverse("appointments:create")
        self.client.force_login(self.secretary)

        # Exclus de get_dentists(), du filtre agenda et de la création
        qs = list(get_dentists())
        self.assertNotIn(inactive_dentist, qs)
        self.assertNotIn(other_inactive, qs)

        list_response = self.client.get(self.list_url)
        self.assertNotIn(inactive_dentist, list(list_response.context["dentists"]))

        create_get = self.client.get(create_url)
        create_dentists = list(create_get.context["form"].fields["dentist"].queryset)
        self.assertNotIn(inactive_dentist, create_dentists)
        self.assertNotIn(other_inactive, create_dentists)

        create_post = self.client.post(
            create_url,
            {
                "patient": self.patient.pk,
                "dentist": inactive_dentist.pk,
                "start": f"{self.future_date.isoformat()}T12:00",
                "duration": "30",
                "reason": "Création refusée",
            },
        )
        self.assertEqual(create_post.status_code, 200)
        self.assertIn("dentist", create_post.context["form"].errors)

        # En édition : le dentiste actuel désactivé reste proposé et accepté, l'autre non
        edit_get = self.client.get(edit_url)
        edit_dentists = list(edit_get.context["form"].fields["dentist"].queryset)
        self.assertIn(inactive_dentist, edit_dentists)
        self.assertNotIn(other_inactive, edit_dentists)

        ok_post = self.client.post(
            edit_url,
            {
                "patient": self.patient.pk,
                "dentist": inactive_dentist.pk,
                "start": f"{self.future_date.isoformat()}T11:00",
                "duration": "30",
                "reason": "Motif mis à jour",
            },
        )
        self.assertEqual(ok_post.status_code, 302)
        inactive_appt.refresh_from_db()
        self.assertEqual(inactive_appt.dentist, inactive_dentist)
        self.assertEqual(inactive_appt.reason, "Motif mis à jour")

        bad_post = self.client.post(
            edit_url,
            {
                "patient": self.patient.pk,
                "dentist": other_inactive.pk,
                "start": f"{self.future_date.isoformat()}T11:00",
                "duration": "30",
                "reason": "Autre inactif",
            },
        )
        self.assertEqual(bad_post.status_code, 200)
        self.assertIn("dentist", bad_post.context["form"].errors)


class AppointmentWeekViewTests(TestCase):
    def setUp(self):
        self.dentist_a = User.objects.create_user(
            username="dr_week_a",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Amine",
            last_name="Benali",
        )
        self.dentist_b = User.objects.create_user(
            username="dr_week_b",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Lina",
            last_name="Toumi",
        )
        self.inactive_dentist = User.objects.create_user(
            username="dr_week_inactif",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Nabil",
            last_name="Inactif",
            is_active=False,
        )
        self.secretary = User.objects.create_user(
            username="sec_week",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Sara",
            last_name="Khelifi",
        )
        self.admin_user = User.objects.create_superuser(
            username="admin_week",
            email="admin_week@example.test",
            password="test-password-123!",
        )
        self.patient = Patient.objects.create(
            last_name="Mansouri",
            first_name="Karim",
            phone="0550001122",
        )
        self.archived_patient = Patient.objects.create(
            last_name="Zidane",
            first_name="Nadia",
            phone="0550009988",
            is_archived=True,
        )
        self.list_url = reverse("appointments:list")
        # Semaine de référence : dimanche 27/12/2026 au samedi 02/01/2027
        self.sunday = date(2026, 12, 27)
        self.wednesday = date(2026, 12, 30)
        self.saturday = date(2027, 1, 2)

    def _local_dt(self, target_date, hour, minute=0):
        return timezone.make_aware(
            datetime.combine(target_date, time(hour, minute)),
            ALGIERS,
        )

    def _make_appt(
        self,
        patient=None,
        dentist=None,
        target_date=None,
        hour=9,
        minute=0,
        duration=30,
        status=Appointment.Status.SCHEDULED,
        reason="Consultation",
    ):
        start = self._local_dt(target_date or self.wednesday, hour, minute)
        return Appointment.objects.create(
            patient=patient or self.patient,
            dentist=dentist or self.dentist_a,
            start=start,
            end=start + timedelta(minutes=duration),
            reason=reason,
            status=status,
            created_by=self.secretary,
        )

    def test_permissions_on_week_view(self):
        week_url = f"{self.list_url}?view=week"
        response = self.client.get(week_url)
        self.assertRedirects(response, f"/login/?next={week_url}")

        self.client.force_login(self.admin_user)
        self.assertEqual(
            self.client.get(self.list_url, {"view": "week"}).status_code, 403
        )

        for user in (self.dentist_a, self.secretary):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                resp = self.client.get(self.list_url, {"view": "week"})
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.context["view"], "week")

    def test_get_week_bounds_sunday_to_saturday(self):
        for ref_date in (self.sunday, self.wednesday, self.saturday):
            with self.subTest(ref_date=ref_date):
                start, end = get_week_bounds(ref_date)
                self.assertEqual(start, self.sunday)
                self.assertEqual(end, self.saturday)
                self.assertEqual(start.weekday(), 6)  # dimanche
                self.assertEqual(end.weekday(), 5)  # samedi

    def test_week_view_shows_only_sunday_to_saturday_and_groups_by_day(self):
        prev_sat_appt = self._make_appt(
            target_date=self.sunday - timedelta(days=1),
            reason="Samedi précédent",
        )
        sun_appt = self._make_appt(
            target_date=self.sunday, hour=9, reason="Dimanche inclus"
        )
        wed_appt = self._make_appt(
            target_date=self.wednesday, hour=10, reason="Mercredi inclus"
        )
        sat_appt = self._make_appt(
            target_date=self.saturday, hour=23, minute=30, duration=30, reason="Samedi inclus"
        )
        next_sun_appt = self._make_appt(
            target_date=self.saturday + timedelta(days=1),
            hour=0,
            minute=0,
            reason="Dimanche suivant",
        )

        self.client.force_login(self.secretary)
        response = self.client.get(
            self.list_url, {"view": "week", "date": self.wednesday.isoformat()}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["week_start"], self.sunday)
        self.assertEqual(response.context["week_end"], self.saturday)

        week_days = response.context["week_days"]
        self.assertEqual(len(week_days), 7)
        self.assertEqual(week_days[0]["date"], self.sunday)
        self.assertEqual(week_days[0]["appointments"], [sun_appt])
        self.assertEqual(week_days[3]["date"], self.wednesday)
        self.assertEqual(week_days[3]["appointments"], [wed_appt])
        self.assertEqual(week_days[6]["date"], self.saturday)
        self.assertEqual(week_days[6]["appointments"], [sat_appt])

        self.assertContains(response, "Dimanche inclus")
        self.assertContains(response, "Mercredi inclus")
        self.assertContains(response, "Samedi inclus")
        self.assertNotContains(response, prev_sat_appt.reason)
        self.assertNotContains(response, next_sun_appt.reason)
        self.assertContains(response, "semaine du 27/12/2026 au 02/01/2027")

    def test_week_view_filters_by_dentist_and_excludes_inactive_dentists(self):
        appt_a = self._make_appt(dentist=self.dentist_a, hour=9, reason="RDV A")
        appt_b = self._make_appt(dentist=self.dentist_b, hour=10, reason="RDV B")
        self.client.force_login(self.secretary)

        filtered = self.client.get(
            self.list_url,
            {
                "view": "week",
                "date": self.wednesday.isoformat(),
                "dentist": self.dentist_a.pk,
            },
        )
        self.assertEqual(filtered.status_code, 200)
        self.assertContains(filtered, appt_a.reason)
        self.assertNotContains(filtered, appt_b.reason)
        self.assertNotIn(self.inactive_dentist, list(filtered.context["dentists"]))
        self.assertContains(
            filtered,
            f'name="view" value="week"',
        )

        invalid_dentist = self.client.get(
            self.list_url,
            {"view": "week", "date": self.wednesday.isoformat(), "dentist": "abc"},
        )
        self.assertEqual(invalid_dentist.status_code, 200)
        self.assertContains(invalid_dentist, appt_a.reason)
        self.assertContains(invalid_dentist, appt_b.reason)

    def test_week_view_navigation_and_toggle_links(self):
        today = timezone.localdate()
        self.client.force_login(self.dentist_a)
        response = self.client.get(
            self.list_url,
            {
                "view": "week",
                "date": self.wednesday.isoformat(),
                "dentist": self.dentist_a.pk,
            },
        )
        self.assertEqual(response.status_code, 200)

        prev_week = (self.sunday - timedelta(days=7)).isoformat()
        next_week = (self.sunday + timedelta(days=7)).isoformat()
        self.assertContains(
            response,
            f"?view=week&amp;date={prev_week}&amp;dentist={self.dentist_a.pk}",
        )
        self.assertContains(
            response,
            f"?view=week&amp;date={next_week}&amp;dentist={self.dentist_a.pk}",
        )
        self.assertContains(
            response,
            f"?view=week&amp;date={today.isoformat()}&amp;dentist={self.dentist_a.pk}",
        )
        # Bascule vers jour en conservant date et dentiste
        self.assertContains(
            response,
            f"?view=day&amp;date={self.wednesday.isoformat()}&amp;dentist={self.dentist_a.pk}",
        )
        # Lien sur un en-tête de jour vers la vue jour
        self.assertContains(
            response,
            f"?view=day&amp;date={self.sunday.isoformat()}&amp;dentist={self.dentist_a.pk}",
        )
        # Lien réinitialiser conserve view et date
        self.assertContains(
            response,
            f'?view=week&amp;date={self.wednesday.isoformat()}"',
        )

    def test_week_view_archived_patient_shown_without_link(self):
        self._make_appt(patient=self.patient, hour=9, reason="Actif semaine")
        self._make_appt(
            patient=self.archived_patient, hour=10, reason="Archivé semaine"
        )
        self.client.force_login(self.secretary)

        response = self.client.get(
            self.list_url, {"view": "week", "date": self.wednesday.isoformat()}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, reverse("patients:detail", args=[self.patient.pk])
        )
        self.assertContains(response, f"{self.archived_patient} (archivé)")
        self.assertNotContains(
            response, reverse("patients:detail", args=[self.archived_patient.pk])
        )

    def test_week_view_empty_state_and_invalid_params(self):
        today = timezone.localdate()
        self.client.force_login(self.secretary)

        empty_resp = self.client.get(
            self.list_url, {"view": "week", "date": self.wednesday.isoformat()}
        )
        self.assertEqual(empty_resp.status_code, 200)
        self.assertFalse(empty_resp.context["has_week_appointments"])
        self.assertContains(
            empty_resp, "Aucun rendez-vous prévu du 27/12/2026 au 02/01/2027."
        )

        for bad_date in ("pas-une-date", "1999-12-31", "2101-01-01", "9999-12-31"):
            with self.subTest(date=bad_date):
                resp = self.client.get(
                    self.list_url, {"view": "week", "date": bad_date}
                )
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.context["view"], "week")
                self.assertEqual(resp.context["selected_date"], today)
                self.assertContains(resp, "Date invalide")

        unknown_view = self.client.get(self.list_url, {"view": "month"})
        self.assertEqual(unknown_view.status_code, 200)
        self.assertEqual(unknown_view.context["view"], "day")


class AppointmentPrefillAndUpcomingTests(TestCase):
    def setUp(self):
        self.dentist = User.objects.create_user(
            username="dr_prefill",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Amine",
            last_name="Benali",
        )
        self.secretary = User.objects.create_user(
            username="sec_prefill",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Sara",
            last_name="Khelifi",
        )
        self.patient = Patient.objects.create(
            last_name="Mansouri",
            first_name="Karim",
            phone="0550001122",
        )
        self.other_patient = Patient.objects.create(
            last_name="Saidi",
            first_name="Lina",
            phone="0550003344",
        )
        self.archived_patient = Patient.objects.create(
            last_name="Zidane",
            first_name="Nadia",
            phone="0550009988",
            is_archived=True,
        )
        self.list_url = reverse("appointments:list")
        self.create_url = reverse("appointments:create")
        self.target_date = timezone.localdate() + timedelta(days=15)

    def test_agenda_day_and_week_new_button_passes_selected_date(self):
        self.client.force_login(self.secretary)
        expected_href = f'href="{self.create_url}?date={self.target_date.isoformat()}"'
        for view_mode in ("day", "week"):
            with self.subTest(view=view_mode):
                response = self.client.get(
                    self.list_url,
                    {"view": view_mode, "date": self.target_date.isoformat()},
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, expected_href)

    def test_create_prefills_patient_and_date_at_09_00(self):
        self.client.force_login(self.secretary)
        expected_start = timezone.make_aware(
            datetime.combine(self.target_date, time(9, 0)),
            ALGIERS,
        )

        only_patient = self.client.get(
            self.create_url, {"patient": self.patient.pk}
        )
        self.assertEqual(only_patient.status_code, 200)
        self.assertEqual(
            only_patient.context["form"].initial.get("patient"), self.patient.pk
        )
        self.assertNotIn("start", only_patient.context["form"].initial)
        self.assertContains(
            only_patient, f'<option value="{self.patient.pk}" selected>'
        )

        only_date = self.client.get(
            self.create_url, {"date": self.target_date.isoformat()}
        )
        self.assertEqual(only_date.status_code, 200)
        self.assertEqual(only_date.context["form"].initial.get("start"), expected_start)
        self.assertNotIn("patient", only_date.context["form"].initial)
        self.assertContains(
            only_date, f'value="{self.target_date.isoformat()}T09:00"'
        )

        both = self.client.get(
            self.create_url,
            {"patient": self.patient.pk, "date": self.target_date.isoformat()},
        )
        self.assertEqual(both.status_code, 200)
        self.assertEqual(both.context["form"].initial.get("patient"), self.patient.pk)
        self.assertEqual(both.context["form"].initial.get("start"), expected_start)

    def test_create_ignores_invalid_or_archived_patient_without_500(self):
        self.client.force_login(self.dentist)
        for bad_patient in (
            "abc",
            "²",
            "-1",
            "0",
            "99999",
            "9999999999999999999999999",
            str(self.archived_patient.pk),
        ):
            with self.subTest(patient=bad_patient):
                response = self.client.get(self.create_url, {"patient": bad_patient})
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("patient", response.context["form"].initial)

    def test_create_ignores_invalid_or_out_of_range_date_without_500(self):
        self.client.force_login(self.dentist)
        for bad_date in (
            "pas-une-date",
            "2026-13-45",
            "0001-01-01",
            "1999-12-31",
            "2101-01-01",
            "9999-12-31",
        ):
            with self.subTest(date=bad_date):
                response = self.client.get(self.create_url, {"date": bad_date})
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("start", response.context["form"].initial)

    def test_create_prefills_valid_param_when_other_is_invalid(self):
        self.client.force_login(self.secretary)
        expected_start = timezone.make_aware(
            datetime.combine(self.target_date, time(9, 0)),
            ALGIERS,
        )

        valid_patient = self.client.get(
            self.create_url,
            {"patient": self.patient.pk, "date": "1999-12-31"},
        )
        self.assertEqual(valid_patient.status_code, 200)
        self.assertEqual(
            valid_patient.context["form"].initial.get("patient"), self.patient.pk
        )
        self.assertNotIn("start", valid_patient.context["form"].initial)

        valid_date = self.client.get(
            self.create_url,
            {
                "patient": self.archived_patient.pk,
                "date": self.target_date.isoformat(),
            },
        )
        self.assertEqual(valid_date.status_code, 200)
        self.assertNotIn("patient", valid_date.context["form"].initial)
        self.assertEqual(
            valid_date.context["form"].initial.get("start"), expected_start
        )

    def test_get_upcoming_patient_appointments_filters_and_orders(self):
        now = timezone.now()
        past_appt = Appointment.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            start=now - timedelta(hours=2),
            end=now - timedelta(hours=1),
            reason="Passé",
            status=Appointment.Status.SCHEDULED,
            created_by=self.secretary,
        )
        cancelled_appt = Appointment.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            start=now + timedelta(days=1),
            end=now + timedelta(days=1, minutes=30),
            reason="Annulé",
            status=Appointment.Status.CANCELLED,
            created_by=self.secretary,
        )
        Appointment.objects.create(
            patient=self.other_patient,
            dentist=self.dentist,
            start=now + timedelta(days=1, hours=2),
            end=now + timedelta(days=1, hours=2, minutes=30),
            reason="Autre patient",
            status=Appointment.Status.SCHEDULED,
            created_by=self.secretary,
        )
        later_appt = Appointment.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            start=now + timedelta(days=3),
            end=now + timedelta(days=3, minutes=30),
            reason="Plus tard",
            status=Appointment.Status.SCHEDULED,
            created_by=self.secretary,
        )
        sooner_appt = Appointment.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            start=now + timedelta(days=2),
            end=now + timedelta(days=2, minutes=30),
            reason="Bientôt",
            status=Appointment.Status.ARRIVED,
            created_by=self.secretary,
        )

        result = list(get_upcoming_patient_appointments(self.patient))
        self.assertEqual(result, [sooner_appt, later_appt])
        self.assertNotIn(past_appt, result)
        self.assertNotIn(cancelled_appt, result)


class AppointmentWhatsAppTests(TestCase):
    def setUp(self):
        self.dentist = User.objects.create_user(
            username="dr_wa",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Amine",
            last_name="Benali",
        )
        self.secretary = User.objects.create_user(
            username="sec_wa",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Sara",
            last_name="Khelifi",
        )
        self.today = timezone.localdate()
        self.consent_date = self.today - timedelta(days=10)
        self.patient = Patient.objects.create(
            last_name="Mansouri",
            first_name="Karim",
            phone="05 50.12-34 56",
            consent_date=self.consent_date,
            allergies="Pénicilline",
            medical_history="Diabète type 2",
        )
        self.no_consent_patient = Patient.objects.create(
            last_name="Bensaid",
            first_name="Amira",
            phone="0661223344",
            consent_date=None,
        )
        self.archived_patient = Patient.objects.create(
            last_name="Zidane",
            first_name="Nadia",
            phone="0770112233",
            consent_date=self.consent_date,
            is_archived=True,
        )
        self.landline_patient = Patient.objects.create(
            last_name="Haddad",
            first_name="Omar",
            phone="021123456",
            consent_date=self.consent_date,
        )
        self.list_url = reverse("appointments:list")

    def _make_appt(
        self,
        patient=None,
        start=None,
        duration=30,
        status=Appointment.Status.SCHEDULED,
        reason="Extraction molaire sensible",
    ):
        appt_start = start or (timezone.now() + timedelta(days=1))
        return Appointment.objects.create(
            patient=patient or self.patient,
            dentist=self.dentist,
            start=appt_start,
            end=appt_start + timedelta(minutes=duration),
            reason=reason,
            status=status,
            created_by=self.secretary,
        )

    def test_normalize_dz_whatsapp_phone_valid_cases(self):
        valid_cases = [
            ("0550123456", "213550123456"),
            ("0661 22 33 44", "213661223344"),
            ("07.70.11.22.33", "213770112233"),
            ("05-50-12-34-56", "213550123456"),
            (" 05 50.12-34 56 ", "213550123456"),
            ("+213550123456", "213550123456"),
            ("+213 661-22.33 44", "213661223344"),
            ("+213 7 70 11 22 33", "213770112233"),
        ]
        for raw, expected in valid_cases:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_dz_whatsapp_phone(raw), expected)

    def test_normalize_dz_whatsapp_phone_invalid_cases(self):
        invalid_cases = [
            None,
            "",
            "   ",
            "021123456",
            "0211234567",
            "0412345678",
            "0812345678",
            "055012345",
            "05501234567",
            "00213550123456",
            "213550123456",
            "+2130550123456",
            "+21321123456",
            "+21355012345",
            "+33612345678",
            "05501234ab",
            "0550/123456",
            "(05)50123456",
            "٠٥٥٠١٢٣٤٥٦",
            "055012345٢",
            "055012345²",
        ]
        for raw in invalid_cases:
            with self.subTest(raw=raw):
                self.assertIsNone(normalize_dz_whatsapp_phone(raw))

    def test_build_whatsapp_reminder_url_format_and_privacy(self):
        now = datetime(2026, 12, 31, 10, 0, tzinfo=ALGIERS)
        start = datetime(2027, 1, 5, 14, 30, tzinfo=ALGIERS)
        appt = self._make_appt(start=start, reason="Détartrage et carie 36")

        url = build_whatsapp_reminder_url(appt, now=now)
        self.assertIsNotNone(url)
        self.assertTrue(url.startswith("https://wa.me/213550123456?text="))

        parsed = urlparse(url)
        self.assertEqual(parsed.scheme, "https")
        self.assertEqual(parsed.netloc, "wa.me")
        self.assertEqual(parsed.path, "/213550123456")

        text = parse_qs(parsed.query)["text"][0]
        self.assertIn("05/01/2027", text)
        self.assertIn("14:30", text)
        self.assertIn("cabinet dentaire", text)
        for forbidden in (
            appt.reason,
            "Détartrage",
            "carie",
            "36",
            self.patient.allergies,
            self.patient.medical_history,
            self.patient.last_name,
            self.patient.first_name,
        ):
            self.assertNotIn(forbidden, unquote(url))

    def test_build_whatsapp_reminder_url_rejects_ineligible_appointments(self):
        now = datetime(2026, 12, 31, 10, 0, tzinfo=ALGIERS)
        future = now + timedelta(hours=2)

        # RDV au moment exact de now : accepté (start >= now)
        exact_now = self._make_appt(start=now)
        self.assertIsNotNone(build_whatsapp_reminder_url(exact_now, now=now))

        # RDV passé (1 seconde après le début) : refusé
        self.assertIsNone(
            build_whatsapp_reminder_url(exact_now, now=now + timedelta(seconds=1))
        )

        # Statuts autres que SCHEDULED : refusés
        for status in (
            Appointment.Status.ARRIVED,
            Appointment.Status.DONE,
            Appointment.Status.ABSENT,
            Appointment.Status.CANCELLED,
        ):
            with self.subTest(status=status):
                appt = self._make_appt(
                    start=future + timedelta(hours=list(Appointment.Status.values).index(status)),
                    status=status,
                )
                self.assertIsNone(build_whatsapp_reminder_url(appt, now=now))

        # Patient sans consent_date, archivé ou numéro non convertible
        for idx, ineligible_patient in enumerate(
            (self.no_consent_patient, self.archived_patient, self.landline_patient)
        ):
            with self.subTest(patient=ineligible_patient.last_name):
                appt = self._make_appt(
                    patient=ineligible_patient,
                    start=future + timedelta(days=idx + 1),
                )
                self.assertIsNone(build_whatsapp_reminder_url(appt, now=now))

    def test_agenda_day_and_week_render_whatsapp_link_only_when_eligible(self):
        target_date = self.today + timedelta(days=2)
        base = timezone.make_aware(
            datetime.combine(target_date, time(9, 0)),
            ALGIERS,
        )
        eligible = self._make_appt(patient=self.patient, start=base, reason="Rappel OK")
        self._make_appt(
            patient=self.no_consent_patient,
            start=base + timedelta(hours=1),
            reason="Sans consentement",
        )
        self._make_appt(
            patient=self.archived_patient,
            start=base + timedelta(hours=2),
            reason="Archivé",
        )
        self._make_appt(
            patient=self.landline_patient,
            start=base + timedelta(hours=3),
            reason="Numéro fixe",
        )
        self._make_appt(
            patient=self.patient,
            start=base + timedelta(hours=4),
            status=Appointment.Status.ARRIVED,
            reason="Déjà arrivé",
        )
        expected_url = build_whatsapp_reminder_url(eligible)

        self.client.force_login(self.secretary)
        for view_mode in ("day", "week"):
            with self.subTest(view=view_mode):
                response = self.client.get(
                    self.list_url,
                    {"view": view_mode, "date": target_date.isoformat()},
                )
                self.assertEqual(response.status_code, 200)
                content = response.content.decode()
                self.assertEqual(content.count("https://wa.me/"), 1)
                self.assertContains(response, f'href="{expected_url}"')
                self.assertContains(response, 'target="_blank"')
                self.assertContains(response, 'rel="noopener noreferrer"')
                self.assertContains(response, "WhatsApp")


class AppointmentPastDateValidationTests(TestCase):
    def setUp(self):
        self.dentist = User.objects.create_user(
            username="dr_past",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Amine",
            last_name="Benali",
        )
        self.secretary = User.objects.create_user(
            username="sec_past",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Sara",
            last_name="Khelifi",
        )
        self.patient = Patient.objects.create(
            last_name="Mansouri",
            first_name="Karim",
            phone="0550001122",
        )
        self.create_url = reverse("appointments:create")
        self.client.force_login(self.secretary)

    def _payload(self, start_dt, duration=30, reason="Consultation"):
        return {
            "patient": self.patient.pk,
            "dentist": self.dentist.pk,
            "start": timezone.localtime(start_dt, ALGIERS).strftime("%Y-%m-%dT%H:%M"),
            "duration": duration,
            "reason": reason,
        }

    def test_create_past_appointment_rejected_with_grace_period(self):
        fixed_now = datetime(2026, 12, 31, 10, 30, 0, tzinfo=ALGIERS)
        with patch("django.utils.timezone.now", return_value=fixed_now):
            too_old = fixed_now - timedelta(minutes=16)
            response = self.client.post(self.create_url, self._payload(too_old))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, PAST_APPOINTMENT_ERROR_MESSAGE)
            self.assertIn("start", response.context["form"].errors)
            self.assertEqual(Appointment.objects.count(), 0)

            within_grace = fixed_now - timedelta(minutes=15)
            grace_response = self.client.post(
                self.create_url, self._payload(within_grace, reason="Sans RDV")
            )
            self.assertEqual(grace_response.status_code, 302)
            self.assertEqual(Appointment.objects.count(), 1)

    def test_create_future_appointment_accepted(self):
        fixed_now = datetime(2026, 12, 31, 10, 30, 0, tzinfo=ALGIERS)
        future_start = fixed_now + timedelta(days=2)
        with patch("django.utils.timezone.now", return_value=fixed_now):
            response = self.client.post(
                self.create_url, self._payload(future_start, reason="Contrôle")
            )
        self.assertEqual(response.status_code, 302)
        appt = Appointment.objects.get()
        self.assertEqual(appt.reason, "Contrôle")
        self.assertEqual(appt.start, future_start)

    def test_edit_reason_of_past_appointment_accepted_comparing_to_minute(self):
        old_start = datetime(2026, 12, 1, 9, 15, 42, 123456, tzinfo=ALGIERS)
        old_appt = Appointment.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            start=old_start,
            end=old_start + timedelta(minutes=30),
            reason="Ancien motif",
            status=Appointment.Status.DONE,
            created_by=self.secretary,
        )
        edit_url = reverse("appointments:edit", args=[old_appt.pk])
        fixed_now = datetime(2026, 12, 31, 10, 30, 0, tzinfo=ALGIERS)

        with patch("django.utils.timezone.now", return_value=fixed_now):
            response = self.client.post(
                edit_url,
                self._payload(old_start, reason="Motif corrigé"),
            )
        self.assertEqual(response.status_code, 302)
        old_appt.refresh_from_db()
        self.assertEqual(old_appt.reason, "Motif corrigé")
        self.assertEqual(
            timezone.localtime(old_appt.start, ALGIERS),
            old_start.replace(second=0, microsecond=0),
        )

    def test_move_appointment_to_past_rejected(self):
        fixed_now = datetime(2026, 12, 31, 10, 30, 0, tzinfo=ALGIERS)
        future_start = fixed_now + timedelta(days=2)
        future_appt = Appointment.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            start=future_start,
            end=future_start + timedelta(minutes=30),
            reason="Initial",
            status=Appointment.Status.SCHEDULED,
            created_by=self.secretary,
        )
        old_start = fixed_now - timedelta(days=5)
        old_appt = Appointment.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            start=old_start,
            end=old_start + timedelta(minutes=30),
            reason="Ancien",
            status=Appointment.Status.DONE,
            created_by=self.secretary,
        )

        with patch("django.utils.timezone.now", return_value=fixed_now):
            move_future_resp = self.client.post(
                reverse("appointments:edit", args=[future_appt.pk]),
                self._payload(fixed_now - timedelta(minutes=20), reason="Déplacé"),
            )
            self.assertEqual(move_future_resp.status_code, 200)
            self.assertContains(move_future_resp, PAST_APPOINTMENT_ERROR_MESSAGE)
            future_appt.refresh_from_db()
            self.assertEqual(future_appt.start, future_start)
            self.assertEqual(future_appt.reason, "Initial")

            move_old_resp = self.client.post(
                reverse("appointments:edit", args=[old_appt.pk]),
                self._payload(old_start - timedelta(hours=1), reason="Déplacé ancien"),
            )
            self.assertEqual(move_old_resp.status_code, 200)
            self.assertContains(move_old_resp, PAST_APPOINTMENT_ERROR_MESSAGE)
            old_appt.refresh_from_db()
            self.assertEqual(old_appt.start, old_start)
            self.assertEqual(old_appt.reason, "Ancien")

    def test_start_widget_min_set_on_create_only_and_refreshed(self):
        first_now = datetime(2026, 12, 31, 10, 30, 0, tzinfo=ALGIERS)
        second_now = datetime(2026, 12, 31, 10, 45, 0, tzinfo=ALGIERS)

        with patch("django.utils.timezone.now", return_value=first_now):
            resp1 = self.client.get(self.create_url)
            self.assertEqual(resp1.status_code, 200)
            self.assertEqual(
                resp1.context["form"].fields["start"].widget.attrs.get("min"),
                "2026-12-31T10:15",
            )
            self.assertContains(resp1, 'min="2026-12-31T10:15"')

        with patch("django.utils.timezone.now", return_value=second_now):
            resp2 = self.client.get(self.create_url)
            self.assertEqual(resp2.status_code, 200)
            self.assertEqual(
                resp2.context["form"].fields["start"].widget.attrs.get("min"),
                "2026-12-31T10:30",
            )

        old_appt = Appointment.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            start=first_now - timedelta(days=2),
            end=first_now - timedelta(days=2) + timedelta(minutes=30),
            reason="Ancien",
            status=Appointment.Status.DONE,
            created_by=self.secretary,
        )
        with patch("django.utils.timezone.now", return_value=second_now):
            edit_resp = self.client.get(
                reverse("appointments:edit", args=[old_appt.pk])
            )
            self.assertEqual(edit_resp.status_code, 200)
            self.assertNotIn(
                "min", edit_resp.context["form"].fields["start"].widget.attrs
            )
            form_default = AppointmentForm(instance=old_appt)
            self.assertNotIn("min", form_default.fields["start"].widget.attrs)

    def test_get_appointment_initial_handles_past_and_today_dates(self):
        # Jour passé : ignoré
        morning_now = datetime(2026, 12, 31, 8, 15, 0, tzinfo=ALGIERS)
        with patch("django.utils.timezone.now", return_value=morning_now):
            self.assertNotIn(
                "start", get_appointment_initial(raw_date="2026-12-30")
            )
            # Aujourd'hui avant 09:00 : 09:00
            self.assertEqual(
                get_appointment_initial(raw_date="2026-12-31")["start"],
                datetime(2026, 12, 31, 9, 0, tzinfo=ALGIERS),
            )
            # Jour futur : 09:00
            self.assertEqual(
                get_appointment_initial(raw_date="2027-01-02")["start"],
                datetime(2027, 1, 2, 9, 0, tzinfo=ALGIERS),
            )

        # Aujourd'hui après 09:00 : prochain quart d'heure
        cases = [
            (datetime(2026, 12, 31, 9, 0, 1, tzinfo=ALGIERS), datetime(2026, 12, 31, 9, 15, tzinfo=ALGIERS)),
            (datetime(2026, 12, 31, 14, 15, 0, tzinfo=ALGIERS), datetime(2026, 12, 31, 14, 30, tzinfo=ALGIERS)),
            (datetime(2026, 12, 31, 23, 44, 59, tzinfo=ALGIERS), datetime(2026, 12, 31, 23, 45, tzinfo=ALGIERS)),
        ]
        for current_now, expected_start in cases:
            with self.subTest(now=current_now):
                with patch("django.utils.timezone.now", return_value=current_now):
                    self.assertEqual(
                        get_appointment_initial(raw_date="2026-12-31")["start"],
                        expected_start,
                    )

        # Prochain quart d'heure le lendemain : rien
        for late_now in (
            datetime(2026, 12, 31, 23, 45, 0, tzinfo=ALGIERS),
            datetime(2026, 12, 31, 23, 59, 0, tzinfo=ALGIERS),
        ):
            with self.subTest(late_now=late_now):
                with patch("django.utils.timezone.now", return_value=late_now):
                    self.assertNotIn(
                        "start", get_appointment_initial(raw_date="2026-12-31")
                    )


class DashboardAndWorkflowTests(TestCase):
    def setUp(self):
        from decimal import Decimal
        from care.models import ActType, PerformedAct
        from payments.models import Payment

        self.Decimal = Decimal
        self.ActType = ActType
        self.PerformedAct = PerformedAct
        self.Payment = Payment

        self.dentist_a = User.objects.create_user(
            username="dr_wf_a",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Amine",
            last_name="Benali",
        )
        self.dentist_b = User.objects.create_user(
            username="dr_wf_b",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Lina",
            last_name="Toumi",
        )
        self.secretary = User.objects.create_user(
            username="sec_wf",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Sara",
            last_name="Khelifi",
        )
        self.admin_user = User.objects.create_superuser(
            username="admin_wf",
            email="admin_wf@example.test",
            password="test-password-123!",
        )

        self.patient_allergy = Patient.objects.create(
            last_name="Mansouri",
            first_name="Karim",
            phone="0550112233",
            allergies="Allergie pénicilline",
            medical_history="ANTECEDENT_SECRET_WF",
        )
        self.patient_two = Patient.objects.create(
            last_name="Boudiaf",
            first_name="Nadia",
            phone="0660112233",
        )
        self.archived_patient = Patient.objects.create(
            last_name="ArchiveWF",
            first_name="Yanis",
            phone="0770112233",
            is_archived=True,
        )

        self.act_type = ActType.objects.create(
            label="Détartrage WF",
            default_price=Decimal("4000.00"),
            is_active=True,
        )
        self.today = timezone.localdate()
        self.tz = timezone.get_current_timezone()
        PerformedAct.objects.create(
            patient=self.patient_allergy,
            dentist=self.dentist_a,
            act_type=self.act_type,
            date=self.today,
            price=Decimal("4000.00"),
            clinical_note="NOTE_CLINIQUE_DASHBOARD_SECRET",
        )
        Payment.objects.create(
            patient=self.patient_allergy,
            amount=Decimal("1500.00"),
            method=Payment.Method.CASH,
            received_by=self.secretary,
        )
        # Paiement annulé : exclu de "Encaissé aujourd'hui"
        Payment.objects.create(
            patient=self.patient_allergy,
            amount=Decimal("900.00"),
            method=Payment.Method.CARD,
            received_by=self.secretary,
            cancelled_at=timezone.now(),
            cancelled_by=self.dentist_a,
            cancel_reason="Erreur de saisie",
        )
        # Avance pour patient_two
        Payment.objects.create(
            patient=self.patient_two,
            amount=Decimal("500.00"),
            method=Payment.Method.CASH,
            received_by=self.secretary,
        )

        self.dashboard_url = reverse("dashboard")

    def _make_today_appt(
        self, *, dentist=None, patient=None, hour=9, minute=0, status=Appointment.Status.SCHEDULED, day_offset=0, reason="Consultation"
    ):
        target_day = self.today + timedelta(days=day_offset)
        start = timezone.make_aware(
            datetime.combine(target_day, time(hour, minute)),
            self.tz,
        )
        return Appointment.objects.create(
            patient=patient or self.patient_allergy,
            dentist=dentist or self.dentist_a,
            start=start,
            end=start + timedelta(minutes=30),
            reason=reason,
            status=status,
            created_by=self.secretary,
        )

    def test_db_partial_unique_constraint_allows_one_in_treatment_per_dentist(self):
        self._make_today_appt(
            dentist=self.dentist_a,
            hour=9,
            status=Appointment.Status.IN_TREATMENT,
        )
        # Autre dentiste : autorisé simultanément
        self._make_today_appt(
            dentist=self.dentist_b,
            hour=9,
            status=Appointment.Status.IN_TREATMENT,
        )
        # Même dentiste : bloqué par la contrainte unique partielle
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._make_today_appt(
                    dentist=self.dentist_a,
                    hour=10,
                    status=Appointment.Status.IN_TREATMENT,
                )

    def test_workflow_full_flow_and_permissions(self):
        appt = self._make_today_appt(dentist=self.dentist_a, hour=9)
        url = reverse("appointments:transition", args=[appt.pk])

        # GET refusé (405)
        self.client.force_login(self.secretary)
        self.assertEqual(self.client.get(url).status_code, 405)

        # Dentiste ne peut pas marquer Arrivé
        self.client.force_login(self.dentist_a)
        self.assertEqual(
            self.client.post(url, {"status": Appointment.Status.ARRIVED}).status_code,
            403,
        )
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.SCHEDULED)

        # Secrétaire marque Arrivé
        self.client.force_login(self.secretary)
        resp = self.client.post(url, {"status": Appointment.Status.ARRIVED}, follow=True)
        self.assertRedirects(resp, self.dashboard_url)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.ARRIVED)

        # Autre dentiste ne peut pas faire entrer
        self.client.force_login(self.dentist_b)
        self.assertEqual(
            self.client.post(
                url, {"status": Appointment.Status.IN_TREATMENT}
            ).status_code,
            403,
        )

        # Secrétaire fait entrer, puis remet en attente
        self.client.force_login(self.secretary)
        self.client.post(url, {"status": Appointment.Status.IN_TREATMENT})
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.IN_TREATMENT)

        # Dentiste ne peut pas remettre en attente
        self.client.force_login(self.dentist_a)
        self.assertEqual(
            self.client.post(url, {"status": Appointment.Status.ARRIVED}).status_code,
            403,
        )

        self.client.force_login(self.secretary)
        self.client.post(url, {"status": Appointment.Status.ARRIVED})
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.ARRIVED)

        # Dentiste du RDV fait entrer
        self.client.force_login(self.dentist_a)
        self.client.post(url, {"status": Appointment.Status.IN_TREATMENT})
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.IN_TREATMENT)

        # Secrétaire et autre dentiste ne peuvent pas terminer la séance
        self.client.force_login(self.secretary)
        self.assertEqual(
            self.client.post(
                url, {"status": Appointment.Status.AWAITING_PAYMENT}
            ).status_code,
            403,
        )
        self.client.force_login(self.dentist_b)
        self.assertEqual(
            self.client.post(
                url, {"status": Appointment.Status.AWAITING_PAYMENT}
            ).status_code,
            403,
        )

        # Dentiste du RDV termine la séance
        self.client.force_login(self.dentist_a)
        self.client.post(url, {"status": Appointment.Status.AWAITING_PAYMENT})
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.AWAITING_PAYMENT)

        # Dentiste ne peut pas clôturer
        self.assertEqual(
            self.client.post(url, {"status": Appointment.Status.DONE}).status_code,
            403,
        )

        # Secrétaire clôture
        self.client.force_login(self.secretary)
        self.client.post(url, {"status": Appointment.Status.DONE})
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.DONE)

    def test_invalid_transitions_are_refused(self):
        from django.utils.html import escape
        from .services import INVALID_TRANSITION_MESSAGE

        scheduled = self._make_today_appt(dentist=self.dentist_a, hour=9)
        arrived = self._make_today_appt(
            dentist=self.dentist_a, hour=10, status=Appointment.Status.ARRIVED
        )
        done = self._make_today_appt(
            dentist=self.dentist_a, hour=11, status=Appointment.Status.DONE
        )
        cancelled = self._make_today_appt(
            dentist=self.dentist_a, hour=12, status=Appointment.Status.CANCELLED
        )

        cases = [
            (self.secretary, scheduled, Appointment.Status.IN_TREATMENT),
            (self.secretary, scheduled, Appointment.Status.DONE),
            (self.secretary, arrived, Appointment.Status.DONE),
            (self.secretary, done, Appointment.Status.ARRIVED),
            (self.secretary, cancelled, Appointment.Status.ARRIVED),
            (self.secretary, scheduled, "INCONNU"),
        ]
        for actor, appt, target in cases:
            with self.subTest(current=appt.status, target=target):
                original_status = appt.status
                self.client.force_login(actor)
                resp = self.client.post(
                    reverse("appointments:transition", args=[appt.pk]),
                    {"status": target},
                    follow=True,
                )
                self.assertRedirects(resp, self.dashboard_url)
                self.assertContains(resp, escape(INVALID_TRANSITION_MESSAGE))
                appt.refresh_from_db()
                self.assertEqual(appt.status, original_status)

    def test_second_in_treatment_refused_cleanly_including_integrity_error(self):
        from .services import IN_TREATMENT_CONFLICT_MESSAGE

        self._make_today_appt(
            dentist=self.dentist_a,
            hour=9,
            status=Appointment.Status.IN_TREATMENT,
        )
        waiting = self._make_today_appt(
            dentist=self.dentist_a,
            hour=10,
            status=Appointment.Status.ARRIVED,
        )
        url = reverse("appointments:transition", args=[waiting.pk])

        # Refus par pré-vérification
        self.client.force_login(self.secretary)
        resp = self.client.post(
            url, {"status": Appointment.Status.IN_TREATMENT}, follow=True
        )
        self.assertRedirects(resp, self.dashboard_url)
        self.assertContains(resp, IN_TREATMENT_CONFLICT_MESSAGE)
        waiting.refresh_from_db()
        self.assertEqual(waiting.status, Appointment.Status.ARRIVED)

        # Simulation IntegrityError concurrente (dentist_b sans conflit préalable)
        waiting_b = self._make_today_appt(
            dentist=self.dentist_b,
            hour=10,
            status=Appointment.Status.ARRIVED,
        )
        url_b = reverse("appointments:transition", args=[waiting_b.pk])
        with patch.object(
            Appointment,
            "save",
            side_effect=IntegrityError("appointment_one_in_treatment_per_dentist"),
        ):
            with transaction.atomic():
                resp_b = self.client.post(
                    url_b,
                    {"status": Appointment.Status.IN_TREATMENT},
                    follow=True,
                )
        self.assertRedirects(resp_b, self.dashboard_url)
        self.assertContains(resp_b, IN_TREATMENT_CONFLICT_MESSAGE)
        waiting_b.refresh_from_db()
        self.assertEqual(waiting_b.status, Appointment.Status.ARRIVED)

    def test_agenda_locks_in_treatment_and_awaiting_payment(self):
        from django.utils.html import escape
        from .services import (
            AGENDA_FORBIDDEN_TARGET_STATUS_MESSAGE,
            AGENDA_LOCKED_EDIT_MESSAGE,
            AGENDA_LOCKED_STATUS_MESSAGE,
            update_appointment_status,
        )

        scheduled = self._make_today_appt(dentist=self.dentist_a, hour=9)
        in_tx = self._make_today_appt(
            dentist=self.dentist_a,
            hour=10,
            status=Appointment.Status.IN_TREATMENT,
            reason="En soins agenda",
        )
        awaiting = self._make_today_appt(
            dentist=self.dentist_a,
            hour=11,
            status=Appointment.Status.AWAITING_PAYMENT,
            reason="Attente paiement agenda",
        )

        self.client.force_login(self.secretary)
        # Vue jour : badge seul pour IN_TREATMENT et AWAITING_PAYMENT, options absentes du select
        day_resp = self.client.get(
            reverse("appointments:list"), {"date": self.today.isoformat()}
        )
        self.assertEqual(day_resp.status_code, 200)
        self.assertContains(day_resp, "En soins")
        self.assertContains(day_resp, "Attente de paiement")
        self.assertContains(day_resp, "Géré depuis le tableau de bord", count=2)
        self.assertNotContains(day_resp, f'<option value="IN_TREATMENT"')
        self.assertNotContains(day_resp, f'<option value="AWAITING_PAYMENT"')
        self.assertNotContains(
            day_resp, reverse("appointments:edit", args=[in_tx.pk])
        )
        self.assertNotContains(
            day_resp, reverse("appointments:edit", args=[awaiting.pk])
        )

        # Vue semaine : bouton Modifier masqué pour les RDV verrouillés
        week_resp = self.client.get(
            reverse("appointments:list"),
            {"view": "week", "date": self.today.isoformat()},
        )
        self.assertEqual(week_resp.status_code, 200)
        self.assertNotContains(
            week_resp, reverse("appointments:edit", args=[in_tx.pk])
        )
        self.assertNotContains(
            week_resp, reverse("appointments:edit", args=[awaiting.pk])
        )

        # Refus de choisir IN_TREATMENT / AWAITING_PAYMENT via agenda
        for target in (
            Appointment.Status.IN_TREATMENT,
            Appointment.Status.AWAITING_PAYMENT,
        ):
            resp = self.client.post(
                reverse("appointments:status", args=[scheduled.pk]),
                {"status": target},
                follow=True,
            )
            self.assertContains(resp, escape(AGENDA_FORBIDDEN_TARGET_STATUS_MESSAGE))
            scheduled.refresh_from_db()
            self.assertEqual(scheduled.status, Appointment.Status.SCHEDULED)

        # Refus de quitter IN_TREATMENT / AWAITING_PAYMENT via agenda (HTTP et service)
        for locked_appt in (in_tx, awaiting):
            original_status = locked_appt.status
            resp = self.client.post(
                reverse("appointments:status", args=[locked_appt.pk]),
                {"status": Appointment.Status.DONE},
                follow=True,
            )
            self.assertContains(resp, escape(AGENDA_LOCKED_STATUS_MESSAGE))
            locked_appt.refresh_from_db()
            self.assertEqual(locked_appt.status, original_status)

            with self.assertRaises(ValidationError):
                update_appointment_status(
                    locked_appt, Appointment.Status.DONE, self.secretary
                )

            # Modification GET et POST refusée
            edit_url = reverse("appointments:edit", args=[locked_appt.pk])
            get_edit = self.client.get(edit_url, follow=True)
            self.assertContains(get_edit, escape(AGENDA_LOCKED_EDIT_MESSAGE))
            post_edit = self.client.post(
                edit_url,
                {
                    "patient": self.patient_allergy.pk,
                    "dentist": self.dentist_a.pk,
                    "start": timezone.localtime(locked_appt.start, self.tz).strftime(
                        "%Y-%m-%dT%H:%M"
                    ),
                    "duration": 30,
                    "reason": "Modification interdite",
                },
                follow=True,
            )
            self.assertContains(post_edit, escape(AGENDA_LOCKED_EDIT_MESSAGE))
            locked_appt.refresh_from_db()
            self.assertNotEqual(locked_appt.reason, "Modification interdite")

    def test_dashboard_secretary_and_dentist_content_and_privacy(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        # Ancien RDV resté IN_TREATMENT (affiché) et ancien DONE (masqué)
        stuck_in_tx = self._make_today_appt(
            dentist=self.dentist_a,
            patient=self.patient_allergy,
            hour=9,
            day_offset=-1,
            status=Appointment.Status.IN_TREATMENT,
            reason="Soin hier",
        )
        self._make_today_appt(
            dentist=self.dentist_a,
            patient=self.patient_two,
            hour=11,
            day_offset=-1,
            status=Appointment.Status.DONE,
            reason="Terminé hier",
        )
        # RDV du jour
        self._make_today_appt(
            dentist=self.dentist_a,
            patient=self.patient_two,
            hour=10,
            status=Appointment.Status.ARRIVED,
            reason="En attente A",
        )
        awaiting_archived = self._make_today_appt(
            dentist=self.dentist_b,
            patient=self.archived_patient,
            hour=11,
            status=Appointment.Status.AWAITING_PAYMENT,
            reason="Clôture archivé",
        )

        # Vue secrétaire
        self.client.force_login(self.secretary)
        with CaptureQueriesContext(connection) as sec_ctx:
            sec_resp = self.client.get(self.dashboard_url)
        self.assertEqual(sec_resp.status_code, 200)
        sec_html = sec_resp.content.decode("utf-8")
        sec_sql = " ".join(q["sql"] for q in sec_ctx.captured_queries).lower()

        self.assertIn("Encaissé aujourd'hui", sec_html)
        self.assertIn("2000,00 DA", sec_html)  # 1500 + 500 (paiement annulé 900 exclu)
        self.assertIn("daily_summary", sec_resp.context)
        self.assertIn(
            f'{reverse("patients:detail", args=[self.patient_allergy.pk])}?from=dashboard',
            sec_html,
        )
        self.assertIn(
            f'{reverse("patients:detail", args=[self.patient_two.pk])}?from=dashboard',
            sec_html,
        )
        self.assertIn("Soin hier", sec_html)
        self.assertNotIn("Terminé hier", sec_html)
        self.assertIn("2500,00 DA", sec_html)  # reste dû Mansouri : 4000 - 1500
        self.assertIn("Avance 500,00 DA", sec_html)  # Boudiaf
        self.assertIn("0,00 DA", sec_html)  # archivé sans acte ni paiement
        self.assertIn("Remettre en attente", sec_html)
        self.assertIn("Clôturer", sec_html)
        self.assertIn("(archivé)", sec_html)
        self.assertNotIn(
            reverse("payments:create", args=[self.archived_patient.pk]), sec_html
        )
        # Aucune donnée sensible/clinique dans SQL ni HTML pour la secrétaire
        self.assertNotIn("clinical_note", sec_sql)
        self.assertNotIn("allergies", sec_sql)
        self.assertNotIn("medical_history", sec_sql)
        self.assertNotIn("NOTE_CLINIQUE_DASHBOARD_SECRET", sec_html)
        self.assertNotIn("Allergie pénicilline", sec_html)
        self.assertNotIn("ANTECEDENT_SECRET_WF", sec_html)

        # Vue dentiste A : patient en cours avec allergies en alerte + file d'attente
        self.client.force_login(self.dentist_a)
        with CaptureQueriesContext(connection) as dent_ctx:
            dent_resp = self.client.get(self.dashboard_url)
        self.assertEqual(dent_resp.status_code, 200)
        dent_html = dent_resp.content.decode("utf-8")
        dent_sql = " ".join(q["sql"] for q in dent_ctx.captured_queries).lower()

        # Montant encaissé absent du contexte, du HTML et du SQL pour le dentiste
        self.assertNotIn("daily_summary", dent_resp.context)
        self.assertNotIn("Encaissé aujourd'hui", dent_html)
        self.assertNotIn("2000,00 DA", dent_html)
        self.assertNotIn("payments_payment", dent_sql)
        self.assertIn("Allergie pénicilline", dent_html)
        self.assertIn("alert-danger", dent_html)
        self.assertIn("Soin hier", dent_html)
        self.assertIn("Saisir un acte", dent_html)
        self.assertIn("Terminer la séance", dent_html)
        self.assertIn(
            f'{reverse("care:create", args=[self.patient_allergy.pk])}?from=dashboard',
            dent_html,
        )
        self.assertIn(
            f'{reverse("patients:detail", args=[self.patient_allergy.pk])}?from=dashboard',
            dent_html,
        )
        self.assertIn(
            f'{reverse("patients:detail", args=[self.patient_two.pk])}?from=dashboard',
            dent_html,
        )
        self.assertIn("En attente A", dent_html)
        self.assertNotIn("Clôture archivé", dent_html)  # appartient au dentiste B
        self.assertNotIn("Terminé hier", dent_html)
        # Pas de note clinique ni d'antécédents sur le tableau de bord
        self.assertNotIn("clinical_note", dent_sql)
        self.assertNotIn("medical_history", dent_sql)
        self.assertNotIn("NOTE_CLINIQUE_DASHBOARD_SECRET", dent_html)
        self.assertNotIn("ANTECEDENT_SECRET_WF", dent_html)
        # Nombre constant/faible de requêtes (aucun lazy loading N+1 sur les rendez-vous)
        self.assertLessEqual(len(dent_ctx.captured_queries), 12)
        self.assertLessEqual(len(sec_ctx.captured_queries), 12)
        # Vérifie que stuck_in_tx et awaiting_archived existent bien
        self.assertEqual(stuck_in_tx.status, Appointment.Status.IN_TREATMENT)
        self.assertEqual(awaiting_archived.status, Appointment.Status.AWAITING_PAYMENT)

    def test_secretary_dashboard_encaisser_link_has_from_dashboard(self):
        self._make_today_appt(
            dentist=self.dentist_a,
            patient=self.patient_allergy,
            hour=14,
            status=Appointment.Status.AWAITING_PAYMENT,
            reason="Encaissement test",
        )
        self.client.force_login(self.secretary)
        resp = self.client.get(self.dashboard_url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(
            resp,
            f'href="{reverse("payments:create", args=[self.patient_allergy.pk])}?from=dashboard"',
        )

    def test_appointment_create_from_dashboard_preserves_and_returns_to_patient(self):
        self.client.force_login(self.secretary)
        detail_url = reverse("patients:detail", args=[self.patient_two.pk])
        create_url = f"{reverse('appointments:create')}?patient={self.patient_two.pk}&from=dashboard"

        # GET : champ caché et lien Annuler vers la fiche avec ?from=dashboard
        get_resp = self.client.get(create_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, '<input type="hidden" name="from" value="dashboard">')
        self.assertContains(get_resp, f'href="{detail_url}?from=dashboard"')

        # Erreur de validation : from=dashboard conservé
        err_resp = self.client.post(
            reverse("appointments:create"),
            {
                "from": "dashboard",
                "patient": self.patient_two.pk,
                "dentist": "",
                "start": "",
                "duration": 30,
                "reason": "Incomplet",
            },
        )
        self.assertEqual(err_resp.status_code, 200)
        self.assertContains(err_resp, '<input type="hidden" name="from" value="dashboard">')
        self.assertContains(err_resp, f'href="{detail_url}?from=dashboard"')

        # Création réussie : retour fiche avec ?from=dashboard (et non agenda)
        future_start = (self.today + timedelta(days=3)).isoformat() + "T10:00"
        ok_resp = self.client.post(
            reverse("appointments:create"),
            {
                "from": "dashboard",
                "patient": self.patient_two.pk,
                "dentist": self.dentist_a.pk,
                "start": future_start,
                "duration": 30,
                "reason": "RDV depuis fiche dashboard",
            },
        )
        self.assertRedirects(ok_resp, f"{detail_url}?from=dashboard")

        # Sans paramètre : retour agenda inchangé
        future_start_2 = (self.today + timedelta(days=3)).isoformat() + "T11:00"
        default_resp = self.client.post(
            reverse("appointments:create"),
            {
                "patient": self.patient_two.pk,
                "dentist": self.dentist_a.pk,
                "start": future_start_2,
                "duration": 30,
                "reason": "RDV normal",
            },
        )
        expected_day = (self.today + timedelta(days=3)).isoformat()
        self.assertRedirects(
            default_resp,
            f"{reverse('appointments:list')}?date={expected_day}",
        )

        # Valeur from inconnue / URL externe : ignorée, retour agenda
        for bad_from in ("DASHBOARD", "other", "https://evil.example"):
            with self.subTest(bad_from=bad_from):
                bad_get = self.client.get(
                    f"{reverse('appointments:create')}?patient={self.patient_two.pk}&from={bad_from}"
                )
                self.assertEqual(bad_get.status_code, 200)
                self.assertNotContains(bad_get, 'name="from"')
                self.assertContains(bad_get, f'href="{reverse("appointments:list")}"')
