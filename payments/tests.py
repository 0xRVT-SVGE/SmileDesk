from datetime import timedelta
from decimal import Decimal

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from care.models import ActType, PerformedAct
from patients.models import Patient

from .forms import CANCEL_PAYMENT_REASON_CHOICES
from .models import Payment
from .services import balance, cancel_payment, create_payment


class PaymentModelTests(TestCase):
    def setUp(self):
        self.dentist = User.objects.create_user(
            username="dr_pay",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Amine",
            last_name="Benali",
        )
        self.secretary = User.objects.create_user(
            username="sec_pay",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Sara",
            last_name="Khelifi",
        )
        self.admin_user = User.objects.create_superuser(
            username="admin_pay",
            email="admin_pay@example.test",
            password="test-password-123!",
        )
        self.patient = Patient.objects.create(
            last_name="Mansouri",
            first_name="Karim",
            phone="0550001122",
        )

    def test_valid_methods_and_default_paid_at(self):
        before = timezone.now() - timedelta(seconds=1)
        for method in (
            Payment.Method.CASH,
            Payment.Method.CARD,
            Payment.Method.OTHER,
        ):
            payment = Payment(
                patient=self.patient,
                amount=Decimal("1000.00"),
                method=method,
                received_by=self.secretary,
            )
            payment.full_clean()
            payment.save()
            self.assertIsNotNone(payment.paid_at)
            self.assertGreaterEqual(payment.paid_at, before)
            self.assertFalse(payment.is_cancelled)

    def test_zero_and_negative_amount_rejected(self):
        for bad_amount in (Decimal("0.00"), Decimal("-500.00"), Decimal("-0.01")):
            payment = Payment(
                patient=self.patient,
                amount=bad_amount,
                method=Payment.Method.CASH,
                received_by=self.secretary,
            )
            with self.assertRaises(ValidationError) as ctx:
                payment.full_clean()
            self.assertIn("amount", ctx.exception.message_dict)

            with self.assertRaises(IntegrityError):
                with transaction.atomic():
                    Payment.objects.create(
                        patient=self.patient,
                        amount=bad_amount,
                        method=Payment.Method.CASH,
                        received_by=self.secretary,
                    )

    def test_protect_on_foreign_keys(self):
        payment = Payment.objects.create(
            patient=self.patient,
            amount=Decimal("2000.00"),
            method=Payment.Method.CARD,
            received_by=self.secretary,
            cancelled_at=timezone.now(),
            cancelled_by=self.dentist,
            cancel_reason="Erreur de saisie",
        )
        self.assertTrue(payment.is_cancelled)

        with self.assertRaises(ProtectedError):
            self.patient.delete()
        with self.assertRaises(ProtectedError):
            self.secretary.delete()
        with self.assertRaises(ProtectedError):
            self.dentist.delete()

    def test_cancellation_consistency_and_role_in_clean(self):
        no_role_payment = Payment(
            patient=self.patient,
            amount=Decimal("500.00"),
            method=Payment.Method.OTHER,
            received_by=self.admin_user,
        )
        with self.assertRaises(ValidationError) as ctx:
            no_role_payment.full_clean()
        self.assertIn("received_by", ctx.exception.message_dict)

        missing_details = Payment(
            patient=self.patient,
            amount=Decimal("500.00"),
            method=Payment.Method.CASH,
            received_by=self.dentist,
            cancelled_at=timezone.now(),
        )
        with self.assertRaises(ValidationError) as ctx:
            missing_details.full_clean()
        self.assertIn("cancelled_by", ctx.exception.message_dict)
        self.assertIn("cancel_reason", ctx.exception.message_dict)

        orphan_reason = Payment(
            patient=self.patient,
            amount=Decimal("500.00"),
            method=Payment.Method.CASH,
            received_by=self.dentist,
            cancel_reason="Motif sans date",
        )
        with self.assertRaises(ValidationError) as ctx:
            orphan_reason.full_clean()
        self.assertIn("cancel_reason", ctx.exception.message_dict)

    def test_not_registered_in_admin(self):
        self.assertNotIn(Payment, admin.site._registry)


class BalanceAndServiceTests(TestCase):
    def setUp(self):
        self.dentist = User.objects.create_user(
            username="dr_bal",
            password="test-password-123!",
            role=User.Role.DENTIST,
        )
        self.secretary = User.objects.create_user(
            username="sec_bal",
            password="test-password-123!",
            role=User.Role.SECRETARY,
        )
        self.patient = Patient.objects.create(
            last_name="Boudiaf",
            first_name="Yasmine",
            phone="0660112233",
        )
        self.act_type = ActType.objects.create(
            label="Couronne",
            default_price=Decimal("5000.00"),
        )

    def test_balance_zero_when_empty(self):
        result = balance(self.patient)
        self.assertEqual(result, Decimal("0.00"))
        self.assertIsInstance(result, Decimal)

    def test_balance_5000_minus_2000_equals_3000(self):
        PerformedAct.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            act_type=self.act_type,
            price=Decimal("5000.00"),
        )
        create_payment(
            patient=self.patient,
            received_by=self.secretary,
            amount=Decimal("2000.00"),
            method=Payment.Method.CASH,
        )
        result = balance(self.patient)
        self.assertEqual(result, Decimal("3000.00"))
        self.assertIsInstance(result, Decimal)

    def test_balance_negative_is_advance(self):
        PerformedAct.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            act_type=self.act_type,
            price=Decimal("2000.00"),
        )
        create_payment(
            patient=self.patient,
            received_by=self.secretary,
            amount=Decimal("5000.00"),
            method=Payment.Method.CARD,
        )
        result = balance(self.patient)
        self.assertEqual(result, Decimal("-3000.00"))
        self.assertIsInstance(result, Decimal)

    def test_balance_excludes_cancelled_acts_and_payments(self):
        PerformedAct.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            act_type=self.act_type,
            price=Decimal("5000.00"),
        )
        PerformedAct.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            act_type=self.act_type,
            price=Decimal("4000.00"),
            cancelled_at=timezone.now(),
            cancelled_by=self.dentist,
            cancel_reason="Annulé",
        )
        create_payment(
            patient=self.patient,
            received_by=self.secretary,
            amount=Decimal("2000.00"),
            method=Payment.Method.CASH,
        )
        cancelled_payment = create_payment(
            patient=self.patient,
            received_by=self.secretary,
            amount=Decimal("1500.00"),
            method=Payment.Method.OTHER,
        )
        cancel_payment(
            payment_id=cancelled_payment.pk,
            user=self.dentist,
            reason="Doublon",
        )
        self.assertEqual(balance(self.patient), Decimal("3000.00"))

    def test_cancel_payment_rules(self):
        payment = create_payment(
            patient=self.patient,
            received_by=self.secretary,
            amount=Decimal("1000.00"),
            method=Payment.Method.CASH,
        )
        with self.assertRaises(ValidationError):
            cancel_payment(
                payment_id=payment.pk,
                user=self.secretary,
                reason="Tentative secrétaire",
            )
        with self.assertRaises(ValidationError):
            cancel_payment(
                payment_id=payment.pk,
                user=self.dentist,
                reason="   ",
            )

        cancelled = cancel_payment(
            payment_id=payment.pk,
            user=self.dentist,
            reason="Montant erroné",
        )
        self.assertTrue(cancelled.is_cancelled)
        self.assertEqual(cancelled.cancelled_by, self.dentist)

        with self.assertRaises(ValidationError):
            cancel_payment(
                payment_id=payment.pk,
                user=self.dentist,
                reason="Deuxième annulation",
            )


class PaymentViewsTests(TestCase):
    def setUp(self):
        self.dentist = User.objects.create_user(
            username="dr_view",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Nadir",
            last_name="Saidi",
        )
        self.secretary = User.objects.create_user(
            username="sec_view",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Lina",
            last_name="Amrani",
        )
        self.admin_user = User.objects.create_superuser(
            username="admin_view",
            email="admin_view@example.test",
            password="test-password-123!",
        )
        self.patient = Patient.objects.create(
            last_name="Haddad",
            first_name="Sofiane",
            phone="0770998877",
        )
        self.archived_patient = Patient.objects.create(
            last_name="Ancien",
            first_name="Patient",
            phone="0770111111",
            is_archived=True,
        )
        self.act_type = ActType.objects.create(
            label="Détartrage",
            default_price=Decimal("5000.00"),
        )

    def test_create_payment_allowed_for_dentist_and_secretary(self):
        url = reverse("payments:create", args=[self.patient.pk])

        self.client.force_login(self.secretary)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        post_response = self.client.post(
            url,
            {
                "amount": "2000.00",
                "method": Payment.Method.CASH,
                "received_by": self.dentist.pk,  # doit être ignoré
            },
        )
        self.assertRedirects(
            post_response,
            reverse("patients:detail", args=[self.patient.pk]),
        )
        payment = Payment.objects.get()
        self.assertEqual(payment.amount, Decimal("2000.00"))
        self.assertEqual(payment.method, Payment.Method.CASH)
        self.assertEqual(payment.received_by, self.secretary)

        self.client.force_login(self.dentist)
        post_response_d = self.client.post(
            url,
            {"amount": "1500.00", "method": Payment.Method.CARD},
        )
        self.assertRedirects(
            post_response_d,
            reverse("patients:detail", args=[self.patient.pk]),
        )
        latest = Payment.objects.order_by("-id").first()
        self.assertEqual(latest.received_by, self.dentist)

    def test_create_payment_rejects_non_positive_amount(self):
        url = reverse("payments:create", args=[self.patient.pk])
        self.client.force_login(self.secretary)
        for bad_amount in ("0", "0.00", "-100"):
            response = self.client.post(
                url,
                {"amount": bad_amount, "method": Payment.Method.CASH},
            )
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Le montant doit être strictement positif.")
        self.assertEqual(Payment.objects.count(), 0)

    def test_create_payment_permissions_and_archived_404(self):
        url = reverse("payments:create", args=[self.patient.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(url).status_code, 403)

        archived_url = reverse("payments:create", args=[self.archived_patient.pk])
        self.client.force_login(self.dentist)
        self.assertEqual(self.client.get(archived_url).status_code, 404)
        self.assertEqual(
            self.client.post(
                archived_url,
                {"amount": "1000.00", "method": Payment.Method.CASH},
            ).status_code,
            404,
        )

    def test_secretary_cannot_cancel_payment(self):
        payment = create_payment(
            patient=self.patient,
            received_by=self.secretary,
            amount=Decimal("2000.00"),
            method=Payment.Method.CASH,
        )
        cancel_url = reverse("payments:cancel", args=[payment.pk])
        self.client.force_login(self.secretary)
        response = self.client.post(cancel_url, {"reason": "Erreur"})
        self.assertEqual(response.status_code, 403)
        payment.refresh_from_db()
        self.assertFalse(payment.is_cancelled)

    def test_dentist_cancel_payment_post_rules(self):
        payment = create_payment(
            patient=self.patient,
            received_by=self.secretary,
            amount=Decimal("2000.00"),
            method=Payment.Method.CASH,
        )
        cancel_url = reverse("payments:cancel", args=[payment.pk])
        self.client.force_login(self.dentist)

        self.assertEqual(self.client.get(cancel_url).status_code, 405)

        for bad_reason, expected_msg in (
            ("", "Le motif d&#x27;annulation est obligatoire."),
            ("   ", "Veuillez choisir un motif d&#x27;annulation valide."),
            ("Note libre interdite", "Veuillez choisir un motif d&#x27;annulation valide."),
        ):
            with self.subTest(reason=repr(bad_reason)):
                bad_response = self.client.post(
                    cancel_url, {"reason": bad_reason}, follow=True
                )
                self.assertContains(bad_response, expected_msg)
                payment.refresh_from_db()
                self.assertFalse(payment.is_cancelled)

        ok_response = self.client.post(
            cancel_url,
            {"reason": "Remboursement"},
            follow=True,
        )
        self.assertContains(ok_response, "a été annulé")
        payment.refresh_from_db()
        self.assertTrue(payment.is_cancelled)
        self.assertEqual(payment.cancelled_by, self.dentist)
        self.assertEqual(payment.cancel_reason, "Remboursement")
        cancelled_at = payment.cancelled_at

        double_cancel = self.client.post(
            cancel_url,
            {"reason": "Doublon"},
            follow=True,
        )
        self.assertContains(double_cancel, "déjà annulé")
        payment.refresh_from_db()
        self.assertEqual(payment.cancelled_at, cancelled_at)
        self.assertEqual(payment.cancel_reason, "Remboursement")

    def test_cancel_payment_modal_uses_select_with_predefined_choices(self):
        payment = create_payment(
            patient=self.patient,
            received_by=self.secretary,
            amount=Decimal("2000.00"),
            method=Payment.Method.CASH,
        )
        detail_url = reverse("patients:detail", args=[self.patient.pk])

        self.client.force_login(self.dentist)
        dent_resp = self.client.get(detail_url)
        self.assertContains(dent_resp, f'<select id="cancelPaymentReason-{payment.pk}"')
        self.assertNotContains(dent_resp, f'<textarea id="cancelPaymentReason-{payment.pk}"')
        for value, label in CANCEL_PAYMENT_REASON_CHOICES:
            self.assertContains(dent_resp, f'<option value="{value}">{label}</option>')

        self.client.force_login(self.secretary)
        sec_resp = self.client.get(detail_url)
        self.assertEqual(sec_resp.context["cancel_payment_reason_choices"], ())
        self.assertNotContains(sec_resp, f'cancelPaymentReason-{payment.pk}')

    def test_cancel_archived_patient_payment_404(self):
        payment = Payment.objects.create(
            patient=self.archived_patient,
            amount=Decimal("1000.00"),
            method=Payment.Method.CASH,
            received_by=self.secretary,
        )
        self.client.force_login(self.dentist)
        response = self.client.post(
            reverse("payments:cancel", args=[payment.pk]),
            {"reason": "Test"},
        )
        self.assertEqual(response.status_code, 404)

    def test_patient_detail_shows_balance_and_archive_warning(self):
        detail_url = reverse("patients:detail", args=[self.patient.pk])

        # Solde nul : pas d'avertissement d'archivage
        self.client.force_login(self.secretary)
        response = self.client.get(detail_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Soldé : 0,00 DA")
        self.assertNotContains(response, "reste dû de")
        self.assertNotContains(response, "dispose d'une avance de")

        # Reste dû 3 000.00 DA
        PerformedAct.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            act_type=self.act_type,
            price=Decimal("5000.00"),
        )
        payment = create_payment(
            patient=self.patient,
            received_by=self.secretary,
            amount=Decimal("2000.00"),
            method=Payment.Method.CASH,
        )

        # Secrétaire : voit le reste dû et l'avertissement, pas le bouton d'annulation
        sec_resp = self.client.get(detail_url)
        self.assertContains(sec_resp, "Reste dû : 3000,00 DA")
        self.assertContains(sec_resp, "Attention : ce patient a un reste dû de")
        self.assertNotContains(sec_resp, f"cancelPaymentModal-{payment.pk}")

        # Dentiste : voit le bouton d'annulation
        self.client.force_login(self.dentist)
        dent_resp = self.client.get(detail_url)
        self.assertContains(dent_resp, "Reste dû : 3000,00 DA")
        self.assertContains(dent_resp, f"cancelPaymentModal-{payment.pk}")

        # Avance de 1 000.00 DA
        create_payment(
            patient=self.patient,
            received_by=self.secretary,
            amount=Decimal("4000.00"),
            method=Payment.Method.CARD,
        )
        adv_resp = self.client.get(detail_url)
        self.assertContains(adv_resp, "Avance : 1000,00 DA")
        self.assertContains(adv_resp, "dispose d'une avance de")
