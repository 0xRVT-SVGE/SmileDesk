from datetime import date, timedelta
from decimal import Decimal

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from patients.models import Patient

from .admin import ActTypeAdmin
from .models import ActType, PerformedAct
from .services import cancel_performed_act, create_performed_act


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


class PerformedActViewsBaseTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = "test-password-123!"
        cls.dentist = User.objects.create_user(
            username="dr_care_view",
            password=cls.password,
            role=User.Role.DENTIST,
            first_name="Nadia",
            last_name="Boudiaf",
        )
        cls.other_dentist = User.objects.create_user(
            username="dr_other_care",
            password=cls.password,
            role=User.Role.DENTIST,
            first_name="Karim",
            last_name="Ziani",
        )
        cls.secretary = User.objects.create_user(
            username="sec_care_view",
            password=cls.password,
            role=User.Role.SECRETARY,
        )
        cls.admin_user = User.objects.create_superuser(
            username="admin_care_view",
            email="admin_care_view@example.test",
            password=cls.password,
        )
        cls.patient = Patient.objects.create(
            last_name="Mansouri",
            first_name="Yanis",
            phone="0550111222",
        )
        cls.archived_patient = Patient.objects.create(
            last_name="Archive",
            first_name="Test",
            phone="0550999888",
            is_archived=True,
        )
        cls.active_act_type = ActType.objects.create(
            label="Détartrage",
            default_price=Decimal("4000.00"),
            is_active=True,
        )
        cls.inactive_act_type = ActType.objects.create(
            label="Ancien acte",
            default_price=Decimal("2500.00"),
            is_active=False,
        )


class PerformedActCreateViewTests(PerformedActViewsBaseTestCase):
    def test_anonymous_redirected_to_login(self):
        url = reverse("care:create", args=[self.patient.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)

    def test_secretary_and_admin_without_role_get_403(self):
        url = reverse("care:create", args=[self.patient.pk])
        payload = {
            "act_type": self.active_act_type.pk,
            "date": date(2026, 12, 28).isoformat(),
            "tooth": "16",
            "price": "",
            "clinical_note": "Note",
        }
        for user in (self.secretary, self.admin_user):
            with self.subTest(username=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url, payload).status_code, 403)
        self.assertEqual(PerformedAct.objects.count(), 0)

    def test_archived_patient_returns_404(self):
        self.client.force_login(self.dentist)
        url = reverse("care:create", args=[self.archived_patient.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {}).status_code, 404)

    def test_form_lists_only_active_act_types_and_rejects_inactive(self):
        self.client.force_login(self.dentist)
        url = reverse("care:create", args=[self.patient.pk])

        get_resp = self.client.get(url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertTemplateUsed(get_resp, "base.html")
        self.assertTemplateUsed(get_resp, "care/act_form.html")
        self.assertContains(get_resp, "Détartrage")
        self.assertNotContains(get_resp, "Ancien acte")

        post_resp = self.client.post(
            url,
            {
                "act_type": self.inactive_act_type.pk,
                "date": date(2026, 12, 28).isoformat(),
                "tooth": "16",
                "price": "",
                "clinical_note": "",
            },
        )
        self.assertEqual(post_resp.status_code, 200)
        self.assertEqual(PerformedAct.objects.count(), 0)

    def test_blank_price_copies_catalogue_price_and_stays_frozen(self):
        self.client.force_login(self.dentist)
        url = reverse("care:create", args=[self.patient.pk])
        response = self.client.post(
            url,
            {
                "act_type": self.active_act_type.pk,
                "date": date(2026, 12, 28).isoformat(),
                "tooth": "16",
                "price": "",
                "clinical_note": "Soin complet",
                "dentist": self.other_dentist.pk,
            },
            follow=True,
        )
        self.assertRedirects(response, reverse("patients:detail", args=[self.patient.pk]))
        self.assertContains(response, "a été enregistré.")

        act = PerformedAct.objects.get()
        self.assertEqual(act.patient, self.patient)
        self.assertEqual(act.dentist, self.dentist)
        self.assertEqual(act.price, Decimal("4000.00"))
        self.assertEqual(act.tooth, "16")
        self.assertEqual(act.clinical_note, "Soin complet")

        self.active_act_type.default_price = Decimal("6000.00")
        self.active_act_type.save(update_fields=["default_price"])
        act.refresh_from_db()
        self.assertEqual(act.price, Decimal("4000.00"))

    def test_custom_price_and_zero_price_accepted_negative_rejected(self):
        self.client.force_login(self.dentist)
        url = reverse("care:create", args=[self.patient.pk])

        neg_resp = self.client.post(
            url,
            {
                "act_type": self.active_act_type.pk,
                "date": date(2026, 12, 28).isoformat(),
                "price": "-50.00",
            },
        )
        self.assertEqual(neg_resp.status_code, 200)
        self.assertEqual(PerformedAct.objects.count(), 0)

        custom_resp = self.client.post(
            url,
            {
                "act_type": self.active_act_type.pk,
                "date": date(2026, 12, 28).isoformat(),
                "price": "5500.50",
            },
        )
        self.assertRedirects(custom_resp, reverse("patients:detail", args=[self.patient.pk]))

        zero_resp = self.client.post(
            url,
            {
                "act_type": self.active_act_type.pk,
                "date": date(2026, 12, 28).isoformat(),
                "price": "0.00",
            },
        )
        self.assertRedirects(zero_resp, reverse("patients:detail", args=[self.patient.pk]))

        prices = list(
            PerformedAct.objects.order_by("id").values_list("price", flat=True)
        )
        self.assertEqual(prices, [Decimal("5500.50"), Decimal("0.00")])

    def test_service_rejects_invalid_role_archived_patient_and_inactive_type(self):
        with self.assertRaises(ValidationError):
            create_performed_act(
                patient=self.patient,
                dentist=self.secretary,
                act_type=self.active_act_type,
                date=date(2026, 12, 28),
            )
        with self.assertRaises(ValidationError):
            create_performed_act(
                patient=self.archived_patient,
                dentist=self.dentist,
                act_type=self.active_act_type,
                date=date(2026, 12, 28),
            )
        with self.assertRaises(ValidationError):
            create_performed_act(
                patient=self.patient,
                dentist=self.dentist,
                act_type=self.inactive_act_type,
                date=date(2026, 12, 28),
            )

    def test_future_act_date_rejected_by_form_and_service(self):
        today = timezone.localdate()
        tomorrow = today + timedelta(days=1)
        self.client.force_login(self.dentist)
        url = reverse("care:create", args=[self.patient.pk])

        future_resp = self.client.post(
            url,
            {
                "act_type": self.active_act_type.pk,
                "date": tomorrow.isoformat(),
                "tooth": "16",
                "price": "",
                "clinical_note": "",
            },
        )
        self.assertEqual(future_resp.status_code, 200)
        self.assertContains(
            future_resp,
            "La date de l&#x27;acte ne peut pas être dans le futur.",
        )
        self.assertEqual(PerformedAct.objects.count(), 0)

        with self.assertRaises(ValidationError) as ctx:
            create_performed_act(
                patient=self.patient,
                dentist=self.dentist,
                act_type=self.active_act_type,
                date=tomorrow,
            )
        self.assertIn("date", ctx.exception.message_dict)

        today_resp = self.client.post(
            url,
            {
                "act_type": self.active_act_type.pk,
                "date": today.isoformat(),
                "tooth": "16",
                "price": "",
                "clinical_note": "",
            },
        )
        self.assertRedirects(
            today_resp, reverse("patients:detail", args=[self.patient.pk])
        )
        self.assertEqual(PerformedAct.objects.count(), 1)


class PerformedActCancelViewTests(PerformedActViewsBaseTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.act = PerformedAct.objects.create(
            patient=cls.patient,
            dentist=cls.dentist,
            act_type=cls.active_act_type,
            date=date(2026, 12, 28),
            price=Decimal("4000.00"),
            clinical_note="Note test",
        )
        cls.archived_act = PerformedAct.objects.create(
            patient=cls.archived_patient,
            dentist=cls.dentist,
            act_type=cls.active_act_type,
            date=date(2026, 12, 28),
            price=Decimal("4000.00"),
        )

    def test_anonymous_redirected_and_get_returns_405(self):
        url = reverse("care:cancel", args=[self.act.pk])
        response = self.client.post(url, {"reason": "Erreur"})
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)

        self.client.force_login(self.dentist)
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_secretary_and_admin_without_role_get_403(self):
        url = reverse("care:cancel", args=[self.act.pk])
        for user in (self.secretary, self.admin_user):
            with self.subTest(username=user.username):
                self.client.force_login(user)
                self.assertEqual(
                    self.client.post(url, {"reason": "Interdit"}).status_code,
                    403,
                )
        self.act.refresh_from_db()
        self.assertFalse(self.act.is_cancelled)

    def test_cancel_archived_patient_act_returns_404(self):
        self.client.force_login(self.dentist)
        url = reverse("care:cancel", args=[self.archived_act.pk])
        self.assertEqual(
            self.client.post(url, {"reason": "Erreur de saisie"}).status_code,
            404,
        )

    def test_cancel_without_reason_is_refused(self):
        self.client.force_login(self.dentist)
        url = reverse("care:cancel", args=[self.act.pk])
        detail_url = reverse("patients:detail", args=[self.patient.pk])

        for bad_reason, expected_msg in (
            ("", "Le motif d&#x27;annulation est obligatoire."),
            ("   ", "Veuillez choisir un motif d&#x27;annulation valide."),
            ("Note clinique libre interdite", "Veuillez choisir un motif d&#x27;annulation valide."),
        ):
            with self.subTest(reason=repr(bad_reason)):
                response = self.client.post(
                    url,
                    {"reason": bad_reason},
                    follow=True,
                )
                self.assertRedirects(response, detail_url)
                self.assertContains(response, expected_msg)
                self.act.refresh_from_db()
                self.assertFalse(self.act.is_cancelled)
                self.assertIsNone(self.act.cancelled_at)
                self.assertIsNone(self.act.cancelled_by)
                self.assertEqual(self.act.cancel_reason, "")

    def test_cancel_sets_metadata_and_double_cancel_is_refused(self):
        self.client.force_login(self.dentist)
        url = reverse("care:cancel", args=[self.act.pk])
        detail_url = reverse("patients:detail", args=[self.patient.pk])

        first_resp = self.client.post(
            url,
            {"reason": "Erreur de saisie"},
            follow=True,
        )
        self.assertRedirects(first_resp, detail_url)
        self.assertContains(first_resp, "a été annulé.")
        self.assertContains(first_resp, "Erreur de saisie")
        self.assertContains(first_resp, "Nadia Boudiaf")

        self.act.refresh_from_db()
        self.assertTrue(self.act.is_cancelled)
        self.assertIsNotNone(self.act.cancelled_at)
        self.assertEqual(self.act.cancelled_by, self.dentist)
        self.assertEqual(self.act.cancel_reason, "Erreur de saisie")
        first_cancelled_at = self.act.cancelled_at

        self.client.force_login(self.other_dentist)
        second_resp = self.client.post(
            url,
            {"reason": "Doublon"},
            follow=True,
        )
        self.assertRedirects(second_resp, detail_url)
        self.assertContains(second_resp, "Cet acte est déjà annulé.")

        self.act.refresh_from_db()
        self.assertEqual(self.act.cancelled_at, first_cancelled_at)
        self.assertEqual(self.act.cancelled_by, self.dentist)
        self.assertEqual(self.act.cancel_reason, "Erreur de saisie")

        with self.assertRaises(ValidationError):
            cancel_performed_act(
                act_id=self.act.pk,
                user=self.other_dentist,
                reason="Doublon",
            )

    def test_patient_detail_links_visible_only_for_dentist(self):
        detail_url = reverse("patients:detail", args=[self.patient.pk])
        create_url = reverse("care:create", args=[self.patient.pk])
        cancel_url = reverse("care:cancel", args=[self.act.pk])

        self.client.force_login(self.dentist)
        dentist_resp = self.client.get(detail_url)
        self.assertContains(dentist_resp, f'href="{create_url}"')
        self.assertContains(dentist_resp, f'action="{cancel_url}"')

        self.client.force_login(self.secretary)
        secretary_resp = self.client.get(detail_url)
        self.assertNotContains(secretary_resp, create_url)
        self.assertNotContains(secretary_resp, cancel_url)
        self.assertNotContains(secretary_resp, "Nouvel acte")

    def test_act_create_and_cancel_preserve_from_dashboard(self):
        detail_url = reverse("patients:detail", args=[self.patient.pk])
        create_url = reverse("care:create", args=[self.patient.pk])
        self.client.force_login(self.dentist)

        # GET avec ?from=dashboard : champ caché et liens Annuler / Retour
        get_resp = self.client.get(f"{create_url}?from=dashboard")
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, '<input type="hidden" name="from" value="dashboard">')
        self.assertContains(get_resp, f'href="{detail_url}?from=dashboard"')

        # Erreur de validation : from=dashboard conservé
        err_resp = self.client.post(
            create_url,
            {
                "from": "dashboard",
                "act_type": "",
                "date": date.today().isoformat(),
                "tooth": "",
                "price": "",
                "clinical_note": "",
            },
        )
        self.assertEqual(err_resp.status_code, 200)
        self.assertContains(err_resp, '<input type="hidden" name="from" value="dashboard">')
        self.assertContains(err_resp, f'href="{detail_url}?from=dashboard"')

        # Création réussie : redirection vers la fiche avec ?from=dashboard
        ok_resp = self.client.post(
            create_url,
            {
                "from": "dashboard",
                "act_type": self.active_act_type.pk,
                "date": date(2026, 12, 28).isoformat(),
                "tooth": "11",
                "price": "4000.00",
                "clinical_note": "Note retour dashboard",
            },
        )
        self.assertRedirects(ok_resp, f"{detail_url}?from=dashboard")

        # Annulation d'acte : champ caché visible sur la fiche et conservation après POST
        detail_resp = self.client.get(f"{detail_url}?from=dashboard")
        self.assertContains(detail_resp, '<input type="hidden" name="from" value="dashboard">')
        cancel_url = reverse("care:cancel", args=[self.act.pk])
        cancel_resp = self.client.post(
            cancel_url,
            {"from": "dashboard", "reason": "Erreur de saisie"},
        )
        self.assertRedirects(cancel_resp, f"{detail_url}?from=dashboard")

        # Sans paramètre : comportement par défaut inchangé
        plain_get = self.client.get(create_url)
        self.assertNotContains(plain_get, 'name="from"')
        self.assertContains(plain_get, f'href="{detail_url}"')

        # Valeur inconnue ignorée
        bad_post = self.client.post(
            create_url,
            {
                "from": "https://evil.example",
                "act_type": self.active_act_type.pk,
                "date": date(2026, 12, 28).isoformat(),
                "tooth": "12",
                "price": "4000.00",
                "clinical_note": "",
            },
        )
        self.assertRedirects(bad_post, detail_url)
