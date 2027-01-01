from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from appointments.models import Appointment
from audit.models import AuditLog
from care.models import ActType, PerformedAct

from .forms import PHONE_ERROR_MESSAGE, DentistPatientForm, PatientForm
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

    def test_consent_date_in_future_rejected(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        form = PatientForm(
            data={
                "last_name": "Kaci",
                "first_name": "Amine",
                "phone": "0550000001",
                "consent_date": tomorrow.isoformat(),
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("consent_date", form.errors)

    def test_consent_date_today_accepted(self):
        today = timezone.localdate()
        form = PatientForm(
            data={
                "last_name": "Kaci",
                "first_name": "Amine",
                "phone": "0550000001",
                "consent_date": today.isoformat(),
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["consent_date"], today)

    def test_valid_phone_formats_preserved_for_patient_and_dentist_forms(self):
        valid_phones = [
            "0550123456",
            "0661 22 33 44",
            "07.70.11.22.33",
            "05-50-12-34-56",
            "05 50.12-34 56",
            "+213550123456",
            "+213 661-22.33 44",
            "+213 7 70 11 22 33",
        ]
        for form_class in (PatientForm, DentistPatientForm):
            for raw_phone in valid_phones:
                with self.subTest(form=form_class.__name__, phone=raw_phone):
                    form = form_class(
                        data={
                            "last_name": "Kaci",
                            "first_name": "Amine",
                            "phone": raw_phone,
                        }
                    )
                    self.assertTrue(form.is_valid(), form.errors)
                    self.assertEqual(form.cleaned_data["phone"], raw_phone)

    def test_valid_phone_saved_as_entered(self):
        raw_phone = "+213 550.12-34 56"
        form = PatientForm(
            data={
                "last_name": "Kaci",
                "first_name": "Amine",
                "phone": raw_phone,
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        patient = form.save()
        patient.refresh_from_db()
        self.assertEqual(patient.phone, raw_phone)

    def test_invalid_phone_formats_rejected_for_patient_and_dentist_forms(self):
        invalid_phones = [
            "021123456",
            "0211234567",
            "0412345678",
            "0812345678",
            "055012345",
            "05501234567",
            "00213550123456",
            "213550123456",
            "+2130550123456",
            "+21321123456",
            "+21355012345",
            "+2135501234567",
            "+33612345678",
            "+",
            "++213550123456",
            "0550+123456",
            "05501234ab",
            "0550/123456",
            "(05)50123456",
            "0550\t123456",
            "0550\xa0123456",
            "٠٥٥٠١٢٣٤٥٦",
            "055012345٢",
            "055012345²",
        ]
        for form_class in (PatientForm, DentistPatientForm):
            for raw_phone in invalid_phones:
                with self.subTest(form=form_class.__name__, phone=raw_phone):
                    form = form_class(
                        data={
                            "last_name": "Kaci",
                            "first_name": "Amine",
                            "phone": raw_phone,
                        }
                    )
                    self.assertFalse(form.is_valid())
                    self.assertIn("phone", form.errors)
                    self.assertEqual(form.errors["phone"], [PHONE_ERROR_MESSAGE])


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
            reverse("patients:archived"),
            reverse("patients:create"),
            reverse("patients:detail", args=[self.patient.pk]),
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
            reverse("patients:archive", args=[self.patient.pk]),
            reverse("patients:unarchive", args=[self.archived_patient.pk]),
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
        archive_response = self.client.post(
            reverse("patients:archive", args=[self.patient.pk])
        )
        self.assertEqual(archive_response.status_code, 403)
        unarchive_response = self.client.post(
            reverse("patients:unarchive", args=[self.archived_patient.pk])
        )
        self.assertEqual(unarchive_response.status_code, 403)

    def test_user_without_role_gets_403(self):
        self.client.force_login(self.plain_user)
        for url in self._urls():
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 403)
        archive_response = self.client.post(
            reverse("patients:archive", args=[self.patient.pk])
        )
        self.assertEqual(archive_response.status_code, 403)
        unarchive_response = self.client.post(
            reverse("patients:unarchive", args=[self.archived_patient.pk])
        )
        self.assertEqual(unarchive_response.status_code, 403)

    def test_post_without_csrf_is_refused(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.dentist)
        response = csrf_client.post(
            reverse("patients:create"),
            {"last_name": "Test", "first_name": "Csrf", "phone": "0550888777"},
        )
        self.assertEqual(response.status_code, 403)
        archive_response = csrf_client.post(
            reverse("patients:archive", args=[self.patient.pk])
        )
        self.assertEqual(archive_response.status_code, 403)
        self.patient.refresh_from_db()
        self.assertFalse(self.patient.is_archived)
        unarchive_response = csrf_client.post(
            reverse("patients:unarchive", args=[self.archived_patient.pk])
        )
        self.assertEqual(unarchive_response.status_code, 403)
        self.archived_patient.refresh_from_db()
        self.assertTrue(self.archived_patient.is_archived)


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

    def test_search_strips_null_bytes_without_500(self):
        self.client.force_login(self.secretary)

        only_nul = self.client.get(reverse("patients:list"), {"q": "\x00"})
        self.assertEqual(only_nul.status_code, 200)
        self.assertContains(only_nul, "Benali")
        self.assertContains(only_nul, "Mansouri")

        embedded_nul = self.client.get(reverse("patients:list"), {"q": "Be\x00nali"})
        self.assertEqual(embedded_nul.status_code, 200)
        self.assertContains(embedded_nul, "Benali")
        self.assertNotContains(embedded_nul, "Mansouri")

    def test_list_does_not_expose_medical_fields(self):
        self.client.force_login(self.dentist)
        response = self.client.get(reverse("patients:list"))
        self.assertNotContains(response, "Pénicilline")
        self.assertNotContains(response, "Asthme")

    def test_list_links_to_patient_detail(self):
        self.client.force_login(self.secretary)
        response = self.client.get(reverse("patients:list"))
        detail_url = reverse("patients:detail", args=[self.patient.pk])
        self.assertContains(response, f'href="{detail_url}"')

    def test_navbar_patients_link_active_on_list_and_subpages(self):
        self.client.force_login(self.secretary)
        for url in (
            reverse("patients:list"),
            reverse("patients:archived"),
            reverse("patients:create"),
            reverse("patients:detail", args=[self.patient.pk]),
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
        created = Patient.objects.get(last_name="Haddad", first_name="Sofiane")
        self.assertRedirects(response, reverse("patients:detail", args=[created.pk]))
        self.assertContains(response, "a été créé.")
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
        created = Patient.objects.get(last_name="Saidi", first_name="Lina")
        self.assertRedirects(response, reverse("patients:detail", args=[created.pk]))
        self.assertContains(response, "a été créé.")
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
        self.assertRedirects(
            response, reverse("patients:detail", args=[self.patient.pk])
        )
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
        self.assertRedirects(
            response, reverse("patients:detail", args=[self.patient.pk])
        )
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

    def test_base_template_loads_prevent_double_submit_script(self):
        self.client.force_login(self.secretary)
        response = self.client.get(reverse("patients:create"))
        self.assertContains(response, "/static/js/prevent-double-submit.js")


class PatientDetailViewTests(PatientViewsBaseTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.named_dentist = User.objects.create_user(
            username="dr_khelifi",
            password=TEST_PASSWORD,
            role=User.Role.DENTIST,
            first_name="Amel",
            last_name="Khelifi",
        )
        cls.patient.birth_date = date(1992, 5, 14)
        cls.patient.consent_date = date(2026, 12, 1)
        cls.patient.save(update_fields=["birth_date", "consent_date"])

        cls.act_type_scaling = ActType.objects.create(
            label="Détartrage",
            default_price=Decimal("4000.00"),
        )
        cls.act_type_extraction = ActType.objects.create(
            label="Extraction",
            default_price=Decimal("5000.00"),
        )
        cls.secret_note = "NOTE_CLINIQUE_CONFIDENTIELLE_XYZ"
        cls.cancelled_note = "NOTE_ACTE_ANNULE_ABC"
        cls.active_act = PerformedAct.objects.create(
            patient=cls.patient,
            dentist=cls.named_dentist,
            act_type=cls.act_type_scaling,
            date=date(2026, 12, 20),
            tooth="16",
            price=Decimal("4500.00"),
            clinical_note=cls.secret_note,
        )
        cls.cancelled_act = PerformedAct.objects.create(
            patient=cls.patient,
            dentist=cls.dentist,
            act_type=cls.act_type_extraction,
            date=date(2026, 12, 10),
            tooth="24",
            price=Decimal("5000.00"),
            clinical_note=cls.cancelled_note,
            cancelled_at=timezone.now(),
            cancelled_by=cls.named_dentist,
            cancel_reason="Erreur de saisie",
        )

    def test_detail_displays_identity_consent_allergies_history_and_actions(self):
        detail_url = reverse("patients:detail", args=[self.patient.pk])
        edit_url = reverse("patients:edit", args=[self.patient.pk])
        archive_url = reverse("patients:archive", args=[self.patient.pk])

        for user in (self.dentist, self.secretary):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get(detail_url)
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "base.html")
                self.assertTemplateUsed(response, "patients/patient_detail.html")
                self.assertTemplateUsed(response, "care/_patient_acts.html")
                self.assertContains(response, "Benali")
                self.assertContains(response, "Yasmine")
                self.assertContains(response, "0550123456")
                self.assertContains(response, "14/05/1992")
                self.assertContains(response, "01/12/2026")
                self.assertContains(response, "Recueilli")
                self.assertContains(response, "alert alert-danger")
                self.assertContains(response, "Pénicilline")
                self.assertContains(response, "Asthme")
                self.assertContains(response, f'href="{edit_url}"')
                self.assertContains(response, f'action="{archive_url}"')
                self.assertNotContains(response, "Supprimer")

    def test_detail_empty_allergies_consent_history_and_acts(self):
        self.client.force_login(self.dentist)
        response = self.client.get(
            reverse("patients:detail", args=[self.other_patient.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Aucune allergie renseignée.")
        self.assertContains(response, "Non renseigné")
        self.assertContains(response, "Aucun antécédent renseigné.")
        self.assertContains(response, "Aucun acte enregistré.")
        self.assertNotContains(response, "alert alert-danger")

    def test_dentist_sees_acts_and_clinical_notes_in_context_and_html(self):
        self.client.force_login(self.dentist)
        response = self.client.get(reverse("patients:detail", args=[self.patient.pk]))
        self.assertTrue(response.context["show_clinical_notes"])
        acts = response.context["acts"]
        self.assertEqual(len(acts), 2)
        self.assertEqual(acts[0]["id"], self.active_act.id)
        self.assertEqual(acts[0]["clinical_note"], self.secret_note)
        self.assertEqual(acts[1]["id"], self.cancelled_act.id)
        self.assertEqual(acts[1]["dentist_name"], self.dentist.username)

        self.assertContains(response, "20/12/2026")
        self.assertContains(response, "Détartrage")
        self.assertContains(response, "16")
        self.assertContains(response, "Amel Khelifi")
        self.assertContains(response, "4500")
        self.assertContains(response, "Réalisé")
        self.assertContains(response, "10/12/2026")
        self.assertContains(response, "Extraction")
        self.assertContains(response, "24")
        self.assertContains(response, "dr_patients")
        self.assertContains(response, "Annulé")
        self.assertContains(response, "Note clinique")
        self.assertContains(response, self.secret_note)
        self.assertContains(response, self.cancelled_note)

    def test_secretary_cannot_see_clinical_note_in_sql_context_or_html(self):
        self.client.force_login(self.secretary)
        url = reverse("patients:detail", args=[self.patient.pk])
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["show_clinical_notes"])

        # Aucune requête SQL de la secrétaire ne doit lire la colonne clinical_note
        for query in queries:
            self.assertNotIn("clinical_note", query["sql"].lower())

        # Aucun acte du contexte ne doit contenir la clé ni la valeur de la note
        acts = response.context["acts"]
        self.assertEqual(len(acts), 2)
        for act in acts:
            self.assertNotIn("clinical_note", act)
        serialized_acts = repr(acts)
        self.assertNotIn(self.secret_note, serialized_acts)
        self.assertNotIn(self.cancelled_note, serialized_acts)

        # HTML : colonnes visibles sans la note ni son en-tête
        self.assertContains(response, "Détartrage")
        self.assertContains(response, "Amel Khelifi")
        self.assertContains(response, "Réalisé")
        self.assertContains(response, "Annulé")
        self.assertNotContains(response, "Note clinique")
        self.assertNotContains(response, self.secret_note)
        self.assertNotContains(response, self.cancelled_note)

    def test_detail_archived_patient_returns_404(self):
        self.client.force_login(self.dentist)
        response = self.client.get(
            reverse("patients:detail", args=[self.archived_patient.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_detail_preserves_line_breaks_and_escapes_html(self):
        self.patient.allergies = "Pénicilline\nLatex <script>alert(1)</script>"
        self.patient.medical_history = "Asthme\nDiabète <b>type 2</b>"
        self.patient.save(update_fields=["allergies", "medical_history"])
        self.active_act.clinical_note = "Ligne 1\nLigne 2 <img src=x>"
        self.active_act.save(update_fields=["clinical_note"])

        self.client.force_login(self.dentist)
        response = self.client.get(reverse("patients:detail", args=[self.patient.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Pénicilline<br>Latex &lt;script&gt;alert(1)&lt;/script&gt;",
        )
        self.assertContains(
            response,
            "Asthme<br>Diabète &lt;b&gt;type 2&lt;/b&gt;",
        )
        self.assertContains(
            response,
            "Ligne 1<br>Ligne 2 &lt;img src=x&gt;",
        )
        self.assertNotContains(response, "<script>alert(1)</script>")


class PatientArchiveViewTests(PatientViewsBaseTestCase):
    def test_get_archive_is_refused(self):
        url = reverse("patients:archive", args=[self.patient.pk])
        for user in (self.dentist, self.secretary):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 405)
                self.patient.refresh_from_db()
                self.assertFalse(self.patient.is_archived)

    def test_dentist_archives_patient_via_post_without_deleting(self):
        self.client.force_login(self.dentist)
        url = reverse("patients:archive", args=[self.patient.pk])
        response = self.client.post(url, follow=True)
        self.assertRedirects(response, reverse("patients:list"))
        self.assertContains(response, "a été archivé.")

        self.patient.refresh_from_db()
        self.assertTrue(self.patient.is_archived)
        self.assertNotContains(response, "0550123456")

        search_response = self.client.get(reverse("patients:list"), {"q": "Benali"})
        self.assertNotContains(search_response, "0550123456")

    def test_secretary_archives_patient_via_post(self):
        self.client.force_login(self.secretary)
        url = reverse("patients:archive", args=[self.other_patient.pk])
        response = self.client.post(url, follow=True)
        self.assertRedirects(response, reverse("patients:list"))
        self.assertContains(response, "a été archivé.")

        self.other_patient.refresh_from_db()
        self.assertTrue(self.other_patient.is_archived)

    def test_archive_already_archived_patient_returns_404(self):
        self.client.force_login(self.dentist)
        url = reverse("patients:archive", args=[self.archived_patient.pk])
        response = self.client.post(url)
        self.assertEqual(response.status_code, 404)


class PatientUnarchiveViewTests(PatientViewsBaseTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.archived_allergy = "ALLERGIE_ARCHIVEE_SECRET_111"
        cls.archived_history = "ANTECEDENT_ARCHIVE_SECRET_222"
        cls.archived_note = "NOTE_CLINIQUE_ARCHIVEE_SECRET_333"
        cls.archived_patient.birth_date = date(1988, 3, 21)
        cls.archived_patient.consent_date = date(2026, 11, 15)
        cls.archived_patient.allergies = cls.archived_allergy
        cls.archived_patient.medical_history = cls.archived_history
        cls.archived_patient.save(
            update_fields=[
                "birth_date",
                "consent_date",
                "allergies",
                "medical_history",
            ]
        )
        cls.act_type = ActType.objects.create(
            label="Consultation archivée",
            default_price=Decimal("2000.00"),
        )
        PerformedAct.objects.create(
            patient=cls.archived_patient,
            dentist=cls.dentist,
            act_type=cls.act_type,
            date=date(2026, 11, 20),
            price=Decimal("2000.00"),
            clinical_note=cls.archived_note,
        )

    def test_active_list_links_to_archived_list(self):
        archived_url = reverse("patients:archived")
        for user in (self.dentist, self.secretary):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get(reverse("patients:list"))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'href="{archived_url}"')
                self.assertContains(response, "Patients archivés")

    def test_archived_list_displays_only_identity_without_medical_data_or_detail_link(
        self,
    ):
        archived_url = reverse("patients:archived")
        detail_url = reverse("patients:detail", args=[self.archived_patient.pk])
        unarchive_url = reverse("patients:unarchive", args=[self.archived_patient.pk])

        for user in (self.dentist, self.secretary):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                with CaptureQueriesContext(connection) as queries:
                    response = self.client.get(archived_url)

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "base.html")
                self.assertTemplateUsed(
                    response, "patients/patient_archived_list.html"
                )
                self.assertContains(response, self.archived_patient.last_name)
                self.assertContains(response, self.archived_patient.first_name)
                self.assertContains(response, self.archived_patient.phone)
                self.assertNotContains(response, self.patient.last_name)
                self.assertNotContains(response, self.other_patient.last_name)
                self.assertNotContains(response, f'href="{detail_url}"')
                self.assertContains(response, f'action="{unarchive_url}"')
                self.assertContains(response, "Désarchiver")
                self.assertContains(response, "Confirmer le désarchivage")

                sql_text = " ".join(q["sql"] for q in queries).lower()
                for col in (
                    "allergies",
                    "medical_history",
                    "birth_date",
                    "consent_date",
                    "clinical_note",
                ):
                    self.assertNotIn(col, sql_text)

                body = response.content.decode("utf-8")
                for secret in (
                    self.archived_allergy,
                    self.archived_history,
                    self.archived_note,
                    "21/03/1988",
                    "15/11/2026",
                ):
                    self.assertNotIn(secret, body)

    def test_archived_list_empty_state(self):
        Patient.objects.filter(is_archived=True).update(is_archived=False)
        self.client.force_login(self.secretary)
        response = self.client.get(reverse("patients:archived"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Aucun patient archivé.")

    def test_get_unarchive_is_refused(self):
        url = reverse("patients:unarchive", args=[self.archived_patient.pk])
        for user in (self.dentist, self.secretary):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get(url)
                self.assertEqual(response.status_code, 405)
                self.archived_patient.refresh_from_db()
                self.assertTrue(self.archived_patient.is_archived)
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_unarchive_nonexistent_or_active_patient_returns_404(self):
        self.client.force_login(self.dentist)
        resp_missing = self.client.post(reverse("patients:unarchive", args=[999999]))
        self.assertEqual(resp_missing.status_code, 404)

        resp_active = self.client.post(
            reverse("patients:unarchive", args=[self.patient.pk])
        )
        self.assertEqual(resp_active.status_code, 404)
        self.patient.refresh_from_db()
        self.assertFalse(self.patient.is_archived)
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_dentist_and_secretary_unarchive_patient_logs_and_redirects(self):
        second_archived = Patient.objects.create(
            last_name="ArchiveDeux",
            first_name="Omar",
            phone="0770333444",
            is_archived=True,
        )
        cases = [
            (self.dentist, self.archived_patient),
            (self.secretary, second_archived),
        ]
        for user, target in cases:
            with self.subTest(role=user.role):
                self.client.force_login(user)
                detail_url = reverse("patients:detail", args=[target.pk])
                # Invariant : fiche en 404 tant que le patient est archivé
                self.assertEqual(self.client.get(detail_url).status_code, 404)

                response = self.client.post(
                    reverse("patients:unarchive", args=[target.pk]),
                    follow=True,
                )
                self.assertRedirects(response, detail_url)
                self.assertContains(response, f"Le patient {target} a été désarchivé.")

                target.refresh_from_db()
                self.assertFalse(target.is_archived)

                entry = AuditLog.objects.get(
                    action=AuditLog.Action.PATIENT_UNARCHIVED,
                    object_type=AuditLog.ObjectType.PATIENT,
                    object_id=target.pk,
                )
                self.assertEqual(entry.user, user)

    def test_unarchive_rolls_back_if_audit_log_fails(self):
        self.client.force_login(self.dentist)
        with patch("patients.services.log", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    reverse("patients:unarchive", args=[self.archived_patient.pk])
                )

        self.archived_patient.refresh_from_db()
        self.assertTrue(self.archived_patient.is_archived)
        self.assertEqual(AuditLog.objects.count(), 0)


class PatientDetailAppointmentsTests(PatientViewsBaseTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        now = timezone.now()
        cls.future_first = Appointment.objects.create(
            patient=cls.patient,
            dentist=cls.dentist,
            start=now + timedelta(days=1),
            end=now + timedelta(days=1, minutes=30),
            reason="Contrôle à venir",
            status=Appointment.Status.SCHEDULED,
            created_by=cls.secretary,
        )
        cls.future_second = Appointment.objects.create(
            patient=cls.patient,
            dentist=cls.dentist,
            start=now + timedelta(days=4),
            end=now + timedelta(days=4, minutes=45),
            reason="Soin futur",
            status=Appointment.Status.ARRIVED,
            created_by=cls.secretary,
        )
        cls.future_cancelled = Appointment.objects.create(
            patient=cls.patient,
            dentist=cls.dentist,
            start=now + timedelta(days=2),
            end=now + timedelta(days=2, minutes=30),
            reason="RDV annulé futur",
            status=Appointment.Status.CANCELLED,
            created_by=cls.secretary,
        )
        cls.past_appt = Appointment.objects.create(
            patient=cls.patient,
            dentist=cls.dentist,
            start=now - timedelta(days=2),
            end=now - timedelta(days=2) + timedelta(minutes=30),
            reason="RDV déjà passé",
            status=Appointment.Status.DONE,
            created_by=cls.secretary,
        )
        cls.other_patient_appt = Appointment.objects.create(
            patient=cls.other_patient,
            dentist=cls.dentist,
            start=now + timedelta(days=3),
            end=now + timedelta(days=3, minutes=30),
            reason="RDV autre patient",
            status=Appointment.Status.SCHEDULED,
            created_by=cls.secretary,
        )

    def test_detail_shows_upcoming_appointments_and_new_button(self):
        detail_url = reverse("patients:detail", args=[self.patient.pk])
        new_appt_url = f"{reverse('appointments:create')}?patient={self.patient.pk}"
        edit_first_url = reverse("appointments:edit", args=[self.future_first.pk])

        for user in (self.dentist, self.secretary):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get(detail_url)
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(
                    response, "appointments/_patient_appointments.html"
                )
                self.assertEqual(
                    response.context["upcoming_appointments"],
                    [self.future_first, self.future_second],
                )
                self.assertContains(response, "Prochains rendez-vous")
                self.assertContains(response, f'href="{new_appt_url}"')
                self.assertContains(response, f'href="{edit_first_url}"')
                self.assertContains(response, self.future_first.reason)
                self.assertContains(response, self.future_second.reason)
                self.assertNotContains(response, self.future_cancelled.reason)
                self.assertNotContains(response, self.past_appt.reason)
                self.assertNotContains(response, self.other_patient_appt.reason)

    def test_archive_modal_warns_when_upcoming_appointments_exist(self):
        self.client.force_login(self.secretary)
        response = self.client.get(reverse("patients:detail", args=[self.patient.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "Attention : ce patient a <strong>2</strong> rendez-vous à venir.",
            html=True,
        )

    def test_detail_empty_upcoming_appointments_has_no_archive_warning(self):
        empty_patient = Patient.objects.create(
            last_name="Kaci",
            first_name="Meriem",
            phone="0550777888",
        )
        now = timezone.now()
        Appointment.objects.create(
            patient=empty_patient,
            dentist=self.dentist,
            start=now + timedelta(days=1),
            end=now + timedelta(days=1, minutes=30),
            reason="Annulé uniquement",
            status=Appointment.Status.CANCELLED,
            created_by=self.secretary,
        )
        Appointment.objects.create(
            patient=empty_patient,
            dentist=self.dentist,
            start=now - timedelta(days=1),
            end=now - timedelta(days=1) + timedelta(minutes=30),
            reason="Passé uniquement",
            status=Appointment.Status.DONE,
            created_by=self.secretary,
        )

        self.client.force_login(self.dentist)
        response = self.client.get(
            reverse("patients:detail", args=[empty_patient.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["upcoming_appointments"], [])
        self.assertContains(response, "Aucun rendez-vous à venir.")
        self.assertNotContains(response, "Attention : ce patient a")
        self.assertContains(
            response,
            f'href="{reverse("appointments:create")}?patient={empty_patient.pk}"',
        )
        self.assertContains(response, "Retour à la liste des patients")
        self.assertNotContains(response, "Retour au tableau de bord")

    def test_patient_detail_from_dashboard_link_propagation_and_validation(self):
        patient = Patient.objects.create(
            last_name="Retour",
            first_name="Amine",
            phone="0550777999",
        )
        detail_url = reverse("patients:detail", args=[patient.pk])

        # Valeur exacte "dashboard" : lien retour dashboard et sous-liens propagés
        self.client.force_login(self.dentist)
        resp = self.client.get(f"{detail_url}?from=dashboard")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, f'href="{reverse("dashboard")}"')
        self.assertContains(resp, "Retour au tableau de bord")
        self.assertNotContains(resp, "Retour à la liste des patients")
        self.assertContains(
            resp,
            f'href="{reverse("appointments:create")}?patient={patient.pk}&amp;from=dashboard"',
        )
        self.assertContains(
            resp,
            f'href="{reverse("care:create", args=[patient.pk])}?from=dashboard"',
        )
        self.assertContains(
            resp,
            f'href="{reverse("payments:create", args=[patient.pk])}?from=dashboard"',
        )

        # Valeurs inconnues / URL externe ignorées
        for bad_from in ("DASHBOARD", "dashboard ", "other", "https://evil.example"):
            with self.subTest(bad_from=bad_from):
                bad_resp = self.client.get(f"{detail_url}?from={bad_from}")
                self.assertEqual(bad_resp.status_code, 200)
                self.assertContains(bad_resp, "Retour à la liste des patients")
                self.assertNotContains(bad_resp, "Retour au tableau de bord")
                self.assertNotContains(bad_resp, "from=dashboard")
