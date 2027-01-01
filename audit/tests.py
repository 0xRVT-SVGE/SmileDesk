from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db.models import ProtectedError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from appointments.models import Appointment
from care.models import ActType, PerformedAct
from patients.models import Patient
from payments.models import Payment

from .admin import AuditLogAdmin
from .models import AuditLog
from .services import log


def _create_user(username, role="", is_staff=False, is_superuser=False):
    if is_superuser:
        return User.objects.create_superuser(
            username=username,
            password="StrongPassword123!",
            role=role,
        )
    return User.objects.create_user(
        username=username,
        password="StrongPassword123!",
        role=role,
        is_staff=is_staff,
    )


def _assert_no_sensitive_data(test_case, entry: AuditLog, forbidden_values: list[str]):
    raw_fields = [
        str(entry.action),
        str(entry.object_type),
        str(entry.object_id),
        str(entry.user.username),
        str(entry),
    ]
    combined = " ".join(raw_fields).lower()
    for value in forbidden_values:
        test_case.assertNotIn(value.lower(), combined)


class AuditLogModelAndServiceTests(TestCase):
    def setUp(self):
        self.dentist = _create_user("dr_audit", role=User.Role.DENTIST)
        self.patient = Patient.objects.create(
            last_name="Benali",
            first_name="Karim",
            phone="0550001122",
            allergies="AllergieSensibleXYZ",
            medical_history="AntecedentSensibleXYZ",
        )
        self.act_type = ActType.objects.create(
            label="Consultation",
            default_price=Decimal("1500.00"),
        )

    def test_model_has_only_expected_fields(self):
        field_names = {field.name for field in AuditLog._meta.fields}
        self.assertEqual(
            field_names,
            {"id", "user", "action", "object_type", "object_id", "created_at"},
        )

    def test_log_creates_entry_and_protects_user(self):
        entry = log(self.dentist, AuditLog.Action.PATIENT_CREATED, self.patient)
        self.assertEqual(entry.user, self.dentist)
        self.assertEqual(entry.action, AuditLog.Action.PATIENT_CREATED)
        self.assertEqual(entry.object_type, AuditLog.ObjectType.PATIENT)
        self.assertEqual(entry.object_id, self.patient.pk)
        self.assertIsNotNone(entry.created_at)

        with self.assertRaises(ProtectedError):
            self.dentist.delete()

    def test_log_rejects_invalid_action(self):
        with self.assertRaises(ValidationError):
            log(self.dentist, "INVALID_ACTION", self.patient)
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_log_rejects_unsaved_object(self):
        unsaved = Patient(last_name="Temp", first_name="User", phone="0550000000")
        with self.assertRaises(ValueError):
            log(self.dentist, AuditLog.Action.PATIENT_CREATED, unsaved)
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_log_rejects_unaudited_model(self):
        with self.assertRaises(ValueError):
            log(self.dentist, AuditLog.Action.PATIENT_CREATED, self.act_type)
        with self.assertRaises(ValueError):
            log(self.dentist, AuditLog.Action.PATIENT_CREATED, self.dentist)
        self.assertEqual(AuditLog.objects.count(), 0)


class AuditIntegrationTests(TestCase):
    def setUp(self):
        self.dentist = _create_user("dr_main", role=User.Role.DENTIST)
        self.secretary = _create_user("sec_main", role=User.Role.SECRETARY)
        self.act_type = ActType.objects.create(
            label="Détartrage",
            default_price=Decimal("3000.00"),
        )
        self.tz = timezone.get_current_timezone()

    def _future_local_str(self, days=2, hour=10, minute=0):
        target_day = timezone.localdate() + timedelta(days=days)
        dt = timezone.make_aware(
            datetime.combine(target_day, time(hour=hour, minute=minute)),
            self.tz,
        )
        return dt.strftime("%Y-%m-%dT%H:%M")

    def test_patient_lifecycle_logs_without_medical_data(self):
        self.client.force_login(self.dentist)
        secret_allergy = "PenicillineSecret99"
        secret_history = "DiabeteSecret99"

        response = self.client.post(
            reverse("patients:create"),
            {
                "last_name": "Khelifi",
                "first_name": "Amine",
                "phone": "0550112233",
                "allergies": secret_allergy,
                "medical_history": secret_history,
            },
        )
        self.assertEqual(response.status_code, 302)
        patient = Patient.objects.get(phone="0550112233")

        created_log = AuditLog.objects.get()
        self.assertEqual(created_log.user, self.dentist)
        self.assertEqual(created_log.action, AuditLog.Action.PATIENT_CREATED)
        self.assertEqual(created_log.object_type, AuditLog.ObjectType.PATIENT)
        self.assertEqual(created_log.object_id, patient.pk)
        _assert_no_sensitive_data(self, created_log, [secret_allergy, secret_history])

        self.client.force_login(self.secretary)
        response = self.client.post(
            reverse("patients:edit", args=[patient.pk]),
            {
                "last_name": "Khelifi",
                "first_name": "Amine",
                "phone": "0550998877",
            },
        )
        self.assertEqual(response.status_code, 302)
        updated_log = AuditLog.objects.filter(
            action=AuditLog.Action.PATIENT_UPDATED
        ).get()
        self.assertEqual(updated_log.user, self.secretary)
        self.assertEqual(updated_log.object_type, AuditLog.ObjectType.PATIENT)
        self.assertEqual(updated_log.object_id, patient.pk)

        response = self.client.post(reverse("patients:archive", args=[patient.pk]))
        self.assertEqual(response.status_code, 302)
        archived_log = AuditLog.objects.filter(
            action=AuditLog.Action.PATIENT_ARCHIVED
        ).get()
        self.assertEqual(archived_log.user, self.secretary)
        self.assertEqual(archived_log.object_type, AuditLog.ObjectType.PATIENT)
        self.assertEqual(archived_log.object_id, patient.pk)

        self.client.force_login(self.dentist)
        response = self.client.post(reverse("patients:unarchive", args=[patient.pk]))
        self.assertEqual(response.status_code, 302)
        unarchived_log = AuditLog.objects.filter(
            action=AuditLog.Action.PATIENT_UNARCHIVED
        ).get()
        self.assertEqual(unarchived_log.user, self.dentist)
        self.assertEqual(unarchived_log.object_type, AuditLog.ObjectType.PATIENT)
        self.assertEqual(unarchived_log.object_id, patient.pk)
        _assert_no_sensitive_data(
            self, unarchived_log, [secret_allergy, secret_history]
        )

    def test_act_lifecycle_logs_without_notes_or_cancel_reason(self):
        patient = Patient.objects.create(
            last_name="Boudiaf",
            first_name="Meriem",
            phone="0550223344",
        )
        secret_note = "NoteCliniqueConfidentielle88"
        chosen_reason = "Erreur de saisie"

        self.client.force_login(self.secretary)
        resp_forbidden = self.client.post(
            reverse("care:create", args=[patient.pk]),
            {
                "act_type": self.act_type.pk,
                "date": timezone.localdate().isoformat(),
            },
        )
        self.assertEqual(resp_forbidden.status_code, 403)
        self.assertEqual(AuditLog.objects.count(), 0)

        self.client.force_login(self.dentist)
        response = self.client.post(
            reverse("care:create", args=[patient.pk]),
            {
                "act_type": self.act_type.pk,
                "date": timezone.localdate().isoformat(),
                "tooth": "16",
                "price": "",
                "clinical_note": secret_note,
            },
        )
        self.assertEqual(response.status_code, 302)
        act = PerformedAct.objects.get(patient=patient)

        created_log = AuditLog.objects.get(action=AuditLog.Action.ACT_CREATED)
        self.assertEqual(created_log.user, self.dentist)
        self.assertEqual(created_log.object_type, AuditLog.ObjectType.PERFORMED_ACT)
        self.assertEqual(created_log.object_id, act.pk)
        _assert_no_sensitive_data(self, created_log, [secret_note])

        response = self.client.post(
            reverse("care:cancel", args=[act.pk]),
            {"reason": chosen_reason},
        )
        self.assertEqual(response.status_code, 302)
        cancelled_log = AuditLog.objects.get(action=AuditLog.Action.ACT_CANCELLED)
        self.assertEqual(cancelled_log.user, self.dentist)
        self.assertEqual(cancelled_log.object_type, AuditLog.ObjectType.PERFORMED_ACT)
        self.assertEqual(cancelled_log.object_id, act.pk)
        _assert_no_sensitive_data(self, cancelled_log, [secret_note, chosen_reason])

        # Double annulation : aucune entrée supplémentaire
        self.client.post(
            reverse("care:cancel", args=[act.pk]),
            {"reason": "Doublon"},
        )
        self.assertEqual(
            AuditLog.objects.filter(action=AuditLog.Action.ACT_CANCELLED).count(),
            1,
        )

    def test_payment_lifecycle_logs_without_cancel_reason(self):
        patient = Patient.objects.create(
            last_name="Saadi",
            first_name="Lina",
            phone="0550334455",
        )
        chosen_reason = "Erreur de saisie"

        self.client.force_login(self.secretary)
        response = self.client.post(
            reverse("payments:create", args=[patient.pk]),
            {"amount": "2500.00", "method": Payment.Method.CASH},
        )
        self.assertEqual(response.status_code, 302)
        payment = Payment.objects.get(patient=patient)

        created_log = AuditLog.objects.get(action=AuditLog.Action.PAYMENT_CREATED)
        self.assertEqual(created_log.user, self.secretary)
        self.assertEqual(created_log.object_type, AuditLog.ObjectType.PAYMENT)
        self.assertEqual(created_log.object_id, payment.pk)

        # La secrétaire ne peut pas annuler : aucun log créé
        resp_forbidden = self.client.post(
            reverse("payments:cancel", args=[payment.pk]),
            {"reason": chosen_reason},
        )
        self.assertEqual(resp_forbidden.status_code, 403)
        self.assertEqual(
            AuditLog.objects.filter(action=AuditLog.Action.PAYMENT_CANCELLED).count(),
            0,
        )

        self.client.force_login(self.dentist)
        response = self.client.post(
            reverse("payments:cancel", args=[payment.pk]),
            {"reason": chosen_reason},
        )
        self.assertEqual(response.status_code, 302)
        cancelled_log = AuditLog.objects.get(action=AuditLog.Action.PAYMENT_CANCELLED)
        self.assertEqual(cancelled_log.user, self.dentist)
        self.assertEqual(cancelled_log.object_type, AuditLog.ObjectType.PAYMENT)
        self.assertEqual(cancelled_log.object_id, payment.pk)
        _assert_no_sensitive_data(self, cancelled_log, [chosen_reason])

        # Double annulation : aucune entrée supplémentaire
        self.client.post(
            reverse("payments:cancel", args=[payment.pk]),
            {"reason": "Doublon"},
        )
        self.assertEqual(
            AuditLog.objects.filter(action=AuditLog.Action.PAYMENT_CANCELLED).count(),
            1,
        )

    def test_appointment_lifecycle_logs_without_reason(self):
        patient = Patient.objects.create(
            last_name="Cherif",
            first_name="Youssef",
            phone="0550445566",
        )
        secret_reason = "MotifRdvConfidentiel66"
        start_str = self._future_local_str(days=2, hour=10, minute=0)

        self.client.force_login(self.secretary)
        response = self.client.post(
            reverse("appointments:create"),
            {
                "patient": patient.pk,
                "dentist": self.dentist.pk,
                "start": start_str,
                "duration": 30,
                "reason": secret_reason,
            },
        )
        self.assertEqual(response.status_code, 302)
        appointment = Appointment.objects.get(patient=patient)

        created_log = AuditLog.objects.get(action=AuditLog.Action.APPOINTMENT_CREATED)
        self.assertEqual(created_log.user, self.secretary)
        self.assertEqual(created_log.object_type, AuditLog.ObjectType.APPOINTMENT)
        self.assertEqual(created_log.object_id, appointment.pk)
        _assert_no_sensitive_data(self, created_log, [secret_reason])

        # Chevauchement à la création : aucune entrée supplémentaire
        self.client.post(
            reverse("appointments:create"),
            {
                "patient": patient.pk,
                "dentist": self.dentist.pk,
                "start": start_str,
                "duration": 30,
                "reason": "Doublon",
            },
        )
        self.assertEqual(
            AuditLog.objects.filter(action=AuditLog.Action.APPOINTMENT_CREATED).count(),
            1,
        )

        # Modification
        self.client.force_login(self.dentist)
        updated_start_str = self._future_local_str(days=2, hour=11, minute=0)
        response = self.client.post(
            reverse("appointments:edit", args=[appointment.pk]),
            {
                "patient": patient.pk,
                "dentist": self.dentist.pk,
                "start": updated_start_str,
                "duration": 45,
                "reason": secret_reason,
            },
        )
        self.assertEqual(response.status_code, 302)
        updated_log = AuditLog.objects.get(action=AuditLog.Action.APPOINTMENT_UPDATED)
        self.assertEqual(updated_log.user, self.dentist)
        self.assertEqual(updated_log.object_type, AuditLog.ObjectType.APPOINTMENT)
        self.assertEqual(updated_log.object_id, appointment.pk)
        _assert_no_sensitive_data(self, updated_log, [secret_reason])

        # Statut inchangé : aucun log
        self.client.post(
            reverse("appointments:status", args=[appointment.pk]),
            {"status": Appointment.Status.SCHEDULED},
        )
        self.assertEqual(
            AuditLog.objects.filter(
                action=AuditLog.Action.APPOINTMENT_STATUS_CHANGED
            ).count(),
            0,
        )

        # Changement de statut
        response = self.client.post(
            reverse("appointments:status", args=[appointment.pk]),
            {"status": Appointment.Status.CANCELLED},
        )
        self.assertEqual(response.status_code, 302)
        status_log = AuditLog.objects.get(
            action=AuditLog.Action.APPOINTMENT_STATUS_CHANGED
        )
        self.assertEqual(status_log.user, self.dentist)
        self.assertEqual(status_log.object_type, AuditLog.ObjectType.APPOINTMENT)
        self.assertEqual(status_log.object_id, appointment.pk)

        # Créer un autre RDV sur le créneau annulé puis tenter une réactivation : aucun log
        self.client.post(
            reverse("appointments:create"),
            {
                "patient": patient.pk,
                "dentist": self.dentist.pk,
                "start": updated_start_str,
                "duration": 45,
                "reason": "Occupant",
            },
        )
        self.client.post(
            reverse("appointments:status", args=[appointment.pk]),
            {"status": Appointment.Status.SCHEDULED},
        )
        self.assertEqual(
            AuditLog.objects.filter(
                action=AuditLog.Action.APPOINTMENT_STATUS_CHANGED
            ).count(),
            1,
        )

    def test_invalid_patient_form_creates_no_log(self):
        self.client.force_login(self.secretary)
        response = self.client.post(
            reverse("patients:create"),
            {"last_name": "", "first_name": "Invalide", "phone": ""},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(AuditLog.objects.count(), 0)


class AuditLogAdminTests(TestCase):
    def setUp(self):
        self.superuser = _create_user(
            "admin_audit", is_staff=True, is_superuser=True
        )
        self.dentist = _create_user("dr_admin_test", role=User.Role.DENTIST)
        self.patient = Patient.objects.create(
            last_name="Touati",
            first_name="Riad",
            phone="0550556677",
        )
        self.entry = log(self.dentist, AuditLog.Action.PATIENT_CREATED, self.patient)
        self.model_admin = AuditLogAdmin(AuditLog, admin.site)
        self.factory = RequestFactory()

    def test_admin_permissions_are_read_only_even_for_superuser(self):
        request = self.factory.get("/admin/audit/auditlog/")
        request.user = self.superuser

        self.assertIsNone(self.model_admin.actions)
        self.assertFalse(self.model_admin.has_add_permission(request))
        self.assertFalse(self.model_admin.has_change_permission(request))
        self.assertFalse(self.model_admin.has_change_permission(request, self.entry))
        self.assertFalse(self.model_admin.has_delete_permission(request))
        self.assertFalse(self.model_admin.has_delete_permission(request, self.entry))

    def test_admin_http_endpoints_enforce_read_only(self):
        self.client.force_login(self.superuser)

        changelist_url = reverse("admin:audit_auditlog_changelist")
        add_url = reverse("admin:audit_auditlog_add")
        change_url = reverse("admin:audit_auditlog_change", args=[self.entry.pk])
        delete_url = reverse("admin:audit_auditlog_delete", args=[self.entry.pk])

        self.assertEqual(self.client.get(changelist_url).status_code, 200)
        detail_response = self.client.get(change_url)
        self.assertEqual(detail_response.status_code, 200)
        self.assertNotContains(detail_response, 'name="_save"')
        self.assertNotContains(detail_response, "deletelink")

        self.assertEqual(self.client.get(add_url).status_code, 403)
        self.assertEqual(
            self.client.post(
                add_url,
                {
                    "user": self.dentist.pk,
                    "action": AuditLog.Action.PATIENT_CREATED,
                    "object_type": AuditLog.ObjectType.PATIENT,
                    "object_id": self.patient.pk,
                },
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                change_url,
                {
                    "user": self.dentist.pk,
                    "action": AuditLog.Action.PATIENT_ARCHIVED,
                    "object_type": AuditLog.ObjectType.PATIENT,
                    "object_id": self.patient.pk,
                },
            ).status_code,
            403,
        )
        self.assertEqual(self.client.get(delete_url).status_code, 403)
        self.assertEqual(self.client.post(delete_url, {"post": "yes"}).status_code, 403)

        self.assertEqual(AuditLog.objects.count(), 1)
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.action, AuditLog.Action.PATIENT_CREATED)


class AppointmentWorkflowAuditTests(TestCase):
    def setUp(self):
        self.dentist = User.objects.create_user(
            username="dr_audit_wf",
            password="test-password-123!",
            role=User.Role.DENTIST,
            first_name="Nadia",
            last_name="Amrani",
        )
        self.secretary = User.objects.create_user(
            username="sec_audit_wf",
            password="test-password-123!",
            role=User.Role.SECRETARY,
            first_name="Salma",
            last_name="Bensaid",
        )
        self.patient = Patient.objects.create(
            last_name="Boudiaf",
            first_name="Karim",
            phone="0550112233",
        )
        start = timezone.now() + timedelta(hours=1)
        self.appointment = Appointment.objects.create(
            patient=self.patient,
            dentist=self.dentist,
            start=start,
            end=start + timedelta(minutes=30),
            reason="Soin audit",
            status=Appointment.Status.SCHEDULED,
            created_by=self.secretary,
        )

    def test_workflow_transitions_logged_and_refusals_not_logged(self):
        url = reverse("appointments:transition", args=[self.appointment.pk])

        # Transition invalide -> aucun log
        self.client.force_login(self.secretary)
        self.client.post(url, {"status": Appointment.Status.DONE})
        self.assertEqual(
            AuditLog.objects.filter(
                action=AuditLog.Action.APPOINTMENT_STATUS_CHANGED
            ).count(),
            0,
        )

        # Flux complet : S -> ARRIVED -> IN_TREATMENT -> ARRIVED -> IN_TREATMENT (D) -> AWAITING_PAYMENT (D) -> DONE (S)
        steps = [
            (self.secretary, Appointment.Status.ARRIVED),
            (self.secretary, Appointment.Status.IN_TREATMENT),
            (self.secretary, Appointment.Status.ARRIVED),
            (self.dentist, Appointment.Status.IN_TREATMENT),
            (self.dentist, Appointment.Status.AWAITING_PAYMENT),
            (self.secretary, Appointment.Status.DONE),
        ]
        for expected_count, (actor, target_status) in enumerate(steps, start=1):
            with self.subTest(actor=actor.username, status=target_status):
                self.client.force_login(actor)
                response = self.client.post(url, {"status": target_status})
                self.assertEqual(response.status_code, 302)
                logs = AuditLog.objects.filter(
                    action=AuditLog.Action.APPOINTMENT_STATUS_CHANGED,
                    object_type=AuditLog.ObjectType.APPOINTMENT,
                    object_id=self.appointment.pk,
                ).order_by("-id")
                self.assertEqual(logs.count(), expected_count)
                self.assertEqual(logs.first().user, actor)

        # Transition refusée (403) -> aucun nouveau log
        self.client.force_login(self.dentist)
        forbidden = self.client.post(url, {"status": Appointment.Status.DONE})
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(
            AuditLog.objects.filter(
                action=AuditLog.Action.APPOINTMENT_STATUS_CHANGED
            ).count(),
            len(steps),
        )
