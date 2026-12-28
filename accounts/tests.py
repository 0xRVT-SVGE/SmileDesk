from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponse
from django.test import Client, RequestFactory, TestCase
from django.urls import reverse

from .decorators import role_required
from .models import User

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

    def test_logout_post_logs_out_and_redirects_to_login(self):
        self.client.force_login(self.dentist)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_logout_get_returns_405(self):
        self.client.force_login(self.dentist)
        response = self.client.get(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 405)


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
