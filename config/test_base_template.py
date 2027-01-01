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
        self.assertNotIn("/dashboard/", html)
        self.assertNotIn("/appointments/", html)
        self.assertNotIn("/patients/", html)
        self.assertNotIn("/payments/summary/", html)
        self.assertNotIn("/password/", html)

    def test_authenticated_user_sees_menu_and_csrf(self):
        User = get_user_model()
        user = User(username="testuser", role=User.Role.SECRETARY)

        html = self.render_base(user)

        self.assertIn("/dashboard/", html)
        self.assertIn("Tableau de bord", html)
        self.assertIn("/appointments/", html)
        self.assertIn("/patients/", html)
        self.assertIn("/payments/summary/", html)
        self.assertIn("Caisse", html)
        self.assertIn("/password/", html)
        self.assertIn("testuser", html)
        self.assertIn('name="csrfmiddlewaretoken"', html)

    def test_authenticated_user_without_role_hides_agenda_and_patients(self):
        User = get_user_model()
        user = User(username="adminuser", is_staff=True, role="")

        html = self.render_base(user)

        self.assertNotIn("/dashboard/", html)
        self.assertNotIn("/appointments/", html)
        self.assertNotIn("/patients/", html)
        self.assertNotIn("/payments/summary/", html)
        self.assertIn("/password/", html)
        self.assertIn("/admin/", html)
        self.assertIn("adminuser", html)
        self.assertIn('name="csrfmiddlewaretoken"', html)

    def test_no_external_bootstrap_cdn(self):
        html = self.render_base(AnonymousUser())

        self.assertNotIn("cdn.jsdelivr.net", html)
        self.assertNotIn("cdnjs.cloudflare.com", html)

    def test_navbar_hidden_when_printing(self):
        html = self.render_base(AnonymousUser())
        self.assertRegex(html, r'<nav[^>]*d-print-none[^>]*>')

    def test_theme_js_loaded_in_head_before_css_without_defer(self):
        html = self.render_base(AnonymousUser())
        head = html.split("</head>", 1)[0]
        script_tag = '<script src="/static/js/theme.js"></script>'
        css_href = "/static/vendor/bootstrap/css/bootstrap.min.css"
        theme_css_href = "/static/css/theme.css"

        self.assertIn(script_tag, head)
        self.assertNotIn("defer", head)
        self.assertLess(head.index(script_tag), head.index(css_href))
        self.assertIn(theme_css_href, head)
        self.assertLess(head.index(css_href), head.index(theme_css_href))

    def test_theme_toggle_button_for_authenticated_user_only(self):
        anon_html = self.render_base(AnonymousUser())
        self.assertNotIn("data-theme-toggle", anon_html)

        User = get_user_model()
        user = User(username="testuser", role=User.Role.SECRETARY)
        auth_html = self.render_base(user)

        self.assertRegex(
            auth_html,
            r'<button[^>]*type="button"[^>]*data-theme-toggle[^>]*'
            r'aria-label="[^"]+"[^>]*aria-pressed="false"[^>]*>',
        )
        self.assertIn("border-bottom border-secondary", auth_html)

    def test_navbar_active_link_persists_on_subpages(self):
        User = get_user_model()
        user = User(username="testuser", role=User.Role.SECRETARY)

        for path, expected_href in (
            ("/patients/", "/patients/"),
            ("/patients/new/", "/patients/"),
            ("/patients/12/edit/", "/patients/"),
            ("/appointments/", "/appointments/"),
            ("/appointments/new/", "/appointments/"),
        ):
            with self.subTest(path=path):
                request = self.factory.get(path)
                request.user = user
                html = render_to_string("base.html", request=request)
                self.assertIn(
                    f'class="nav-link active"',
                    html,
                )
                label = "Patients" if expected_href == "/patients/" else "Agenda"
                self.assertRegex(
                    html,
                    rf'class="nav-link active"\s+href="{expected_href}">{label}</a>',
                )

        request = self.factory.get("/password/")
        request.user = user
        html = render_to_string("base.html", request=request)
        self.assertRegex(
            html,
            r'class="nav-link active"\s+href="/password/">\s*Mot de passe\s*</a>',
        )

        request = self.factory.get("/dashboard/")
        request.user = user
        html = render_to_string("base.html", request=request)
        self.assertRegex(
            html,
            r'class="nav-link active"\s+href="/dashboard/">Tableau de bord</a>',
        )

        request = self.factory.get("/payments/summary/")
        request.user = user
        html = render_to_string("base.html", request=request)
        self.assertRegex(
            html,
            r'class="nav-link active"\s+href="/payments/summary/">Caisse</a>',
        )

        request = self.factory.get("/patients-other/")
        request.user = user
        html = render_to_string("base.html", request=request)
        self.assertNotIn('class="nav-link active"', html)

        request = self.factory.get("/payments/summary-other/")
        request.user = user
        html = render_to_string("base.html", request=request)
        self.assertNotIn('class="nav-link active"', html)