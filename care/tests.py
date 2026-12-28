from decimal import Decimal

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import RequestFactory, TestCase
from django.utils import timezone

from accounts.models import User
from patients.models import Patient

from .admin import ActTypeAdmin
from .models import ActType, PerformedAct


class ActTypeModelTests(TestCase):
    def test_zero_and_positive_default_price_accepted(self):
        free_act = ActType(label="Contrôle gratuit", default_price=Decimal("0.00"))
        free_act.full_clean()
        free_act.save()

        paid_act = ActType(label="Détartrage", default_price=Decimal("3000.00"))
        paid_act.full_clean()
        paid_act.save()

        self.assertEqual(free_act.default_price, Decimal("0.00"))
        self.assertTrue(paid_act.is_active)

    def test_negative_default_price_rejected(self):
        act_type = ActType(label="Invalide", default_price=Decimal("-100.00"))
        with self.assertRaises(ValidationError) as ctx:
            act_type.full_clean()
        self.assertIn("default_price", ctx.exception.message_dict)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ActType.objects.create(
                    label="Invalide DB",
                    default_price=Decimal("-0.01"),
                )

    def test_admin_registers_only_act_type_without_delete(self):
        self.assertIn(ActType, admin.site._registry)
        self.assertNotIn(PerformedAct, admin.site._registry)
        self.assertNotIn(Patient, admin.site._registry)

        model_admin = admin.site._registry[ActType]
        self.assertIsInstance(model_admin, ActTypeAdmin)
        self.assertIsNone(model_admin.actions)

        request = RequestFactory().get("/admin/care/acttype/")
        request.user = User.objects.create_superuser(
            username="admin_care",
            email="admin_care@example.test",
            password="test-password-123!",
        )
        self.assertFalse(model_admin.has_delete_permission(request))


class PerformedActModelTests(TestCase):
    def setUp(self):
        self.patient = Patient.objects.create(
            last_name="Kaci",
            first_name="Amine",
            phone="0661000000",
        )
        self.dentist = User.objects.create_user(
            username="dr_kaci",
            password="test-password-123!",
            role=User.Role.DENTIST,
        )
        self.secretary = User.objects.create_user(
            username="sec_kaci",
            password="test-password-123!",
            role=User.Role.SECRETARY,
        )
        self.admin_user = User.objects.create_superuser(
            username="admin_tech",
            email="admin_tech@example.test",
            password="test-password-123!",
        )
        self.act_type = ActType.objects.create(
            label="Composite",
            default_price=Decimal("5000.00"),
        )

    def _make_act(self, **overrides):
        defaults = {
            "patient": self.patient,
            "dentist": self.dentist,
            "act_type": self.act_type,
            "price": Decimal("5000.00"),
            "tooth": "",
        }
        defaults.update(overrides)
        return PerformedAct(**defaults)

    def test_tooth_optional_and_valid_fdi_accepted(self):
        for tooth in ("", "11", "18", "48", "51", "85"):
            with self.subTest(tooth=tooth):
                act = self._make_act(tooth=tooth)
                act.full_clean()
                act.save()
                self.assertEqual(act.tooth, tooth)
                self.assertFalse(act.is_cancelled)

    def test_invalid_fdi_tooth_rejected(self):
        for tooth in ("0", "10", "19", "56", "86", "99", "ab"):
            with self.subTest(tooth=tooth):
                act = self._make_act(tooth=tooth)
                with self.assertRaises(ValidationError) as ctx:
                    act.full_clean()
                self.assertIn("tooth", ctx.exception.message_dict)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._make_act(tooth="99").save()

    def test_price_non_negative_validated_and_independent_of_catalogue(self):
        free_act = self._make_act(price=Decimal("0.00"))
        free_act.full_clean()
        free_act.save()

        negative_act = self._make_act(price=Decimal("-1.00"))
        with self.assertRaises(ValidationError) as ctx:
            negative_act.full_clean()
        self.assertIn("price", ctx.exception.message_dict)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self._make_act(price=Decimal("-0.01")).save()

        stored_act = self._make_act(price=self.act_type.default_price)
        stored_act.full_clean()
        stored_act.save()

        self.act_type.default_price = Decimal("6500.00")
        self.act_type.save()
        stored_act.refresh_from_db()
        self.assertEqual(stored_act.price, Decimal("5000.00"))

    def test_dentist_role_required(self):
        for invalid_user in (self.secretary, self.admin_user):
            with self.subTest(username=invalid_user.username):
                act = self._make_act(dentist=invalid_user)
                with self.assertRaises(ValidationError) as ctx:
                    act.full_clean()
                self.assertIn("dentist", ctx.exception.message_dict)

    def test_cancellation_fields_consistency(self):
        incomplete = self._make_act(cancelled_at=timezone.now())
        with self.assertRaises(ValidationError) as ctx:
            incomplete.full_clean()
        self.assertIn("cancelled_by", ctx.exception.message_dict)
        self.assertIn("cancel_reason", ctx.exception.message_dict)

        orphan = self._make_act(
            cancelled_by=self.dentist,
            cancel_reason="Erreur de saisie",
        )
        with self.assertRaises(ValidationError) as ctx:
            orphan.full_clean()
        self.assertIn("cancelled_by", ctx.exception.message_dict)
        self.assertIn("cancel_reason", ctx.exception.message_dict)

        valid_cancelled = self._make_act(
            cancelled_at=timezone.now(),
            cancelled_by=self.dentist,
            cancel_reason="Erreur de saisie",
        )
        valid_cancelled.full_clean()
        valid_cancelled.save()
        self.assertTrue(valid_cancelled.is_cancelled)

    def test_foreign_keys_use_protect(self):
        act = self._make_act(
            cancelled_at=timezone.now(),
            cancelled_by=self.admin_user,
            cancel_reason="Doublon",
        )
        act.full_clean()
        act.save()

        for obj in (self.patient, self.dentist, self.act_type, self.admin_user):
            with self.subTest(obj=type(obj).__name__):
                with self.assertRaises(ProtectedError):
                    obj.delete()
