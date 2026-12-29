from datetime import datetime, time, timedelta
from unittest.mock import patch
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

from .models import Appointment
from .services import OVERLAP_ERROR_MESSAGE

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
        start_str = f"{self.today.isoformat()}T14:00"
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
        self._make_appt(dentist=self.dentist_a, hour=9, minute=0, duration=30)
        self.client.force_login(self.secretary)

        overlap_response = self.client.post(
            self.create_url,
            {
                "patient": self.patient.pk,
                "dentist": self.dentist_a.pk,
                "start": f"{self.today.isoformat()}T09:15",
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
                "start": f"{self.today.isoformat()}T09:30",
                "duration": "30",
                "reason": "Juste après",
            },
        )
        self.assertEqual(consecutive_response.status_code, 302)
        self.assertEqual(Appointment.objects.count(), 2)

        # Créneau annulé réutilisable
        self._make_appt(
            dentist=self.dentist_a,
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
                "start": f"{self.today.isoformat()}T11:00",
                "duration": "30",
                "reason": "Reprise créneau",
            },
        )
        self.assertEqual(reused_response.status_code, 302)
        self.assertEqual(Appointment.objects.count(), 4)

    def test_concurrent_integrity_error_is_handled_without_500(self):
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
                    "start": f"{self.today.isoformat()}T15:00",
                    "duration": "30",
                    "reason": "Conflit simultané",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, OVERLAP_ERROR_MESSAGE)
        self.assertEqual(Appointment.objects.count(), 0)
