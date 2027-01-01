from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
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


class PaymentSummaryTests(TestCase):
    def setUp(self):
        self.dentist = User.objects.create_user(
            username="dr_sum",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Amine",
            last_name="Benali",
        )
        self.secretary = User.objects.create_user(
            username="sec_sum",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Sara",
            last_name="Khelifi",
        )
        self.admin_user = User.objects.create_superuser(
            username="admin_sum",
            email="admin_sum@example.test",
            password="test-password-123!",
        )
        self.act_type = ActType.objects.create(
            label="Soin test",
            default_price=Decimal("3000.00"),
        )
        self.url = reverse("payments:summary")
        self.today = timezone.localdate()
        self.tz = timezone.get_current_timezone()

    def _aware(self, target_date, hour, minute=0):
        return timezone.make_aware(
            datetime.combine(target_date, time(hour, minute)),
            self.tz,
        )

    def test_permissions_and_http_method(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(self.url).status_code, 403)

        for user in (self.dentist, self.secretary):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.url).status_code, 200)
                self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_daily_summary_defaults_to_today_and_excludes_cancelled(self):
        patient = Patient.objects.create(
            last_name="Ziani",
            first_name="Mourad",
            phone="0550112233",
        )
        other_day = self.today - timedelta(days=1)

        Payment.objects.create(
            patient=patient,
            amount=Decimal("2000.00"),
            method=Payment.Method.CASH,
            paid_at=self._aware(self.today, 9, 30),
            received_by=self.secretary,
        )
        Payment.objects.create(
            patient=patient,
            amount=Decimal("1500.50"),
            method=Payment.Method.CASH,
            paid_at=self._aware(self.today, 14, 0),
            received_by=self.dentist,
        )
        Payment.objects.create(
            patient=patient,
            amount=Decimal("4000.00"),
            method=Payment.Method.CARD,
            paid_at=self._aware(self.today, 16, 15),
            received_by=self.secretary,
        )
        # Paiement annulé du jour : exclu des encaissements et des totaux
        Payment.objects.create(
            patient=patient,
            amount=Decimal("9000.00"),
            method=Payment.Method.OTHER,
            paid_at=self._aware(self.today, 11, 0),
            received_by=self.secretary,
            cancelled_at=self._aware(self.today, 15, 45),
            cancelled_by=self.dentist,
            cancel_reason="Erreur de saisie",
        )
        # Paiement de la veille : exclu de la vue d'aujourd'hui
        Payment.objects.create(
            patient=patient,
            amount=Decimal("500.00"),
            method=Payment.Method.OTHER,
            paid_at=self._aware(other_day, 23, 59),
            received_by=self.secretary,
        )

        self.client.force_login(self.secretary)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_date"], self.today)

        summary = response.context["daily_summary"]
        self.assertEqual(summary["total"], Decimal("7500.50"))
        self.assertEqual(summary["count"], 3)
        by_method = {entry["method"]: entry for entry in summary["by_method"]}
        self.assertEqual(by_method[Payment.Method.CASH]["total"], Decimal("3500.50"))
        self.assertEqual(by_method[Payment.Method.CASH]["count"], 2)
        self.assertEqual(by_method[Payment.Method.CARD]["total"], Decimal("4000.00"))
        self.assertEqual(by_method[Payment.Method.CARD]["count"], 1)
        self.assertEqual(by_method[Payment.Method.OTHER]["total"], Decimal("0.00"))
        self.assertEqual(by_method[Payment.Method.OTHER]["count"], 0)
        html = response.content.decode("utf-8")
        encaissements_html = html.split("Encaissements du ", 1)[1].split(
            "Paiements annulés ce jour", 1
        )[0]
        cancelled_html = html.split("Paiements annulés ce jour", 1)[1].split(
            "Patients avec reste dû", 1
        )[0]
        self.assertNotIn("9000,00 DA", encaissements_html)
        self.assertIn("9000,00 DA", cancelled_html)
        self.assertContains(response, "7500,50 DA")

        # Filtrage sur la veille
        prev_resp = self.client.get(f"{self.url}?date={other_day.isoformat()}")
        self.assertEqual(prev_resp.status_code, 200)
        self.assertEqual(prev_resp.context["selected_date"], other_day)
        self.assertEqual(prev_resp.context["daily_summary"]["total"], Decimal("500.00"))
        self.assertEqual(prev_resp.context["daily_summary"]["count"], 1)
        self.assertEqual(prev_resp.context["cancelled_payments"], [])
        self.assertContains(prev_resp, "Aucun paiement annulé pour cette journée.")

    def test_cancelled_payments_section_filters_by_cancelled_at_and_keeps_totals(self):
        active_patient = Patient.objects.create(
            last_name="Kaci",
            first_name="Nadia",
            phone="0550223344",
        )
        archived_patient = Patient.objects.create(
            last_name="Lounis",
            first_name="Omar",
            phone="0550334455",
            is_archived=True,
        )
        yesterday = self.today - timedelta(days=1)
        tomorrow = self.today + timedelta(days=1)

        # Paiement encaissé aujourd'hui et non annulé (doit rester seul dans les totaux)
        PerformedAct.objects.create(
            patient=active_patient,
            dentist=self.dentist,
            act_type=self.act_type,
            price=Decimal("4000.00"),
        )
        Payment.objects.create(
            patient=active_patient,
            amount=Decimal("1000.00"),
            method=Payment.Method.CASH,
            paid_at=self._aware(self.today, 9, 0),
            received_by=self.secretary,
        )

        # Paiement encaissé la veille, annulé aujourd'hui (patient actif)
        cancelled_today_old = Payment.objects.create(
            patient=active_patient,
            amount=Decimal("2500.00"),
            method=Payment.Method.CARD,
            paid_at=self._aware(yesterday, 10, 15),
            received_by=self.secretary,
            cancelled_at=self._aware(self.today, 8, 5),
            cancelled_by=self.dentist,
            cancel_reason="Erreur de saisie",
        )

        # Paiement encaissé et annulé aujourd'hui (patient archivé -> sans lien)
        cancelled_today_archived = Payment.objects.create(
            patient=archived_patient,
            amount=Decimal("3200.00"),
            method=Payment.Method.OTHER,
            paid_at=self._aware(self.today, 11, 20),
            received_by=self.secretary,
            cancelled_at=self._aware(self.today, 14, 50),
            cancelled_by=self.dentist,
            cancel_reason="Remboursement",
        )

        # Frontières de jour local : veille 23:59 et lendemain 00:00 -> exclus
        Payment.objects.create(
            patient=active_patient,
            amount=Decimal("777.00"),
            method=Payment.Method.CASH,
            paid_at=self._aware(self.today, 10, 0),
            received_by=self.secretary,
            cancelled_at=self._aware(yesterday, 23, 59),
            cancelled_by=self.dentist,
            cancel_reason="Doublon",
        )
        Payment.objects.create(
            patient=active_patient,
            amount=Decimal("888.00"),
            method=Payment.Method.CASH,
            paid_at=self._aware(self.today, 10, 0),
            received_by=self.secretary,
            cancelled_at=self._aware(tomorrow, 0, 0),
            cancelled_by=self.dentist,
            cancel_reason="Doublon",
        )

        self.client.force_login(self.secretary)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

        # Totaux et créances inchangés
        self.assertEqual(response.context["daily_summary"]["total"], Decimal("1000.00"))
        self.assertEqual(response.context["daily_summary"]["count"], 1)
        self.assertEqual(response.context["total_due"], Decimal("3000.00"))

        cancelled = response.context["cancelled_payments"]
        self.assertEqual(
            [p.pk for p in cancelled],
            [cancelled_today_old.pk, cancelled_today_archived.pk],
        )

        html = response.content.decode("utf-8")
        cancelled_html = html.split("Paiements annulés ce jour", 1)[1].split(
            "Patients avec reste dû", 1
        )[0]
        # Colonnes et formats
        self.assertIn("08:05", cancelled_html)
        self.assertIn(reverse("patients:detail", args=[active_patient.pk]), cancelled_html)
        self.assertIn("2500,00 DA", cancelled_html)
        self.assertIn(f"{yesterday.strftime('%d/%m/%Y')} 10:15", cancelled_html)
        self.assertIn("Erreur de saisie", cancelled_html)
        self.assertIn("Amine Benali", cancelled_html)

        self.assertIn("14:50", cancelled_html)
        self.assertIn("Lounis Omar (archivé)", cancelled_html)
        self.assertNotIn(reverse("patients:detail", args=[archived_patient.pk]), html)
        self.assertIn("3200,00 DA", cancelled_html)
        self.assertIn(f"{self.today.strftime('%d/%m/%Y')} 11:20", cancelled_html)
        self.assertIn("Remboursement", cancelled_html)

        self.assertNotIn("777,00 DA", cancelled_html)
        self.assertNotIn("888,00 DA", cancelled_html)
        self.assertNotIn("1000,00 DA", cancelled_html)

        # Le paiement encaissé la veille mais annulé aujourd'hui ne figure pas dans les annulés d'hier
        prev_resp = self.client.get(f"{self.url}?date={yesterday.isoformat()}")
        self.assertEqual(prev_resp.status_code, 200)
        self.assertNotIn(
            cancelled_today_old.pk,
            [p.pk for p in prev_resp.context["cancelled_payments"]],
        )

    def test_invalid_date_falls_back_to_today_without_500(self):
        self.client.force_login(self.dentist)
        for bad_date in ("not-a-date", "2026-13-45", "9999-12-31", "0001-01-01"):
            with self.subTest(bad_date=bad_date):
                response = self.client.get(f"{self.url}?date={bad_date}")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["selected_date"], self.today)
                self.assertContains(
                    response,
                    "Date invalide. Affichage de la journée d&#x27;aujourd&#x27;hui.",
                )

    def test_debtors_sorted_no_cartesian_product_and_archived_without_link(self):
        # Patient A : plusieurs actes ET plusieurs paiements (teste l'absence de produit cartésien)
        patient_a = Patient.objects.create(
            last_name="Amrani", first_name="Karim", phone="0550000001"
        )
        PerformedAct.objects.create(
            patient=patient_a, dentist=self.dentist, act_type=self.act_type, price=Decimal("5000.00")
        )
        PerformedAct.objects.create(
            patient=patient_a, dentist=self.dentist, act_type=self.act_type, price=Decimal("3000.00")
        )
        PerformedAct.objects.create(
            patient=patient_a,
            dentist=self.dentist,
            act_type=self.act_type,
            price=Decimal("4000.00"),
            cancelled_at=timezone.now(),
            cancelled_by=self.dentist,
            cancel_reason="Doublon",
        )
        Payment.objects.create(
            patient=patient_a, amount=Decimal("1000.00"), method=Payment.Method.CASH, received_by=self.secretary
        )
        Payment.objects.create(
            patient=patient_a, amount=Decimal("1500.00"), method=Payment.Method.CARD, received_by=self.secretary
        )
        Payment.objects.create(
            patient=patient_a,
            amount=Decimal("2000.00"),
            method=Payment.Method.OTHER,
            received_by=self.secretary,
            cancelled_at=timezone.now(),
            cancelled_by=self.dentist,
            cancel_reason="Erreur",
        )
        # Reste dû A = 8000 - 2500 = 5500.00

        # Patient B archivé : reste dû = 7000.00 (doit apparaître en premier, sans lien)
        patient_archived = Patient.objects.create(
            last_name="Bensaid",
            first_name="Nadia",
            phone="0550000002",
            is_archived=True,
        )
        PerformedAct.objects.create(
            patient=patient_archived,
            dentist=self.dentist,
            act_type=self.act_type,
            price=Decimal("7000.00"),
        )
        Payment.objects.create(
            patient=patient_archived,
            amount=Decimal("1000.00"),
            method=Payment.Method.CASH,
            received_by=self.secretary,
        )
        # Reste dû B = 6000.00

        # Patient C soldé : exclu
        patient_settled = Patient.objects.create(
            last_name="Charef", first_name="Lina", phone="0550000003"
        )
        PerformedAct.objects.create(
            patient=patient_settled,
            dentist=self.dentist,
            act_type=self.act_type,
            price=Decimal("2000.00"),
        )
        Payment.objects.create(
            patient=patient_settled,
            amount=Decimal("2000.00"),
            method=Payment.Method.CASH,
            received_by=self.secretary,
        )

        # Patient D en avance : exclu
        patient_advance = Patient.objects.create(
            last_name="Djebbar", first_name="Sami", phone="0550000004"
        )
        PerformedAct.objects.create(
            patient=patient_advance,
            dentist=self.dentist,
            act_type=self.act_type,
            price=Decimal("1000.00"),
        )
        Payment.objects.create(
            patient=patient_advance,
            amount=Decimal("3000.00"),
            method=Payment.Method.CARD,
            received_by=self.secretary,
        )

        self.client.force_login(self.secretary)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

        debtors = response.context["debtors"]
        self.assertEqual(
            [row["patient"].pk for row in debtors],
            [patient_archived.pk, patient_a.pk],
        )
        self.assertEqual(debtors[0]["balance_due"], Decimal("6000.00"))
        self.assertEqual(debtors[1]["acts_total"], Decimal("8000.00"))
        self.assertEqual(debtors[1]["payments_total"], Decimal("2500.00"))
        self.assertEqual(debtors[1]["balance_due"], Decimal("5500.00"))
        self.assertEqual(response.context["total_due"], Decimal("11500.00"))

        html = response.content.decode("utf-8")
        debtors_html = html.split("Patients avec reste dû", 1)[1]
        self.assertIn("Bensaid Nadia (archivé)", debtors_html)
        self.assertNotIn(
            reverse("patients:detail", args=[patient_archived.pk]),
            html,
        )
        self.assertIn(
            reverse("patients:detail", args=[patient_a.pk]),
            debtors_html,
        )
        self.assertNotIn("Charef Lina", debtors_html)
        self.assertNotIn("Djebbar Sami", debtors_html)

    def test_query_count_is_constant_without_n_plus_one(self):
        self.client.force_login(self.secretary)

        def create_debtor(idx):
            patient = Patient.objects.create(
                last_name=f"Patient{idx}",
                first_name="Test",
                phone=f"05500000{idx:02d}",
            )
            PerformedAct.objects.create(
                patient=patient,
                dentist=self.dentist,
                act_type=self.act_type,
                price=Decimal("3000.00") + Decimal(idx * 100),
            )
            Payment.objects.create(
                patient=patient,
                amount=Decimal("500.00"),
                method=Payment.Method.CASH,
                received_by=self.secretary,
            )
            Payment.objects.create(
                patient=patient,
                amount=Decimal("200.00"),
                method=Payment.Method.CASH,
                received_by=self.secretary,
                cancelled_at=self._aware(self.today, 12, 0),
                cancelled_by=self.dentist,
                cancel_reason="Doublon",
            )

        create_debtor(1)
        with CaptureQueriesContext(connection) as ctx_one:
            self.assertEqual(self.client.get(self.url).status_code, 200)

        for i in range(2, 8):
            create_debtor(i)
        with CaptureQueriesContext(connection) as ctx_many:
            self.assertEqual(self.client.get(self.url).status_code, 200)

        self.assertEqual(len(ctx_one.captured_queries), len(ctx_many.captured_queries))

    def test_no_clinical_data_in_sql_context_or_html(self):
        allergy_sentinel = "ALLERGIE_CAISSE_SECRET_111"
        history_sentinel = "ANTECEDENT_CAISSE_SECRET_222"
        note_sentinel = "NOTE_CLINIQUE_CAISSE_SECRET_333"

        patient = Patient.objects.create(
            last_name="Secret",
            first_name="Test",
            phone="0550999888",
            allergies=allergy_sentinel,
            medical_history=history_sentinel,
        )
        PerformedAct.objects.create(
            patient=patient,
            dentist=self.dentist,
            act_type=self.act_type,
            price=Decimal("4000.00"),
            clinical_note=note_sentinel,
        )
        Payment.objects.create(
            patient=patient,
            amount=Decimal("1000.00"),
            method=Payment.Method.CASH,
            received_by=self.secretary,
        )

        for user in (self.dentist, self.secretary):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                with CaptureQueriesContext(connection) as ctx:
                    response = self.client.get(self.url)
                self.assertEqual(response.status_code, 200)

                sql_text = " ".join(q["sql"] for q in ctx.captured_queries).lower()
                for forbidden_col in ("clinical_note", "allergies", "medical_history"):
                    self.assertNotIn(forbidden_col, sql_text)

                body = response.content.decode("utf-8")
                contexts = (
                    response.context
                    if isinstance(response.context, list)
                    else [response.context]
                )
                ctx_repr = " ".join(
                    repr(c.flatten() if hasattr(c, "flatten") else c) for c in contexts
                )
                for sentinel in (allergy_sentinel, history_sentinel, note_sentinel):
                    self.assertNotIn(sentinel, body)
                    self.assertNotIn(sentinel, ctx_repr)


class PaymentReceiptTests(TestCase):
    def setUp(self):
        self.dentist = User.objects.create_user(
            username="dr_receipt",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Nadia",
            last_name="Amrani",
        )
        self.secretary = User.objects.create_user(
            username="sec_receipt",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Salma",
            last_name="Bensaid",
        )
        self.admin_user = User.objects.create_superuser(
            username="admin_receipt",
            email="admin_receipt@example.test",
            password="test-password-123!",
        )
        self.act_type = ActType.objects.create(
            label="Détartrage reçu",
            default_price=Decimal("4000.00"),
            is_active=True,
        )
        self.patient = Patient.objects.create(
            last_name="Khelifi",
            first_name="Amine",
            phone="0550112233",
            birth_date=timezone.localdate() - timedelta(days=365 * 30),
            consent_date=timezone.localdate(),
            allergies="ALLERGIE_RECU_SECRET_111",
            medical_history="ANTECEDENT_RECU_SECRET_222",
        )
        PerformedAct.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            act_type=self.act_type,
            price=Decimal("4000.00"),
            clinical_note="NOTE_CLINIQUE_RECU_SECRET_333",
        )
        self.payment = Payment.objects.create(
            patient=self.patient,
            amount=Decimal("1500.00"),
            method=Payment.Method.CARD,
            received_by=self.secretary,
            paid_at=timezone.make_aware(
                datetime.combine(timezone.localdate(), time(10, 15)),
                timezone.get_current_timezone(),
            ),
        )
        self.url = reverse("payments:receipt", args=[self.payment.pk])

    def test_permissions_and_method_restrictions(self):
        # Anonyme redirigé vers /login/
        resp_anon = self.client.get(self.url)
        self.assertEqual(resp_anon.status_code, 302)
        self.assertTrue(resp_anon["Location"].startswith(f"{reverse('accounts:login')}?next="))

        # Admin technique sans rôle refusé (403)
        self.client.force_login(self.admin_user)
        resp_admin = self.client.get(self.url)
        self.assertEqual(resp_admin.status_code, 403)
        self.assertTemplateUsed(resp_admin, "403.html")

        # Dentiste et secrétaire autorisés en GET, refusés en POST (405)
        for user in (self.dentist, self.secretary):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.url).status_code, 200)
                self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_archived_patient_and_missing_payment_return_404(self):
        self.client.force_login(self.secretary)
        self.assertEqual(
            self.client.get(reverse("payments:receipt", args=[999999])).status_code,
            404,
        )

        self.patient.is_archived = True
        self.patient.save(update_fields=["is_archived"])
        for user in (self.dentist, self.secretary):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_receipt_content_balance_print_and_patient_detail_link(self):
        self.client.force_login(self.secretary)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "payments/receipt.html")

        html = response.content.decode("utf-8")
        expected_date = timezone.localtime(self.payment.paid_at).strftime("%d/%m/%Y %H:%M")
        self.assertIn("Reçu non fiscal", html)
        self.assertIn(f"N° {self.payment.id}", html)
        self.assertIn(expected_date, html)
        self.assertIn(str(self.patient), html)
        self.assertIn("1500,00 DA" if "1500,00 DA" in html else "1500.00 DA", html)
        self.assertIn(self.payment.get_method_display(), html)
        self.assertIn("Salma Bensaid", html)
        self.assertIn("2500,00 DA" if "2500,00 DA" in html else "2500.00 DA", html)
        self.assertNotIn("ANNULÉ", html)

        # Navbar masquée à l'impression + bouton Imprimer + script static/js/
        self.assertRegex(html, r'<nav[^>]*d-print-none[^>]*>')
        self.assertIn("data-print-receipt", html)
        self.assertIn("js/print-receipt.js", html)

        # Lien présent dans la fiche patient pour secrétaire et dentiste
        detail_url = reverse("patients:detail", args=[self.patient.pk])
        for user in (self.secretary, self.dentist):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                detail_resp = self.client.get(detail_url)
                self.assertEqual(detail_resp.status_code, 200)
                detail_html = detail_resp.content.decode("utf-8")
                self.assertIn(self.url, detail_html)
                self.assertIn("Reçu", detail_html)

    def test_cancelled_payment_shows_visible_cancelled_banner(self):
        cancel_payment(
            payment_id=self.payment.pk,
            user=self.dentist,
            reason="Erreur de saisie",
        )
        self.client.force_login(self.secretary)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn("ANNULÉ", html)
        self.assertIn("Erreur de saisie", html)
        self.assertIn("Nadia Amrani", html)
        self.assertIn("Reçu non fiscal", html)
        # Après annulation du paiement, le reste dû actuel revient au total des actes (4000)
        self.assertEqual(response.context["patient_balance"], Decimal("4000.00"))

    def test_receipt_displays_advance_and_settled_balances(self):
        # Paiement supplémentaire pour solder exactement (1500 + 2500 = 4000)
        extra = Payment.objects.create(
            patient=self.patient,
            amount=Decimal("2500.00"),
            method=Payment.Method.CASH,
            received_by=self.secretary,
        )
        self.client.force_login(self.secretary)
        settled_resp = self.client.get(self.url)
        self.assertEqual(settled_resp.context["patient_balance"], Decimal("0.00"))
        self.assertIn("soldé", settled_resp.content.decode("utf-8"))

        # Paiement supplémentaire créant une avance de 500
        Payment.objects.create(
            patient=self.patient,
            amount=Decimal("500.00"),
            method=Payment.Method.OTHER,
            received_by=self.dentist,
        )
        advance_resp = self.client.get(reverse("payments:receipt", args=[extra.pk]))
        self.assertEqual(advance_resp.context["patient_balance"], Decimal("-500.00"))
        self.assertEqual(advance_resp.context["patient_balance_abs"], Decimal("500.00"))
        advance_html = advance_resp.content.decode("utf-8")
        self.assertIn("avance", advance_html)
        self.assertIn("500,00 DA" if "500,00 DA" in advance_html else "500.00 DA", advance_html)

    def test_no_clinical_data_in_sql_context_or_html(self):
        for user in (self.dentist, self.secretary):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                with CaptureQueriesContext(connection) as ctx:
                    response = self.client.get(self.url)
                self.assertEqual(response.status_code, 200)

                sql_text = " ".join(q["sql"] for q in ctx.captured_queries).lower()
                for forbidden_col in (
                    "clinical_note",
                    "allergies",
                    "medical_history",
                    "birth_date",
                    "consent_date",
                ):
                    self.assertNotIn(forbidden_col, sql_text)

                body = response.content.decode("utf-8")
                contexts = (
                    response.context
                    if isinstance(response.context, list)
                    else [response.context]
                )
                ctx_repr = " ".join(
                    repr(c.flatten() if hasattr(c, "flatten") else c) for c in contexts
                )
                for sentinel in (
                    "ALLERGIE_RECU_SECRET_111",
                    "ANTECEDENT_RECU_SECRET_222",
                    "NOTE_CLINIQUE_RECU_SECRET_333",
                ):
                    self.assertNotIn(sentinel, body)
                    self.assertNotIn(sentinel, ctx_repr)


class PaymentFromDashboardTests(TestCase):
    def setUp(self):
        self.dentist = User.objects.create_user(
            username="dr_pay_dash",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Nadia",
            last_name="Amrani",
        )
        self.secretary = User.objects.create_user(
            username="sec_pay_dash",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Salma",
            last_name="Bensaid",
        )
        self.patient = Patient.objects.create(
            last_name="Khelifi",
            first_name="Amine",
            phone="0550112233",
        )
        self.payment = Payment.objects.create(
            patient=self.patient,
            amount=Decimal("1000.00"),
            method=Payment.Method.CASH,
            received_by=self.secretary,
        )

    def test_payment_create_and_cancel_preserve_from_dashboard(self):
        detail_url = reverse("patients:detail", args=[self.patient.pk])
        create_url = reverse("payments:create", args=[self.patient.pk])
        self.client.force_login(self.secretary)

        # GET avec ?from=dashboard : champ caché et liens Annuler / Retour
        get_resp = self.client.get(f"{create_url}?from=dashboard")
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, '<input type="hidden" name="from" value="dashboard">')
        self.assertContains(get_resp, f'href="{detail_url}?from=dashboard"')

        # Erreur de validation : from=dashboard conservé
        err_resp = self.client.post(
            create_url,
            {"from": "dashboard", "amount": "-5", "method": Payment.Method.CASH},
        )
        self.assertEqual(err_resp.status_code, 200)
        self.assertContains(err_resp, '<input type="hidden" name="from" value="dashboard">')
        self.assertContains(err_resp, f'href="{detail_url}?from=dashboard"')

        # Création réussie : retour fiche avec ?from=dashboard
        ok_resp = self.client.post(
            create_url,
            {"from": "dashboard", "amount": "500.00", "method": Payment.Method.CARD},
        )
        self.assertRedirects(ok_resp, f"{detail_url}?from=dashboard")

        # Annulation de paiement (dentiste) : champ caché visible sur fiche et conservation
        self.client.force_login(self.dentist)
        detail_resp = self.client.get(f"{detail_url}?from=dashboard")
        self.assertContains(detail_resp, '<input type="hidden" name="from" value="dashboard">')
        cancel_resp = self.client.post(
            reverse("payments:cancel", args=[self.payment.pk]),
            {"from": "dashboard", "reason": "Erreur de saisie"},
        )
        self.assertRedirects(cancel_resp, f"{detail_url}?from=dashboard")

        # Sans paramètre : comportement par défaut inchangé
        self.client.force_login(self.secretary)
        plain_get = self.client.get(create_url)
        self.assertNotContains(plain_get, 'name="from"')
        self.assertContains(plain_get, f'href="{detail_url}"')

        # Valeur inconnue ignorée
        bad_post = self.client.post(
            create_url,
            {"from": "https://evil.example", "amount": "200.00", "method": Payment.Method.CASH},
        )
        self.assertRedirects(bad_post, detail_url)
