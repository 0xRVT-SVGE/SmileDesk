from django.test import SimpleTestCase, RequestFactory
from django.template.loader import render_to_string
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth import get_user_model


class BaseTemplateTests(SimpleTestCase):

    def setUp(self):
        self.factory = RequestFactory()

    def render_base(self, user):
        request = self.factory.get("/")
        request.user = user

        return render_to_string(
            "base.html",
            request=request
        )

    def test_anonymous_user_does_not_see_menu(self):
        html = self.render_base(AnonymousUser())

        self.assertIn("SmileDesk", html)
        self.assertNotIn("/appointments/", html)
        self.assertNotIn("/patients/", html)

    def test_authenticated_user_sees_menu_and_csrf(self):
        User = get_user_model()
        user = User(username="testuser")

        html = self.render_base(user)

        self.assertIn("/appointments/", html)
        self.assertIn("/patients/", html)
        self.assertIn("testuser", html)
        self.assertIn('name="csrfmiddlewaretoken"', html)

    def test_no_external_bootstrap_cdn(self):
        html = self.render_base(AnonymousUser())

        self.assertNotIn("cdn.jsdelivr.net", html)
        self.assertNotIn("cdnjs.cloudflare.com", html)