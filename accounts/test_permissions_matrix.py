"""Matrice exhaustive des droits et de la confidentialité des notes cliniques."""

from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from django.utils import timezone

from appointments.models import Appointment
from audit.models import AuditLog
from care.models import ActType, PerformedAct
from patients.models import Patient
from payments.models import Payment

from .models import User

TEST_PASSWORD = "test-password-123!"
CLINICAL_NOTE_SENTINEL = "NOTE_CLINIQUE_CONFIDENTIELLE_XYZZY_999"
ALLERGY_SENTINEL = "ALLERGIE_SENTINELLE_TEST_123"
HISTORY_SENTINEL = "ANTECEDENT_SENTINELLE_TEST_456"


def _collect_non_admin_url_names(resolver=None, prefix=""):
    """Collecte les noms d'URL complets (hors sous-routes internes Django admin)."""
    if resolver is None:
        resolver = get_resolver()
    names = set()
    for pattern in resolver.url_patterns:
        if isinstance(pattern, URLResolver):
            if pattern.namespace == "admin":
                names.add("admin:index")
                continue
            child_prefix = (
                f"{prefix}{pattern.namespace}:" if pattern.namespace else prefix
            )
            names.update(_collect_non_admin_url_names(pattern, child_prefix))
        elif isinstance(pattern, URLPattern) and pattern.name:
            names.add(f"{prefix}{pattern.name}")
    return names


class PermissionsMatrixTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dentist = User.objects.create_user(
            username="dr_matrix",
            password=TEST_PASSWORD,
            role=User.Role.DENTIST,
            first_name="Nadia",
            last_name="Amrani",
        )
        cls.secretary = User.objects.create_user(
            username="sec_matrix",
            password=TEST_PASSWORD,
            role=User.Role.SECRETARY,
            first_name="Salma",
            last_name="Bensaid",
        )
        cls.tech_admin = User.objects.create_superuser(
            username="admin_matrix",
            email="admin_matrix@example.test",
            password=TEST_PASSWORD,
        )
        cls.staff_no_role = User.objects.create_user(
            username="staff_matrix",
            password=TEST_PASSWORD,
            is_staff=True,
        )

        cls.today = timezone.localdate()
        cls.appt_date = cls.today + timedelta(days=1)
        cls.patient = Patient.objects.create(
            last_name="Khelifi",
            first_name="Amine",
            phone="0550112233",
            birth_date=cls.today - timedelta(days=365 * 30),
            consent_date=cls.today,
            allergies=ALLERGY_SENTINEL,
            medical_history=HISTORY_SENTINEL,
        )
        cls.archived_patient = Patient.objects.create(
            last_name="ArchiveMatrice",
            first_name="Lina",
            phone="0770112233",
            allergies=ALLERGY_SENTINEL,
            medical_history=HISTORY_SENTINEL,
            is_archived=True,
        )
        cls.act_type = ActType.objects.create(
            label="Détartrage matrice",
            default_price=Decimal("4000.00"),
            is_active=True,
        )
        cls.act = PerformedAct.objects.create(
            patient=cls.patient,
            dentist=cls.dentist,
            act_type=cls.act_type,
            date=cls.today,
            tooth="11",
            price=Decimal("4000.00"),
            clinical_note=CLINICAL_NOTE_SENTINEL,
        )
        cls.payment = Payment.objects.create(
            patient=cls.patient,
            amount=Decimal("1000.00"),
            method=Payment.Method.CASH,
            received_by=cls.secretary,
        )
        tz = timezone.get_current_timezone()
        start_existing = timezone.make_aware(
            datetime.combine(cls.appt_date, time(9, 0)), tz
        )
        cls.appointment = Appointment.objects.create(
            patient=cls.patient,
            dentist=cls.dentist,
            start=start_existing,
            end=start_existing + timedelta(minutes=30),
            reason="Contrôle matrice",
            status=Appointment.Status.SCHEDULED,
            created_by=cls.secretary,
        )
        cls.free_start_str = f"{cls.appt_date.isoformat()}T14:00"
        cls.edit_start_str = f"{cls.appt_date.isoformat()}T15:00"

    def setUp(self):
        cache.clear()

    def _login(self, profile: str):
        self.client.logout()
        if profile == "anonymous":
            return
        user = {
            "dentist": self.dentist,
            "secretary": self.secretary,
            "tech_admin": self.tech_admin,
            "staff_no_role": self.staff_no_role,
        }[profile]
        self.client.force_login(user)

    def _assert_redirects_to(self, response, expected_prefix: str, msg: str = ""):
        self.assertEqual(response.status_code, 302, msg)
        self.assertTrue(
            response["Location"].startswith(expected_prefix),
            f"{msg} — attendu préfixe {expected_prefix!r}, reçu {response['Location']!r}",
        )

    def _matrix_url_names(self):
        return {
            "admin:index",
            "accounts:login",
            "accounts:logout",
            "accounts:password_change",
            "accounts:home",
            "patients:list",
            "patients:archived",
            "patients:create",
            "patients:detail",
            "patients:edit",
            "patients:archive",
            "patients:unarchive",
            "dashboard",
            "appointments:list",
            "appointments:create",
            "appointments:edit",
            "appointments:status",
            "appointments:transition",
            "care:create",
            "care:cancel",
            "payments:create",
            "payments:summary",
            "payments:receipt",
            "payments:cancel",
        }

    def test_matrix_covers_all_project_urls(self):
        discovered = _collect_non_admin_url_names()
        expected = self._matrix_url_names()
        self.assertEqual(
            discovered,
            expected,
            f"Écart d'inventaire URL : manquantes={discovered - expected}, en trop={expected - discovered}",
        )

    def test_admin_index_matrix(self):
        url = reverse("admin:index")
        expectations = {
            "anonymous": ("redirect", "/admin/login/?next=/admin/"),
            "dentist": ("status", 403),
            "secretary": ("status", 403),
            "tech_admin": ("status", 200),
            "staff_no_role": ("status", 200),
        }
        for profile, (kind, value) in expectations.items():
            with self.subTest(profile=profile):
                self._login(profile)
                response = self.client.get(url)
                if kind == "status":
                    self.assertEqual(response.status_code, value)
                    if value == 403:
                        self.assertTemplateUsed(response, "403.html")
                else:
                    self._assert_redirects_to(response, value, f"admin:index [{profile}]")

        # Les utilisateurs connectés non staff ne voient pas non plus /admin/login/
        for profile in ("dentist", "secretary"):
            with self.subTest(url="/admin/login/", profile=profile):
                self._login(profile)
                response = self.client.get("/admin/login/")
                self.assertEqual(response.status_code, 403)
                self.assertTemplateUsed(response, "403.html")

    def test_admin_does_not_expose_clinical_or_business_models(self):
        self._login("tech_admin")
        hidden_admin_urls = [
            "/admin/patients/patient/",
            "/admin/appointments/appointment/",
            "/admin/care/performedact/",
            "/admin/payments/payment/",
        ]
        for url in hidden_admin_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 404, f"{url} devrait être 404")

        # AuditLog est visible mais strictement en lecture seule
        log_entry = AuditLog.objects.create(
            user=self.dentist,
            action=AuditLog.Action.PATIENT_CREATED,
            object_type=AuditLog.ObjectType.PATIENT,
            object_id=self.patient.pk,
        )
        self.assertEqual(
            self.client.get("/admin/audit/auditlog/").status_code, 200
        )
        self.assertEqual(
            self.client.get("/admin/audit/auditlog/add/").status_code, 403
        )
        self.assertEqual(
            self.client.post(
                f"/admin/audit/auditlog/{log_entry.pk}/delete/",
                {"post": "yes"},
            ).status_code,
            403,
        )

    def test_accounts_urls_matrix(self):
        login_url = reverse("accounts:login")
        logout_url = reverse("accounts:logout")
        password_url = reverse("accounts:password_change")
        home_url = reverse("accounts:home")

        # /login/ GET & POST
        for profile in ("anonymous", "dentist", "secretary", "tech_admin"):
            with self.subTest(url=login_url, method="GET", profile=profile):
                self._login(profile)
                response = self.client.get(login_url)
                self.assertEqual(response.status_code, 200)

        for profile, username in (
            ("dentist", self.dentist.username),
            ("secretary", self.secretary.username),
            ("tech_admin", self.tech_admin.username),
        ):
            with self.subTest(url=login_url, method="POST", profile=profile):
                self._login("anonymous")
                response = self.client.post(
                    login_url,
                    {"username": username, "password": TEST_PASSWORD},
                )
                self._assert_redirects_to(response, home_url)

        # /logout/ GET & POST
        for profile, expected_get in (
            ("anonymous", ("redirect", f"{login_url}?next={logout_url}")),
            ("dentist", ("status", 405)),
            ("secretary", ("status", 405)),
            ("tech_admin", ("status", 405)),
        ):
            with self.subTest(url=logout_url, method="GET", profile=profile):
                self._login(profile)
                response = self.client.get(logout_url)
                if expected_get[0] == "status":
                    self.assertEqual(response.status_code, expected_get[1])
                else:
                    self._assert_redirects_to(response, expected_get[1])

        for profile, expected_prefix in (
            ("anonymous", f"{login_url}?next={logout_url}"),
            ("dentist", login_url),
            ("secretary", login_url),
            ("tech_admin", login_url),
        ):
            with self.subTest(url=logout_url, method="POST", profile=profile):
                self._login(profile)
                response = self.client.post(logout_url)
                self._assert_redirects_to(response, expected_prefix)

        # /password/ GET & POST
        for profile in ("anonymous", "dentist", "secretary", "tech_admin"):
            with self.subTest(url=password_url, method="GET", profile=profile):
                self._login(profile)
                response = self.client.get(password_url)
                if profile == "anonymous":
                    self._assert_redirects_to(response, f"{login_url}?next={password_url}")
                else:
                    self.assertEqual(response.status_code, 200)

        with self.subTest(url=password_url, method="POST", profile="anonymous"):
            self._login("anonymous")
            response = self.client.post(
                password_url,
                {
                    "old_password": TEST_PASSWORD,
                    "new_password1": "Temp-Strong-Pass-999!",
                    "new_password2": "Temp-Strong-Pass-999!",
                },
            )
            self._assert_redirects_to(response, f"{login_url}?next={password_url}")

        for profile, user in (
            ("dentist", self.dentist),
            ("secretary", self.secretary),
            ("tech_admin", self.tech_admin),
        ):
            with self.subTest(url=password_url, method="POST", profile=profile):
                temp_password = "Temp-Strong-Pass-999!"
                self._login(profile)
                response = self.client.post(
                    password_url,
                    {
                        "old_password": TEST_PASSWORD,
                        "new_password1": temp_password,
                        "new_password2": temp_password,
                    },
                )
                self._assert_redirects_to(response, home_url)
                user.refresh_from_db()
                self.assertTrue(user.check_password(temp_password))
                # Restaurer le mot de passe pour les autres tests de la classe
                user.set_password(TEST_PASSWORD)
                user.save(update_fields=["password"])

        # / GET
        home_expectations = {
            "anonymous": f"{login_url}?next={home_url}",
            "dentist": "/appointments/",
            "secretary": "/appointments/",
            "tech_admin": "/admin/",
        }
        for profile, expected_prefix in home_expectations.items():
            with self.subTest(url=home_url, method="GET", profile=profile):
                self._login(profile)
                response = self.client.get(home_url)
                self._assert_redirects_to(response, expected_prefix)

    def test_get_matrix_for_business_urls(self):
        login_url = reverse("accounts:login")
        cases = [
            # (url, dentist_code, secretary_code, tech_admin_code)
            (reverse("patients:list"), 200, 200, 403),
            (reverse("patients:archived"), 200, 200, 403),
            (reverse("patients:create"), 200, 200, 403),
            (reverse("patients:detail", args=[self.patient.pk]), 200, 200, 403),
            (reverse("patients:edit", args=[self.patient.pk]), 200, 200, 403),
            (reverse("patients:archive", args=[self.patient.pk]), 405, 405, 403),
            (reverse("patients:unarchive", args=[self.archived_patient.pk]), 405, 405, 403),
            (reverse("dashboard"), 200, 200, 403),
            (reverse("appointments:list"), 200, 200, 403),
            (f"{reverse('appointments:list')}?view=week", 200, 200, 403),
            (reverse("appointments:create"), 200, 200, 403),
            (reverse("appointments:edit", args=[self.appointment.pk]), 200, 200, 403),
            (reverse("appointments:status", args=[self.appointment.pk]), 405, 405, 403),
            (reverse("appointments:transition", args=[self.appointment.pk]), 405, 405, 403),
            (reverse("care:create", args=[self.patient.pk]), 200, 403, 403),
            (reverse("care:cancel", args=[self.act.pk]), 405, 403, 403),
            (reverse("payments:create", args=[self.patient.pk]), 200, 200, 403),
            (reverse("payments:summary"), 200, 200, 403),
            (reverse("payments:receipt", args=[self.payment.pk]), 200, 200, 403),
            (reverse("payments:cancel", args=[self.payment.pk]), 405, 403, 403),
        ]

        for url, dent_code, sec_code, tech_code in cases:
            expected_by_profile = {
                "dentist": dent_code,
                "secretary": sec_code,
                "tech_admin": tech_code,
            }
            with self.subTest(url=url, profile="anonymous"):
                self._login("anonymous")
                response = self.client.get(url)
                self._assert_redirects_to(
                    response, f"{login_url}?next=", f"GET {url} [anonymous]"
                )
            for profile, expected_code in expected_by_profile.items():
                with self.subTest(url=url, profile=profile):
                    self._login(profile)
                    response = self.client.get(url)
                    self.assertEqual(
                        response.status_code,
                        expected_code,
                        f"GET {url} [{profile}]",
                    )

    def test_post_refusals_have_no_side_effects(self):
        login_url = reverse("accounts:login")
        patient_payload = {
            "last_name": "Intrus",
            "first_name": "Test",
            "phone": "0550998877",
            "birth_date": "",
            "consent_date": "",
            "allergies": "PIRATE",
            "medical_history": "PIRATE",
        }
        appt_payload = {
            "patient": self.patient.pk,
            "dentist": self.dentist.pk,
            "start": self.free_start_str,
            "duration": 30,
            "reason": "Test refus",
        }
        act_payload = {
            "act_type": self.act_type.pk,
            "date": self.today.isoformat(),
            "tooth": "12",
            "price": "5000.00",
            "clinical_note": "Note interdite",
        }
        payment_payload = {
            "amount": "500.00",
            "method": Payment.Method.CARD,
        }

        cases = [
            # (url, payload, forbidden_profiles)
            (reverse("patients:create"), patient_payload, ("anonymous", "tech_admin")),
            (
                reverse("patients:edit", args=[self.patient.pk]),
                patient_payload,
                ("anonymous", "tech_admin"),
            ),
            (
                reverse("patients:archive", args=[self.patient.pk]),
                {},
                ("anonymous", "tech_admin"),
            ),
            (
                reverse("patients:unarchive", args=[self.archived_patient.pk]),
                {},
                ("anonymous", "tech_admin"),
            ),
            (
                reverse("appointments:create"),
                appt_payload,
                ("anonymous", "tech_admin"),
            ),
            (
                reverse("appointments:edit", args=[self.appointment.pk]),
                {**appt_payload, "start": self.edit_start_str},
                ("anonymous", "tech_admin"),
            ),
            (
                reverse("appointments:status", args=[self.appointment.pk]),
                {"status": Appointment.Status.DONE},
                ("anonymous", "tech_admin"),
            ),
            (
                reverse("appointments:transition", args=[self.appointment.pk]),
                {"status": Appointment.Status.ARRIVED},
                ("anonymous", "dentist", "tech_admin"),
            ),
            (
                reverse("care:create", args=[self.patient.pk]),
                act_payload,
                ("anonymous", "secretary", "tech_admin"),
            ),
            (
                reverse("care:cancel", args=[self.act.pk]),
                {"reason": "Tentative refusée"},
                ("anonymous", "secretary", "tech_admin"),
            ),
            (
                reverse("payments:create", args=[self.patient.pk]),
                payment_payload,
                ("anonymous", "tech_admin"),
            ),
            (
                reverse("payments:cancel", args=[self.payment.pk]),
                {"reason": "Tentative refusée"},
                ("anonymous", "secretary", "tech_admin"),
            ),
        ]

        initial_counts = (
            Patient.objects.count(),
            Appointment.objects.count(),
            PerformedAct.objects.count(),
            Payment.objects.count(),
            AuditLog.objects.count(),
        )

        for url, payload, profiles in cases:
            for profile in profiles:
                with self.subTest(url=url, profile=profile):
                    self._login(profile)
                    response = self.client.post(url, payload)
                    if profile == "anonymous":
                        self._assert_redirects_to(
                            response, f"{login_url}?next=", f"POST {url} [anonymous]"
                        )
                    else:
                        self.assertEqual(
                            response.status_code,
                            403,
                            f"POST {url} [{profile}]",
                        )

                    self.assertEqual(
                        (
                            Patient.objects.count(),
                            Appointment.objects.count(),
                            PerformedAct.objects.count(),
                            Payment.objects.count(),
                            AuditLog.objects.count(),
                        ),
                        initial_counts,
                        f"Effet de bord détecté sur POST {url} [{profile}]",
                    )

        self.patient.refresh_from_db()
        self.act.refresh_from_db()
        self.payment.refresh_from_db()
        self.appointment.refresh_from_db()
        self.assertFalse(self.patient.is_archived)
        self.assertEqual(self.patient.last_name, "Khelifi")
        self.assertIsNone(self.act.cancelled_at)
        self.assertIsNone(self.payment.cancelled_at)
        self.assertEqual(self.appointment.status, Appointment.Status.SCHEDULED)

    def test_authorized_posts_matrix(self):
        # Tester secrétaire AVANT dentiste pour vérifier que les champs sentinelles
        # ne sont pas modifiés par la secrétaire avant la mise à jour du dentiste.
        for profile in ("secretary", "dentist"):
            with self.subTest(action="patient_create", profile=profile):
                self._login(profile)
                response = self.client.post(
                    reverse("patients:create"),
                    {
                        "last_name": f"Nouveau_{profile}",
                        "first_name": "Patient",
                        "phone": "0550001122",
                        "birth_date": "",
                        "consent_date": "",
                        "allergies": "FORGED_ALLERGY",
                        "medical_history": "FORGED_HISTORY",
                    },
                )
                created = Patient.objects.get(last_name=f"Nouveau_{profile}")
                self._assert_redirects_to(
                    response, reverse("patients:detail", args=[created.pk])
                )
                if profile == "secretary":
                    self.assertEqual(created.allergies, "")
                    self.assertEqual(created.medical_history, "")
                else:
                    self.assertEqual(created.allergies, "FORGED_ALLERGY")
                    self.assertEqual(created.medical_history, "FORGED_HISTORY")

            with self.subTest(action="patient_edit", profile=profile):
                self._login(profile)
                response = self.client.post(
                    reverse("patients:edit", args=[self.patient.pk]),
                    {
                        "last_name": self.patient.last_name,
                        "first_name": self.patient.first_name,
                        "phone": "0550112244",
                        "birth_date": "",
                        "consent_date": "",
                        "allergies": "ALTERED_ALLERGY",
                        "medical_history": "ALTERED_HISTORY",
                    },
                )
                self._assert_redirects_to(
                    response, reverse("patients:detail", args=[self.patient.pk])
                )
                self.patient.refresh_from_db()
                if profile == "secretary":
                    self.assertEqual(self.patient.allergies, ALLERGY_SENTINEL)
                    self.assertEqual(self.patient.medical_history, HISTORY_SENTINEL)

            with self.subTest(action="payment_create", profile=profile):
                self._login(profile)
                count_before = Payment.objects.count()
                response = self.client.post(
                    reverse("payments:create", args=[self.patient.pk]),
                    {"amount": "250.00", "method": Payment.Method.CASH},
                )
                self._assert_redirects_to(
                    response, reverse("patients:detail", args=[self.patient.pk])
                )
                self.assertEqual(Payment.objects.count(), count_before + 1)

        # Dentiste seul : création/annulation d'acte et annulation de paiement
        self._login("dentist")
        act_response = self.client.post(
            reverse("care:create", args=[self.patient.pk]),
            {
                "act_type": self.act_type.pk,
                "date": self.today.isoformat(),
                "tooth": "21",
                "price": "3000.00",
                "clinical_note": "Note autorisée dentiste",
            },
        )
        self._assert_redirects_to(
            act_response, reverse("patients:detail", args=[self.patient.pk])
        )
        new_act = PerformedAct.objects.exclude(pk=self.act.pk).get()

        cancel_act_resp = self.client.post(
            reverse("care:cancel", args=[new_act.pk]),
            {"reason": "Erreur de saisie"},
        )
        self._assert_redirects_to(
            cancel_act_resp, reverse("patients:detail", args=[self.patient.pk])
        )
        new_act.refresh_from_db()
        self.assertIsNotNone(new_act.cancelled_at)

        cancel_pay_resp = self.client.post(
            reverse("payments:cancel", args=[self.payment.pk]),
            {"reason": "Erreur de saisie"},
        )
        self._assert_redirects_to(
            cancel_pay_resp, reverse("patients:detail", args=[self.patient.pk])
        )
        self.payment.refresh_from_db()
        self.assertIsNotNone(self.payment.cancelled_at)

        # RDV : création, édition, changement de statut par la secrétaire
        self._login("secretary")
        create_appt_resp = self.client.post(
            reverse("appointments:create"),
            {
                "patient": self.patient.pk,
                "dentist": self.dentist.pk,
                "start": self.free_start_str,
                "duration": 30,
                "reason": "Création secrétaire",
            },
        )
        self._assert_redirects_to(create_appt_resp, reverse("appointments:list"))
        new_appt = Appointment.objects.exclude(pk=self.appointment.pk).get()

        edit_appt_resp = self.client.post(
            reverse("appointments:edit", args=[new_appt.pk]),
            {
                "patient": self.patient.pk,
                "dentist": self.dentist.pk,
                "start": self.edit_start_str,
                "duration": 45,
                "reason": "Modifié secrétaire",
            },
        )
        self._assert_redirects_to(edit_appt_resp, reverse("appointments:list"))

        status_resp = self.client.post(
            reverse("appointments:status", args=[new_appt.pk]),
            {"status": Appointment.Status.ARRIVED},
        )
        self._assert_redirects_to(status_resp, reverse("appointments:list"))
        new_appt.refresh_from_db()
        self.assertEqual(new_appt.status, Appointment.Status.ARRIVED)

        # Archivage puis désarchivage patient
        archive_resp = self.client.post(
            reverse("patients:archive", args=[self.patient.pk])
        )
        self._assert_redirects_to(archive_resp, reverse("patients:list"))
        self.patient.refresh_from_db()
        self.assertTrue(self.patient.is_archived)

        unarchive_resp = self.client.post(
            reverse("patients:unarchive", args=[self.patient.pk])
        )
        self._assert_redirects_to(
            unarchive_resp, reverse("patients:detail", args=[self.patient.pk])
        )
        self.patient.refresh_from_db()
        self.assertFalse(self.patient.is_archived)

    def test_secretary_never_sees_clinical_note_on_any_page(self):
        self._login("secretary")

        pages_to_check = [
            reverse("accounts:login"),
            reverse("accounts:password_change"),
            reverse("accounts:home"),
            reverse("dashboard"),
            reverse("appointments:list"),
            f"{reverse('appointments:list')}?view=week",
            reverse("appointments:create"),
            reverse("appointments:edit", args=[self.appointment.pk]),
            reverse("patients:list"),
            reverse("patients:archived"),
            f"{reverse('patients:list')}?q={self.patient.last_name}",
            reverse("patients:create"),
            reverse("patients:detail", args=[self.patient.pk]),
            reverse("patients:edit", args=[self.patient.pk]),
            reverse("payments:create", args=[self.patient.pk]),
            reverse("payments:summary"),
            reverse("payments:receipt", args=[self.payment.pk]),
            # Pages refusées (403)
            reverse("care:create", args=[self.patient.pk]),
            reverse("care:cancel", args=[self.act.pk]),
            reverse("payments:cancel", args=[self.payment.pk]),
        ]

        detail_url = reverse("patients:detail", args=[self.patient.pk])
        dashboard_url = reverse("dashboard")
        for url in pages_to_check:
            with self.subTest(url=url):
                if url == detail_url:
                    with CaptureQueriesContext(connection) as ctx:
                        response = self.client.get(url, follow=True)
                    sql_text = " ".join(q["sql"] for q in ctx.captured_queries).lower()
                    self.assertNotIn("clinical_note", sql_text)
                    for act_row in response.context["acts"]:
                        self.assertNotIn("clinical_note", act_row)
                elif url == dashboard_url:
                    with CaptureQueriesContext(connection) as ctx:
                        response = self.client.get(url, follow=True)
                    sql_text = " ".join(q["sql"] for q in ctx.captured_queries).lower()
                    self.assertNotIn("clinical_note", sql_text)
                    self.assertNotIn("allergies", sql_text)
                else:
                    response = self.client.get(url, follow=True)

                body = response.content.decode("utf-8")
                self.assertNotIn(
                    CLINICAL_NOTE_SENTINEL,
                    body,
                    f"Fuite de note clinique détectée dans le HTML de {url}",
                )
                if response.context is not None:
                    contexts = (
                        response.context
                        if isinstance(response.context, list)
                        else [response.context]
                    )
                    for ctx in contexts:
                        flattened = ctx.flatten() if hasattr(ctx, "flatten") else ctx
                        self.assertNotIn(
                            CLINICAL_NOTE_SENTINEL,
                            repr(flattened),
                            f"Fuite de note clinique détectée dans le contexte de {url}",
                        )

        # Redirections suivies après POST autorisés par la secrétaire
        post_checks = [
            (
                reverse("appointments:status", args=[self.appointment.pk]),
                {"status": Appointment.Status.ARRIVED},
            ),
            (
                reverse("patients:archive", args=[self.patient.pk]),
                {},
            ),
            (
                reverse("patients:unarchive", args=[self.patient.pk]),
                {},
            ),
        ]
        for url, payload in post_checks:
            with self.subTest(post_url=url):
                response = self.client.post(url, payload, follow=True)
                self.assertNotIn(
                    CLINICAL_NOTE_SENTINEL,
                    response.content.decode("utf-8"),
                    f"Fuite de note clinique après POST {url}",
                )
