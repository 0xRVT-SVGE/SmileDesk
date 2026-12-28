from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .forms import DentistPatientForm, PatientForm
from .models import Patient

TEST_PASSWORD = "test-password-123!"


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


class PatientFormTests(TestCase):
    def test_secretary_form_excludes_medical_fields(self):
        form = PatientForm()
        self.assertNotIn("allergies", form.fields)
        self.assertNotIn("medical_history", form.fields)
        for field in ("last_name", "first_name", "phone", "birth_date", "consent_date"):
            self.assertIn(field, form.fields)

    def test_dentist_form_includes_medical_fields(self):
        form = DentistPatientForm()
        for field in (
            "last_name",
            "first_name",
            "phone",
            "birth_date",
            "consent_date",
            "allergies",
            "medical_history",
        ):
            self.assertIn(field, form.fields)

    def test_required_fields_reject_blank_and_whitespace(self):
        form = PatientForm(
            data={"last_name": "   ", "first_name": "", "phone": "  "}
        )
        self.assertFalse(form.is_valid())
        for field in ("last_name", "first_name", "phone"):
            self.assertIn(field, form.errors)

    def test_birth_date_in_future_rejected(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        form = PatientForm(
            data={
                "last_name": "Kaci",
                "first_name": "Amine",
                "phone": "0550000001",
                "birth_date": tomorrow.isoformat(),
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("birth_date", form.errors)

    def test_birth_date_today_and_past_accepted_and_consent_optional(self):
        today = timezone.localdate()
        form = PatientForm(
            data={
                "last_name": "Kaci",
                "first_name": "Amine",
                "phone": "0550000001",
                "birth_date": today.isoformat(),
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["consent_date"])


class PatientViewsBaseTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dentist = User.objects.create_user(
            username="dr_patients",
            password=TEST_PASSWORD,
            role=User.Role.DENTIST,
        )
        cls.secretary = User.objects.create_user(
            username="sec_patients",
            password=TEST_PASSWORD,
            role=User.Role.SECRETARY,
        )
        cls.admin_no_role = User.objects.create_superuser(
            username="admin_patients",
            email="admin_patients@example.test",
            password=TEST_PASSWORD,
        )
        cls.plain_user = User.objects.create_user(
            username="plain_patients",
            password=TEST_PASSWORD,
        )
        cls.patient = Patient.objects.create(
            last_name="Benali",
            first_name="Yasmine",
            phone="0550123456",
            allergies="Pénicilline",
            medical_history="Asthme",
        )
        cls.other_patient = Patient.objects.create(
            last_name="Mansouri",
            first_name="Karim",
            phone="0661987654",
        )
        cls.archived_patient = Patient.objects.create(
            last_name="Archive",
            first_name="Nadia",
            phone="0770111222",
            is_archived=True,
        )


class PatientViewsAuthTests(PatientViewsBaseTestCase):
    def _urls(self):
        return [
            reverse("patients:list"),
            reverse("patients:create"),
            reverse("patients:edit", args=[self.patient.pk]),
        ]

    def test_anonymous_redirected_to_login_on_get(self):
        login_url = reverse("accounts:login")
        for url in self._urls():
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(response, f"{login_url}?next={url}")

    def test_anonymous_redirected_to_login_on_post(self):
        login_url = reverse("accounts:login")
        for url in (
            reverse("patients:create"),
            reverse("patients:edit", args=[self.patient.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.post(url, {})
                self.assertRedirects(response, f"{login_url}?next={url}")

    def test_admin_without_role_gets_403(self):
        self.client.force_login(self.admin_no_role)
        for url in self._urls():
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 403)
        post_response = self.client.post(
            reverse("patients:create"),
            {"last_name": "Test", "first_name": "Admin", "phone": "0550999999"},
        )
        self.assertEqual(post_response.status_code, 403)

    def test_user_without_role_gets_403(self):
        self.client.force_login(self.plain_user)
        for url in self._urls():
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 403)

    def test_post_without_csrf_is_refused(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.dentist)
        response = csrf_client.post(
            reverse("patients:create"),
            {"last_name": "Test", "first_name": "Csrf", "phone": "0550888777"},
        )
        self.assertEqual(response.status_code, 403)


class PatientListViewTests(PatientViewsBaseTestCase):
    def test_list_accessible_for_dentist_and_secretary(self):
        for user in (self.dentist, self.secretary):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get(reverse("patients:list"))
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "base.html")
                self.assertTemplateUsed(response, "patients/patient_list.html")
                self.assertContains(response, "Benali")
                self.assertContains(response, "Mansouri")

    def test_archived_patients_absent_from_list_and_search(self):
        self.client.force_login(self.dentist)
        response = self.client.get(reverse("patients:list"))
        self.assertNotContains(response, "Archive")
        self.assertNotContains(response, "Nadia")

        search_response = self.client.get(reverse("patients:list"), {"q": "Archive"})
        self.assertNotContains(search_response, "0770111222")
        self.assertContains(search_response, "Aucun patient trouvé")

    def test_search_matches_last_name_first_name_and_phone(self):
        self.client.force_login(self.secretary)

        by_last_name = self.client.get(reverse("patients:list"), {"q": "bena"})
        self.assertContains(by_last_name, "Benali")
        self.assertNotContains(by_last_name, "Mansouri")

        by_first_name = self.client.get(reverse("patients:list"), {"q": "karim"})
        self.assertContains(by_first_name, "Mansouri")
        self.assertNotContains(by_first_name, "Benali")

        by_phone = self.client.get(reverse("patients:list"), {"q": "0661"})
        self.assertContains(by_phone, "Mansouri")
        self.assertNotContains(by_phone, "Benali")

    def test_search_matches_multiple_words_across_fields(self):
        self.client.force_login(self.secretary)

        full_name = self.client.get(reverse("patients:list"), {"q": "Benali Yasmine"})
        self.assertContains(full_name, "Benali")
        self.assertNotContains(full_name, "Mansouri")

        reversed_name = self.client.get(
            reverse("patients:list"), {"q": "yasmine benali"}
        )
        self.assertContains(reversed_name, "Benali")
        self.assertNotContains(reversed_name, "Mansouri")

        name_and_phone = self.client.get(reverse("patients:list"), {"q": "Benali 0550"})
        self.assertContains(name_and_phone, "Benali")
        self.assertNotContains(name_and_phone, "Mansouri")

        no_match = self.client.get(reverse("patients:list"), {"q": "Benali Karim"})
        self.assertContains(no_match, "Aucun patient trouvé")
        self.assertNotContains(no_match, "0550123456")
        self.assertNotContains(no_match, "0661987654")

    def test_list_does_not_expose_medical_fields(self):
        self.client.force_login(self.dentist)
        response = self.client.get(reverse("patients:list"))
        self.assertNotContains(response, "Pénicilline")
        self.assertNotContains(response, "Asthme")

    def test_navbar_patients_link_active_on_list_and_subpages(self):
        self.client.force_login(self.secretary)
        for url in (
            reverse("patients:list"),
            reverse("patients:create"),
            reverse("patients:edit", args=[self.patient.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(
                    response,
                    '<a class="nav-link active"\n   href="/patients/">Patients</a>',
                    html=True,
                )
                self.assertNotContains(
                    response,
                    '<a class="nav-link active" href="/appointments/">Agenda</a>',
                    html=True,
                )


class PatientCreateEditViewTests(PatientViewsBaseTestCase):
    def test_dentist_creates_patient_with_medical_fields_and_message(self):
        self.client.force_login(self.dentist)
        get_resp = self.client.get(reverse("patients:create"))
        self.assertContains(get_resp, 'name="allergies"')
        self.assertContains(get_resp, 'name="medical_history"')

        response = self.client.post(
            reverse("patients:create"),
            {
                "last_name": "Haddad",
                "first_name": "Sofiane",
                "phone": "0555112233",
                "birth_date": "1995-04-10",
                "consent_date": "2026-12-20",
                "allergies": "Latex",
                "medical_history": "Diabète",
            },
            follow=True,
        )
        self.assertRedirects(response, reverse("patients:list"))
        self.assertContains(response, "a été créé.")
        created = Patient.objects.get(last_name="Haddad", first_name="Sofiane")
        self.assertEqual(created.allergies, "Latex")
        self.assertEqual(created.medical_history, "Diabète")

    def test_secretary_create_form_hides_and_ignores_medical_fields(self):
        self.client.force_login(self.secretary)
        get_resp = self.client.get(reverse("patients:create"))
        self.assertNotContains(get_resp, 'name="allergies"')
        self.assertNotContains(get_resp, 'name="medical_history"')

        response = self.client.post(
            reverse("patients:create"),
            {
                "last_name": "Saidi",
                "first_name": "Lina",
                "phone": "0555443322",
                "allergies": "Injection interdite",
                "medical_history": "Antécédent interdit",
            },
            follow=True,
        )
        self.assertRedirects(response, reverse("patients:list"))
        self.assertContains(response, "a été créé.")
        created = Patient.objects.get(last_name="Saidi", first_name="Lina")
        self.assertEqual(created.allergies, "")
        self.assertEqual(created.medical_history, "")

    def test_dentist_edits_patient_with_medical_fields_and_message(self):
        self.client.force_login(self.dentist)
        url = reverse("patients:edit", args=[self.patient.pk])
        response = self.client.post(
            url,
            {
                "last_name": "Benali",
                "first_name": "Yasmine",
                "phone": "0550000000",
                "allergies": "Pénicilline, Latex",
                "medical_history": "Asthme léger",
            },
            follow=True,
        )
        self.assertRedirects(response, reverse("patients:list"))
        self.assertContains(response, "a été mis à jour.")
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.phone, "0550000000")
        self.assertEqual(self.patient.allergies, "Pénicilline, Latex")
        self.assertEqual(self.patient.medical_history, "Asthme léger")

    def test_secretary_edit_ignores_posted_medical_fields(self):
        self.client.force_login(self.secretary)
        url = reverse("patients:edit", args=[self.patient.pk])
        get_resp = self.client.get(url)
        self.assertNotContains(get_resp, 'name="allergies"')
        self.assertNotContains(get_resp, 'name="medical_history"')

        response = self.client.post(
            url,
            {
                "last_name": "Benali",
                "first_name": "Yasmine",
                "phone": "0550998877",
                "allergies": "Ecrasement",
                "medical_history": "Ecrasement",
            },
            follow=True,
        )
        self.assertRedirects(response, reverse("patients:list"))
        self.assertContains(response, "a été mis à jour.")
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.phone, "0550998877")
        self.assertEqual(self.patient.allergies, "Pénicilline")
        self.assertEqual(self.patient.medical_history, "Asthme")

    def test_invalid_submission_preserves_input_and_shows_error(self):
        self.client.force_login(self.secretary)
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        response = self.client.post(
            reverse("patients:create"),
            {
                "last_name": "Toumi",
                "first_name": "Ines",
                "phone": "0555001122",
                "birth_date": tomorrow,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, "La date de naissance ne peut pas être dans le futur."
        )
        self.assertContains(response, 'value="Toumi"')
        self.assertContains(response, 'value="Ines"')
        self.assertContains(response, 'value="0555001122"')
        self.assertContains(response, f'value="{tomorrow}"')
        self.assertFalse(Patient.objects.filter(last_name="Toumi").exists())

    def test_invalid_edit_keeps_saved_name_in_title(self):
        self.client.force_login(self.secretary)
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        response = self.client.post(
            reverse("patients:edit", args=[self.patient.pk]),
            {
                "last_name": "NomNonSauve",
                "first_name": "PrenomNonSauve",
                "phone": "0550123456",
                "birth_date": tomorrow,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            '<h1 class="h3 mb-4">Modifier le patient : Benali Yasmine</h1>',
            html=True,
        )
        self.assertNotContains(response, "Modifier le patient : NomNonSauve")
        self.assertContains(response, 'value="NomNonSauve"')
        self.assertContains(response, 'value="PrenomNonSauve"')
        self.patient.refresh_from_db()
        self.assertEqual(self.patient.last_name, "Benali")
        self.assertEqual(self.patient.first_name, "Yasmine")

    def test_edit_archived_patient_returns_404(self):
        self.client.force_login(self.dentist)
        url = reverse("patients:edit", args=[self.archived_patient.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {}).status_code, 404)
