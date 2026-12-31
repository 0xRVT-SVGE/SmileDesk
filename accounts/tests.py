from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages import get_messages
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import CommandError, call_command
from django.http import HttpResponse
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from appointments.models import Appointment
from care.models import ActType, PerformedAct
from care.services import cancel_performed_act, create_performed_act
from patients.models import Patient
from payments.models import Payment
from payments.services import balance, cancel_payment, create_payment

from .decorators import role_required
from .management.commands import seed_demo
from .models import User
from .services import (
    LOGIN_LOCKOUT_SECONDS,
    MAX_LOGIN_ATTEMPTS,
    is_login_blocked,
)
from .views import LOCKOUT_ERROR_MESSAGE

TEST_PASSWORD = "test-password-123!"


class UserModelTests(TestCase):
    def test_active_user_model_is_accounts_user(self):
        self.assertIs(get_user_model(), User)

    def test_dentist_saved_with_role(self):
        dentist = User.objects.create_user(
            username="dr_test",
            password=TEST_PASSWORD,
            role=User.Role.DENTIST,
        )
        dentist.refresh_from_db()
        self.assertEqual(dentist.role, User.Role.DENTIST)

    def test_superuser_has_empty_role(self):
        admin = User.objects.create_superuser(
            username="admin_test",
            email="admin@example.test",
            password=TEST_PASSWORD,
        )
        admin.refresh_from_db()
        self.assertEqual(admin.role, "")

    def test_unknown_role_rejected_by_full_clean(self):
        user = User(
            username="bad_role",
            password=TEST_PASSWORD,
            role="RECEPTIONIST",
        )
        with self.assertRaises(ValidationError) as ctx:
            user.full_clean()
        self.assertIn("role", ctx.exception.message_dict)


class AuthenticationAndHomeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dentist = User.objects.create_user(
            username="dentist_user",
            password=TEST_PASSWORD,
            role=User.Role.DENTIST,
        )
        cls.secretary = User.objects.create_user(
            username="secretary_user",
            password=TEST_PASSWORD,
            role=User.Role.SECRETARY,
        )
        cls.staff_no_role = User.objects.create_user(
            username="staff_user",
            password=TEST_PASSWORD,
            is_staff=True,
        )
        cls.superuser_no_role = User.objects.create_superuser(
            username="super_user",
            email="super@example.test",
            password=TEST_PASSWORD,
        )
        cls.no_role_non_staff = User.objects.create_user(
            username="plain_user",
            password=TEST_PASSWORD,
        )

    def setUp(self):
        cache.clear()

    def test_anonymous_redirected_to_login_from_home(self):
        response = self.client.get(reverse("accounts:home"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('accounts:home')}",
        )

    def test_anonymous_redirected_to_login_from_logout(self):
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('accounts:logout')}",
        )

    def test_login_page_renders_french_template_with_csrf(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/login.html")
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertContains(response, "Se connecter")
        html = response.content.decode()
        head = html.split("</head>", 1)[0]
        script_tag = '<script src="/static/js/theme.js"></script>'
        self.assertIn(script_tag, head)
        self.assertNotIn("defer", head)
        self.assertLess(head.index(script_tag), head.index("<style>"))
        self.assertIn('html[data-bs-theme="dark"]', head)
        self.assertIn("color-scheme: dark;", head)

    def test_login_post_valid_authenticates_and_redirects(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": self.dentist.username, "password": TEST_PASSWORD},
        )
        self.assertRedirects(
            response,
            reverse("accounts:home"),
            fetch_redirect_response=False,
        )
        self.assertTrue(response.wsgi_request.user.is_authenticated)

    def test_login_post_without_csrf_token_is_refused(self):
        csrf_client = Client(enforce_csrf_checks=True)
        response = csrf_client.post(
            reverse("accounts:login"),
            {"username": self.dentist.username, "password": TEST_PASSWORD},
        )
        self.assertEqual(response.status_code, 403)

    def test_home_redirects_dentist_to_appointments(self):
        self.client.force_login(self.dentist)
        response = self.client.get(reverse("accounts:home"))
        self.assertRedirects(response, "/appointments/", fetch_redirect_response=False)

    def test_home_redirects_secretary_to_appointments(self):
        self.client.force_login(self.secretary)
        response = self.client.get(reverse("accounts:home"))
        self.assertRedirects(response, "/appointments/", fetch_redirect_response=False)

    def test_home_redirects_staff_without_role_to_admin(self):
        self.client.force_login(self.staff_no_role)
        response = self.client.get(reverse("accounts:home"))
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)

    def test_home_redirects_superuser_without_role_to_admin(self):
        self.client.force_login(self.superuser_no_role)
        response = self.client.get(reverse("accounts:home"))
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)

    def test_home_returns_403_for_user_without_role_and_not_staff(self):
        self.client.force_login(self.no_role_non_staff)
        response = self.client.get(reverse("accounts:home"))
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "403.html")
        self.assertContains(response, "Accès refusé", status_code=403)
        html = response.content.decode()
        head = html.split("</head>", 1)[0]
        script_tag = '<script src="/static/js/theme.js"></script>'
        self.assertIn(script_tag, head)
        self.assertNotIn("defer", head)
        self.assertLess(head.index(script_tag), head.index("<style>"))
        self.assertIn('html[data-bs-theme="dark"]', head)
        self.assertIn("color-scheme: dark;", head)

    def test_logout_post_logs_out_and_redirects_to_login(self):
        self.client.force_login(self.dentist)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_logout_get_returns_405(self):
        self.client.force_login(self.dentist)
        response = self.client.get(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 405)

    def test_admin_login_post_does_not_authenticate(self):
        response = self.client.post(
            "/admin/login/",
            {
                "username": self.superuser_no_role.username,
                "password": TEST_PASSWORD,
            },
        )
        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next=/admin/",
            fetch_redirect_response=False,
        )
        self.assertFalse(response.wsgi_request.user.is_authenticated)


class LoginRateLimitTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="rate_user",
            password=TEST_PASSWORD,
            role=User.Role.DENTIST,
        )
        cls.other_user = User.objects.create_user(
            username="other_rate_user",
            password=TEST_PASSWORD,
            role=User.Role.SECRETARY,
        )

    def setUp(self):
        cache.clear()

    def _post_login(self, username, password, ip="127.0.0.1"):
        return self.client.post(
            reverse("accounts:login"),
            {"username": username, "password": password},
            REMOTE_ADDR=ip,
        )

    def test_blocks_after_five_failures_even_with_valid_password(self):
        for _ in range(MAX_LOGIN_ATTEMPTS):
            response = self._post_login(self.user.username, "wrong-password")
            self.assertEqual(response.status_code, 200)

        self.assertTrue(is_login_blocked(self.user.username, "127.0.0.1"))

        blocked = self._post_login(self.user.username, TEST_PASSWORD)
        self.assertEqual(blocked.status_code, 429)
        self.assertContains(blocked, LOCKOUT_ERROR_MESSAGE, status_code=429)
        self.assertFalse(blocked.wsgi_request.user.is_authenticated)

    def test_lockout_normalizes_username_and_uses_ip(self):
        for _ in range(MAX_LOGIN_ATTEMPTS):
            self._post_login("  Rate_User  ", "wrong-password", ip="10.0.0.1")

        blocked = self._post_login("rate_user", TEST_PASSWORD, ip="10.0.0.1")
        self.assertEqual(blocked.status_code, 429)

        # Autre IP : non bloqué
        other_ip = self._post_login(self.user.username, TEST_PASSWORD, ip="10.0.0.2")
        self.assertRedirects(
            other_ip,
            reverse("accounts:home"),
            fetch_redirect_response=False,
        )

        # Autre identifiant sur la même IP : non bloqué
        self.client.logout()
        other_user = self._post_login(
            self.other_user.username, TEST_PASSWORD, ip="10.0.0.1"
        )
        self.assertRedirects(
            other_user,
            reverse("accounts:home"),
            fetch_redirect_response=False,
        )

    def test_success_resets_failure_counter(self):
        for _ in range(MAX_LOGIN_ATTEMPTS - 1):
            response = self._post_login(self.user.username, "wrong-password")
            self.assertEqual(response.status_code, 200)

        ok = self._post_login(self.user.username, TEST_PASSWORD)
        self.assertRedirects(
            ok,
            reverse("accounts:home"),
            fetch_redirect_response=False,
        )
        self.client.logout()

        # Le compteur étant remis à zéro, 4 nouveaux échecs ne bloquent pas
        for _ in range(MAX_LOGIN_ATTEMPTS - 1):
            response = self._post_login(self.user.username, "wrong-password")
            self.assertEqual(response.status_code, 200)

        ok_again = self._post_login(self.user.username, TEST_PASSWORD)
        self.assertRedirects(
            ok_again,
            reverse("accounts:home"),
            fetch_redirect_response=False,
        )

    def test_empty_username_does_not_block(self):
        for _ in range(MAX_LOGIN_ATTEMPTS + 1):
            response = self._post_login("   ", "wrong-password")
            self.assertEqual(response.status_code, 200)

    def test_lockout_ttl_is_fifteen_minutes(self):
        self.assertEqual(LOGIN_LOCKOUT_SECONDS, 900)
        with patch("accounts.services.cache.set", wraps=cache.set) as mock_set:
            for _ in range(MAX_LOGIN_ATTEMPTS):
                self._post_login(self.user.username, "wrong-password")

        self.assertTrue(mock_set.called)
        self.assertEqual(mock_set.call_args.kwargs.get("timeout"), 900)

        # Expiration du cache : connexion de nouveau possible
        cache.clear()
        ok = self._post_login(self.user.username, TEST_PASSWORD)
        self.assertRedirects(
            ok,
            reverse("accounts:home"),
            fetch_redirect_response=False,
        )

    def test_lockout_normalizes_username_nfkc(self):
        dr_amrani = User.objects.create_user(
            username="dr_amrani",
            password=TEST_PASSWORD,
            role=User.Role.DENTIST,
        )
        for _ in range(MAX_LOGIN_ATTEMPTS):
            response = self._post_login(dr_amrani.username, "wrong-password")
            self.assertEqual(response.status_code, 200)

        blocked = self._post_login("\uff44r_amrani", TEST_PASSWORD)
        self.assertEqual(blocked.status_code, 429)
        self.assertContains(blocked, LOCKOUT_ERROR_MESSAGE, status_code=429)
        self.assertFalse(blocked.wsgi_request.user.is_authenticated)


class PasswordChangeTests(TestCase):
    NEW_PASSWORD = "New-Strong-Password-456!"

    @classmethod
    def setUpTestData(cls):
        cls.dentist = User.objects.create_user(
            username="pwd_dentist",
            password=TEST_PASSWORD,
            role=User.Role.DENTIST,
        )
        cls.secretary = User.objects.create_user(
            username="pwd_secretary",
            password=TEST_PASSWORD,
            role=User.Role.SECRETARY,
        )
        cls.tech_admin = User.objects.create_superuser(
            username="pwd_admin",
            email="pwd_admin@example.test",
            password=TEST_PASSWORD,
        )
        cls.plain_user = User.objects.create_user(
            username="pwd_plain",
            password=TEST_PASSWORD,
        )

    def setUp(self):
        cache.clear()

    def test_anonymous_redirected_to_login(self):
        url = reverse("accounts:password_change")
        response = self.client.get(url)
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={url}")

    def test_all_authenticated_users_can_view_form(self):
        url = reverse("accounts:password_change")
        for user in (self.dentist, self.secretary, self.tech_admin, self.plain_user):
            with self.subTest(username=user.username):
                self.client.force_login(user)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "accounts/password_change.html")
                self.assertContains(response, "csrfmiddlewaretoken")
                self.assertContains(response, "Modifier le mot de passe")

    def test_rejects_wrong_old_password(self):
        self.client.force_login(self.dentist)
        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": "wrong-old-password",
                "new_password1": self.NEW_PASSWORD,
                "new_password2": self.NEW_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.dentist.refresh_from_db()
        self.assertTrue(self.dentist.check_password(TEST_PASSWORD))

    def test_rejects_mismatched_new_passwords(self):
        self.client.force_login(self.dentist)
        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": TEST_PASSWORD,
                "new_password1": self.NEW_PASSWORD,
                "new_password2": "Another-Password-789!",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.dentist.refresh_from_db()
        self.assertTrue(self.dentist.check_password(TEST_PASSWORD))

    def test_valid_change_redirects_home_with_message_and_keeps_session(self):
        self.client.force_login(self.secretary)
        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": TEST_PASSWORD,
                "new_password1": self.NEW_PASSWORD,
                "new_password2": self.NEW_PASSWORD,
            },
        )
        self.assertRedirects(
            response,
            reverse("accounts:home"),
            fetch_redirect_response=False,
        )
        msgs = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn("Votre mot de passe a été modifié.", msgs)
        self.assertTrue(response.wsgi_request.user.is_authenticated)

        self.secretary.refresh_from_db()
        self.assertFalse(self.secretary.check_password(TEST_PASSWORD))
        self.assertTrue(self.secretary.check_password(self.NEW_PASSWORD))

        # Session toujours valide après changement
        self.assertEqual(
            self.client.get(reverse("accounts:password_change")).status_code, 200
        )

    def test_tech_admin_change_redirects_to_home(self):
        self.client.force_login(self.tech_admin)
        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": TEST_PASSWORD,
                "new_password1": self.NEW_PASSWORD,
                "new_password2": self.NEW_PASSWORD,
            },
        )
        self.assertRedirects(
            response,
            reverse("accounts:home"),
            fetch_redirect_response=False,
        )
        msgs = [str(m) for m in get_messages(response.wsgi_request)]
        self.assertIn("Votre mot de passe a été modifié.", msgs)


class RoleRequiredDecoratorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.factory = RequestFactory()
        cls.dentist = User.objects.create_user(
            username="dr_decorator",
            password=TEST_PASSWORD,
            role=User.Role.DENTIST,
        )
        cls.secretary = User.objects.create_user(
            username="sec_decorator",
            password=TEST_PASSWORD,
            role=User.Role.SECRETARY,
        )
        cls.superuser = User.objects.create_superuser(
            username="super_decorator",
            email="super_dec@example.test",
            password=TEST_PASSWORD,
        )
        cls.plain_user = User.objects.create_user(
            username="plain_decorator",
            password=TEST_PASSWORD,
        )

    def _make_request(self, user, path="/protected/"):
        request = self.factory.get(path)
        request.user = user
        return request

    def test_allows_matching_role(self):
        @role_required(User.Role.DENTIST)
        def view(request):
            return HttpResponse("ok")

        response = view(self._make_request(self.dentist))
        self.assertEqual(response.status_code, 200)

    def test_allows_multiple_roles(self):
        @role_required(User.Role.DENTIST, User.Role.SECRETARY)
        def view(request):
            return HttpResponse("ok")

        self.assertEqual(view(self._make_request(self.dentist)).status_code, 200)
        self.assertEqual(view(self._make_request(self.secretary)).status_code, 200)

    def test_denies_wrong_role(self):
        @role_required(User.Role.DENTIST)
        def view(request):
            return HttpResponse("ok")

        with self.assertRaises(PermissionDenied):
            view(self._make_request(self.secretary))

    def test_denies_superuser_without_role(self):
        @role_required(User.Role.DENTIST, User.Role.SECRETARY)
        def view(request):
            return HttpResponse("ok")

        with self.assertRaises(PermissionDenied):
            view(self._make_request(self.superuser))

    def test_denies_user_without_role(self):
        @role_required(User.Role.DENTIST, User.Role.SECRETARY)
        def view(request):
            return HttpResponse("ok")

        with self.assertRaises(PermissionDenied):
            view(self._make_request(self.plain_user))

    def test_redirects_anonymous_user_when_called_directly(self):
        @role_required(User.Role.DENTIST)
        def view(request):
            return HttpResponse("ok")

        response = view(self._make_request(AnonymousUser(), path="/protected/"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/login/?next=/protected/")


class SeedDemoCommandTests(TestCase):
    def _mock_passwords(self):
        values = []
        for idx in range(len(seed_demo.ACCOUNTS_SPEC)):
            pwd = f"DemoSeed!{idx}x9qZ"
            values.extend([pwd, pwd])
        return values

    @override_settings(DEBUG=False)
    @patch("accounts.management.commands.seed_demo.getpass.getpass")
    def test_refused_when_debug_false(self, mock_getpass):
        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())

        mock_getpass.assert_not_called()
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(ActType.objects.count(), 0)
        self.assertEqual(Patient.objects.count(), 0)
        self.assertEqual(PerformedAct.objects.count(), 0)
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(Appointment.objects.count(), 0)

    @override_settings(DEBUG=True)
    @patch("accounts.management.commands.seed_demo.getpass.getpass")
    def test_creates_expected_demo_data_without_overlap(self, mock_getpass):
        mock_getpass.side_effect = self._mock_passwords()
        out = StringIO()

        call_command("seed_demo", stdout=out)

        self.assertEqual(User.objects.count(), len(seed_demo.ACCOUNTS_SPEC))
        self.assertEqual(
            User.objects.filter(role=User.Role.DENTIST).count(), 2
        )
        self.assertEqual(
            User.objects.filter(role=User.Role.SECRETARY).count(), 1
        )
        admin = User.objects.get(username="admin_demo")
        self.assertTrue(admin.is_superuser)
        self.assertEqual(admin.role, "")
        self.assertTrue(admin.check_password("DemoSeed!3x9qZ"))
        self.assertNotIn("DemoSeed!", out.getvalue())

        self.assertEqual(ActType.objects.count(), len(seed_demo.ACT_TYPES_SPEC))
        self.assertEqual(ActType.objects.filter(is_active=False).count(), 1)
        self.assertEqual(Patient.objects.count(), 10)
        self.assertEqual(Patient.objects.filter(is_archived=True).count(), 1)
        self.assertTrue(Patient.objects.exclude(allergies="").exists())

        self.assertEqual(PerformedAct.objects.count(), 17)
        self.assertEqual(
            PerformedAct.objects.filter(cancelled_at__isnull=False).count(), 1
        )
        self.assertEqual(Payment.objects.count(), 11)
        self.assertEqual(
            Payment.objects.filter(cancelled_at__isnull=False).count(), 1
        )

        # Soldes variés : reste dû, soldé, avance
        khelifi = Patient.objects.get(last_name="Khelifi", first_name="Amine")
        boudiaf = Patient.objects.get(last_name="Boudiaf", first_name="Meriem")
        cherif = Patient.objects.get(last_name="Cherif", first_name="Youssef")
        haddad = Patient.objects.get(last_name="Haddad", first_name="Ines")
        self.assertEqual(balance(khelifi), Decimal("5000.00"))
        self.assertEqual(balance(boudiaf), Decimal("0.00"))
        self.assertEqual(balance(cherif), Decimal("-8500.00"))
        self.assertEqual(balance(haddad), Decimal("0.00"))

        today = timezone.localdate()
        self.assertEqual(Appointment.objects.count(), len(seed_demo.APPOINTMENTS_SPEC))
        today_appointments = [
            appt
            for appt in Appointment.objects.all()
            if timezone.localtime(appt.start).date() == today
        ]
        self.assertGreaterEqual(len(today_appointments), 5)

        week_appointments = [
            appt
            for appt in Appointment.objects.all()
            if today <= timezone.localtime(appt.start).date() <= today + timedelta(days=6)
        ]
        self.assertGreater(len(week_appointments), len(today_appointments))

        archived_patient = Patient.objects.get(is_archived=True)
        self.assertTrue(
            Appointment.objects.filter(patient=archived_patient).exists()
        )

        # Aucun chevauchement entre RDV actifs d'un même dentiste
        for dentist in User.objects.filter(role=User.Role.DENTIST):
            active = list(
                Appointment.objects.filter(dentist=dentist)
                .exclude(status=Appointment.Status.CANCELLED)
                .order_by("start")
            )
            for appt in active:
                self.assertGreater(appt.end, appt.start)
            for prev, curr in zip(active, active[1:]):
                self.assertLessEqual(prev.end, curr.start)

    @override_settings(DEBUG=True)
    @patch("accounts.management.commands.seed_demo.getpass.getpass")
    @patch(
        "accounts.management.commands.seed_demo.cancel_payment",
        wraps=cancel_payment,
    )
    @patch(
        "accounts.management.commands.seed_demo.create_payment",
        wraps=create_payment,
    )
    @patch(
        "accounts.management.commands.seed_demo.cancel_performed_act",
        wraps=cancel_performed_act,
    )
    @patch(
        "accounts.management.commands.seed_demo.create_performed_act",
        wraps=create_performed_act,
    )
    def test_uses_services_for_acts_and_payments(
        self,
        mock_create_act,
        mock_cancel_act,
        mock_create_payment,
        mock_cancel_payment,
        mock_getpass,
    ):
        mock_getpass.side_effect = self._mock_passwords()

        call_command("seed_demo", stdout=StringIO())

        self.assertEqual(mock_create_act.call_count, 17)
        self.assertEqual(mock_cancel_act.call_count, 1)
        self.assertEqual(mock_create_payment.call_count, 11)
        self.assertEqual(mock_cancel_payment.call_count, 1)

    @override_settings(DEBUG=True)
    @patch("accounts.management.commands.seed_demo.getpass.getpass")
    def test_idempotent_on_second_run(self, mock_getpass):
        mock_getpass.side_effect = self._mock_passwords()
        call_command("seed_demo", stdout=StringIO())

        counts_after_first = (
            User.objects.count(),
            ActType.objects.count(),
            Patient.objects.count(),
            PerformedAct.objects.count(),
            Payment.objects.count(),
            Appointment.objects.count(),
        )
        password_hash = User.objects.get(username="dr_amrani").password

        mock_getpass.reset_mock()
        mock_getpass.side_effect = AssertionError("Ne doit pas redemander les mots de passe")
        call_command("seed_demo", stdout=StringIO())

        mock_getpass.assert_not_called()
        counts_after_second = (
            User.objects.count(),
            ActType.objects.count(),
            Patient.objects.count(),
            PerformedAct.objects.count(),
            Payment.objects.count(),
            Appointment.objects.count(),
        )
        self.assertEqual(counts_after_first, counts_after_second)
        self.assertEqual(
            User.objects.get(username="dr_amrani").password,
            password_hash,
        )

    @override_settings(DEBUG=True)
    @patch("accounts.management.commands.seed_demo.getpass.getpass")
    def test_idempotent_acts_and_balances_when_run_next_day(self, mock_getpass):
        mock_getpass.side_effect = self._mock_passwords()
        day1 = timezone.localdate()
        day2 = day1 + timedelta(days=1)

        with patch(
            "accounts.management.commands.seed_demo.timezone.localdate",
            return_value=day1,
        ):
            call_command("seed_demo", stdout=StringIO())

        counts_day1 = (
            User.objects.count(),
            ActType.objects.count(),
            Patient.objects.count(),
            PerformedAct.objects.count(),
            Payment.objects.count(),
        )
        balances_day1 = {
            patient.pk: balance(patient) for patient in Patient.objects.all()
        }

        mock_getpass.reset_mock()
        mock_getpass.side_effect = AssertionError(
            "Ne doit pas redemander les mots de passe"
        )
        with patch(
            "accounts.management.commands.seed_demo.timezone.localdate",
            return_value=day2,
        ):
            call_command("seed_demo", stdout=StringIO())

        mock_getpass.assert_not_called()
        counts_day2 = (
            User.objects.count(),
            ActType.objects.count(),
            Patient.objects.count(),
            PerformedAct.objects.count(),
            Payment.objects.count(),
        )
        balances_day2 = {
            patient.pk: balance(patient) for patient in Patient.objects.all()
        }
        self.assertEqual(counts_day1, counts_day2)
        self.assertEqual(balances_day1, balances_day2)

    @override_settings(DEBUG=True)
    @patch("accounts.management.commands.seed_demo.getpass.getpass")
    def test_rejects_mismatched_password_without_creating_data(self, mock_getpass):
        mock_getpass.side_effect = ["DemoSeed!0x9qZ", "Different!999Z"]

        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())

        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(Patient.objects.count(), 0)

    @override_settings(DEBUG=True)
    @patch("accounts.management.commands.seed_demo.getpass.getpass")
    def test_rejects_weak_password_without_creating_data(self, mock_getpass):
        mock_getpass.side_effect = ["1234", "1234"]

        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())

        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(Patient.objects.count(), 0)
