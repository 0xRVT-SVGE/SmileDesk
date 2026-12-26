from django.core.exceptions import ValidationError
from django.test import TestCase

from .models import Patient


class PatientModelTests(TestCase):
    def test_create_patient_with_required_fields_and_defaults(self):
        patient = Patient(
            last_name="Benali",
            first_name="Yasmine",
            phone="0550123456",
        )
        patient.full_clean()
        patient.save()
        patient.refresh_from_db()

        self.assertEqual(patient.last_name, "Benali")
        self.assertEqual(patient.first_name, "Yasmine")
        self.assertEqual(patient.phone, "0550123456")
        self.assertIsNone(patient.birth_date)
        self.assertEqual(patient.allergies, "")
        self.assertEqual(patient.medical_history, "")
        self.assertIsNone(patient.consent_date)
        self.assertFalse(patient.is_archived)
        self.assertIsNotNone(patient.created_at)

    def test_required_fields_rejected_when_blank(self):
        patient = Patient(last_name="", first_name="", phone="")
        with self.assertRaises(ValidationError) as ctx:
            patient.full_clean()
        for field in ("last_name", "first_name", "phone"):
            self.assertIn(field, ctx.exception.message_dict)
