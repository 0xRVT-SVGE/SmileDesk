from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from accounts.models import User
from patients.models import Patient

from .models import Appointment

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
