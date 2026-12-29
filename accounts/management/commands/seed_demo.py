from __future__ import annotations

import getpass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from appointments.models import Appointment
from care.models import ActType, PerformedAct
from care.services import cancel_performed_act, create_performed_act
from patients.models import Patient
from patients.services import archive_patient
from payments.models import Payment
from payments.services import cancel_payment, create_payment

ACCOUNTS_SPEC = (
    {
        "username": "dr_amrani",
        "first_name": "Karim",
        "last_name": "Amrani",
        "email": "k.amrani@smiledesk.local",
        "role": User.Role.DENTIST,
        "is_staff": False,
        "is_superuser": False,
        "prompt_label": "dr_amrani (dentiste)",
    },
    {
        "username": "dr_benali",
        "first_name": "Yasmine",
        "last_name": "Benali",
        "email": "y.benali@smiledesk.local",
        "role": User.Role.DENTIST,
        "is_staff": False,
        "is_superuser": False,
        "prompt_label": "dr_benali (dentiste)",
    },
    {
        "username": "sec_nadia",
        "first_name": "Nadia",
        "last_name": "Mansouri",
        "email": "n.mansouri@smiledesk.local",
        "role": User.Role.SECRETARY,
        "is_staff": False,
        "is_superuser": False,
        "prompt_label": "sec_nadia (secrétaire)",
    },
    {
        "username": "admin_demo",
        "first_name": "Admin",
        "last_name": "Démo",
        "email": "admin@smiledesk.local",
        "role": "",
        "is_staff": True,
        "is_superuser": True,
        "prompt_label": "admin_demo (admin technique)",
    },
)

ACT_TYPES_SPEC = (
    ("Consultation", Decimal("1500.00"), True),
    ("Détartrage", Decimal("3000.00"), True),
    ("Soin carie composite", Decimal("4500.00"), True),
    ("Traitement canalaire", Decimal("9000.00"), True),
    ("Extraction simple", Decimal("3500.00"), True),
    ("Extraction dent de sagesse", Decimal("8500.00"), True),
    ("Radiographie panoramique", Decimal("2000.00"), True),
    ("Pose de couronne céramique", Decimal("25000.00"), True),
    ("Contrôle post-opératoire", Decimal("1000.00"), True),
    ("Blanchiment fauteuil (ancien tarif)", Decimal("18000.00"), False),
)


def _build_patients_spec(today: date) -> tuple[dict, ...]:
    return (
        {
            "key": "khelifi",
            "last_name": "Khelifi",
            "first_name": "Amine",
            "phone": "0550112201",
            "birth_date": date(1988, 3, 14),
            "allergies": "Pénicilline",
            "medical_history": "Asthme léger",
            "consent_date": today - timedelta(days=180),
            "archive": False,
        },
        {
            "key": "boudiaf",
            "last_name": "Boudiaf",
            "first_name": "Meriem",
            "phone": "0550112202",
            "birth_date": date(1995, 7, 22),
            "allergies": "",
            "medical_history": "",
            "consent_date": today - timedelta(days=120),
            "archive": False,
        },
        {
            "key": "cherif",
            "last_name": "Cherif",
            "first_name": "Youssef",
            "phone": "0550112203",
            "birth_date": date(1979, 11, 5),
            "allergies": "Latex, iode",
            "medical_history": "Hypertension artérielle",
            "consent_date": today - timedelta(days=90),
            "archive": False,
        },
        {
            "key": "saadi",
            "last_name": "Saadi",
            "first_name": "Lina",
            "phone": "0550112204",
            "birth_date": date(2001, 1, 30),
            "allergies": "",
            "medical_history": "",
            "consent_date": today - timedelta(days=60),
            "archive": False,
        },
        {
            "key": "meziane",
            "last_name": "Meziane",
            "first_name": "Sofiane",
            "phone": "0550112205",
            "birth_date": date(1984, 9, 12),
            "allergies": "Aspirine",
            "medical_history": "Diabète type 2",
            "consent_date": today - timedelta(days=45),
            "archive": False,
        },
        {
            "key": "haddad",
            "last_name": "Haddad",
            "first_name": "Ines",
            "phone": "0550112206",
            "birth_date": None,
            "allergies": "",
            "medical_history": "",
            "consent_date": None,
            "archive": False,
        },
        {
            "key": "touati",
            "last_name": "Touati",
            "first_name": "Riad",
            "phone": "0550112207",
            "birth_date": date(1992, 5, 18),
            "allergies": "",
            "medical_history": "Anémie",
            "consent_date": today - timedelta(days=30),
            "archive": False,
        },
        {
            "key": "ferhani",
            "last_name": "Ferhani",
            "first_name": "Salima",
            "phone": "0550112208",
            "birth_date": date(1968, 12, 3),
            "allergies": "Codéine",
            "medical_history": "Allergie médicamenteuse suivie",
            "consent_date": today - timedelta(days=200),
            "archive": False,
        },
        {
            "key": "belaid",
            "last_name": "Belaid",
            "first_name": "Tarek",
            "phone": "0550112209",
            "birth_date": date(2014, 6, 25),
            "allergies": "",
            "medical_history": "",
            "consent_date": today - timedelta(days=15),
            "archive": False,
        },
        {
            "key": "zerrouki",
            "last_name": "Zerrouki",
            "first_name": "Farid",
            "phone": "0550112210",
            "birth_date": date(1975, 8, 19),
            "allergies": "",
            "medical_history": "Dossier clôturé (déménagement)",
            "consent_date": today - timedelta(days=300),
            "archive": True,
        },
    )


def _build_acts_spec(today: date) -> tuple[dict, ...]:
    return (
        {
            "patient": "khelifi",
            "dentist": "dr_amrani",
            "act_type": "Consultation",
            "date": today - timedelta(days=21),
            "tooth": "",
            "price": None,
            "clinical_note": "Bilan initial, sensibilité au froid en secteur 1.",
        },
        {
            "patient": "khelifi",
            "dentist": "dr_amrani",
            "act_type": "Soin carie composite",
            "date": today - timedelta(days=14),
            "tooth": "16",
            "price": None,
            "clinical_note": "Restauration composite occlusale sous isolation.",
        },
        {
            "patient": "khelifi",
            "dentist": "dr_benali",
            "act_type": "Radiographie panoramique",
            "date": today - timedelta(days=10),
            "tooth": "",
            "price": None,
            "clinical_note": "Erreur de saisie doublon.",
            "cancel": {
                "by": "dr_benali",
                "reason": "Doublon de radiographie saisi par erreur.",
            },
        },
        {
            "patient": "khelifi",
            "dentist": "dr_amrani",
            "act_type": "Détartrage",
            "date": today - timedelta(days=3),
            "tooth": "",
            "price": None,
            "clinical_note": "Détartrage complet et polissage.",
        },
        {
            "patient": "boudiaf",
            "dentist": "dr_benali",
            "act_type": "Consultation",
            "date": today - timedelta(days=12),
            "tooth": "",
            "price": None,
            "clinical_note": "Contrôle annuel, RAS.",
        },
        {
            "patient": "boudiaf",
            "dentist": "dr_benali",
            "act_type": "Détartrage",
            "date": today - timedelta(days=12),
            "tooth": "",
            "price": None,
            "clinical_note": "Hygiène bucco-dentaire satisfaisante.",
        },
        {
            "patient": "cherif",
            "dentist": "dr_amrani",
            "act_type": "Consultation",
            "date": today - timedelta(days=7),
            "tooth": "",
            "price": None,
            "clinical_note": "Préparation plan de traitement prothétique.",
        },
        {
            "patient": "saadi",
            "dentist": "dr_benali",
            "act_type": "Traitement canalaire",
            "date": today - timedelta(days=9),
            "tooth": "36",
            "price": None,
            "clinical_note": "Dévitalisation en deux séances, étanchéité vérifiée.",
        },
        {
            "patient": "saadi",
            "dentist": "dr_benali",
            "act_type": "Contrôle post-opératoire",
            "date": today - timedelta(days=2),
            "tooth": "36",
            "price": None,
            "clinical_note": "Absence de douleur à la percussion.",
        },
        {
            "patient": "meziane",
            "dentist": "dr_amrani",
            "act_type": "Extraction dent de sagesse",
            "date": today - timedelta(days=18),
            "tooth": "48",
            "price": Decimal("7500.00"),
            "clinical_note": "Extraction sous anesthésie locale, tarif remisé figé.",
        },
        {
            "patient": "meziane",
            "dentist": "dr_amrani",
            "act_type": "Pose de couronne céramique",
            "date": today - timedelta(days=1),
            "tooth": "21",
            "price": None,
            "clinical_note": "Pose définitive et réglage d'occlusion.",
        },
        {
            "patient": "touati",
            "dentist": "dr_benali",
            "act_type": "Extraction simple",
            "date": today - timedelta(days=5),
            "tooth": "26",
            "price": None,
            "clinical_note": "Extraction atraumatique.",
        },
        {
            "patient": "ferhani",
            "dentist": "dr_amrani",
            "act_type": "Radiographie panoramique",
            "date": today - timedelta(days=4),
            "tooth": "",
            "price": None,
            "clinical_note": "Cliché panoramique de bilan.",
        },
        {
            "patient": "ferhani",
            "dentist": "dr_amrani",
            "act_type": "Soin carie composite",
            "date": today,
            "tooth": "14",
            "price": None,
            "clinical_note": "Soin réalisé ce jour, contrôle prévu.",
        },
        {
            "patient": "belaid",
            "dentist": "dr_benali",
            "act_type": "Consultation",
            "date": today - timedelta(days=6),
            "tooth": "",
            "price": None,
            "clinical_note": "Premier bilan pédiatrique.",
        },
        {
            "patient": "belaid",
            "dentist": "dr_benali",
            "act_type": "Soin carie composite",
            "date": today - timedelta(days=6),
            "tooth": "74",
            "price": None,
            "clinical_note": "Soin sur dent temporaire, bonne coopération.",
        },
        {
            "patient": "zerrouki",
            "dentist": "dr_amrani",
            "act_type": "Consultation",
            "date": today - timedelta(days=45),
            "tooth": "",
            "price": None,
            "clinical_note": "Dernier bilan avant archivage du dossier.",
        },
    )


PAYMENTS_SPEC = (
    {
        "patient": "khelifi",
        "amount": Decimal("4000.00"),
        "method": Payment.Method.CASH,
        "received_by": "sec_nadia",
    },
    {
        "patient": "boudiaf",
        "amount": Decimal("4500.00"),
        "method": Payment.Method.CARD,
        "received_by": "sec_nadia",
    },
    {
        "patient": "cherif",
        "amount": Decimal("10000.00"),
        "method": Payment.Method.CARD,
        "received_by": "sec_nadia",
    },
    {
        "patient": "saadi",
        "amount": Decimal("6000.00"),
        "method": Payment.Method.CASH,
        "received_by": "sec_nadia",
    },
    {
        "patient": "saadi",
        "amount": Decimal("2500.00"),
        "method": Payment.Method.OTHER,
        "received_by": "dr_benali",
        "cancel": {
            "by": "dr_benali",
            "reason": "Erreur de mode de paiement lors de la saisie.",
        },
    },
    {
        "patient": "meziane",
        "amount": Decimal("15000.00"),
        "method": Payment.Method.CARD,
        "received_by": "sec_nadia",
    },
    {
        "patient": "meziane",
        "amount": Decimal("5000.00"),
        "method": Payment.Method.OTHER,
        "received_by": "dr_amrani",
    },
    {
        "patient": "touati",
        "amount": Decimal("3500.00"),
        "method": Payment.Method.CASH,
        "received_by": "dr_benali",
    },
    {
        "patient": "ferhani",
        "amount": Decimal("2000.00"),
        "method": Payment.Method.CASH,
        "received_by": "sec_nadia",
    },
    {
        "patient": "belaid",
        "amount": Decimal("3000.00"),
        "method": Payment.Method.CARD,
        "received_by": "sec_nadia",
    },
    {
        "patient": "zerrouki",
        "amount": Decimal("1500.00"),
        "method": Payment.Method.CASH,
        "received_by": "sec_nadia",
    },
)

APPOINTMENTS_SPEC = (
    # J-2
    (-2, 10, 0, 30, "dr_amrani", "cherif", "Bilan prothétique", Appointment.Status.DONE, "sec_nadia"),
    (-2, 14, 0, 30, "dr_benali", "belaid", "Suivi carie dent de lait", Appointment.Status.DONE, "sec_nadia"),
    # J-1
    (-1, 9, 30, 60, "dr_amrani", "meziane", "Pose couronne 21", Appointment.Status.DONE, "sec_nadia"),
    (-1, 11, 0, 30, "dr_benali", "touati", "Vérification cicatrisation", Appointment.Status.DONE, "dr_benali"),
    # Aujourd'hui
    (0, 9, 0, 30, "dr_amrani", "ferhani", "Soin carie composite 14", Appointment.Status.DONE, "sec_nadia"),
    (0, 9, 30, 30, "dr_benali", "boudiaf", "Contrôle détartrage", Appointment.Status.DONE, "sec_nadia"),
    (0, 10, 0, 45, "dr_amrani", "khelifi", "Contrôle sensibilité", Appointment.Status.ARRIVED, "sec_nadia"),
    (0, 11, 0, 30, "dr_benali", "saadi", "Contrôle post-traitement", Appointment.Status.ABSENT, "sec_nadia"),
    (0, 11, 30, 30, "dr_amrani", "meziane", "Suivi couronne céramique", Appointment.Status.SCHEDULED, "dr_amrani"),
    (0, 14, 30, 30, "dr_amrani", "zerrouki", "Annulé suite déménagement", Appointment.Status.CANCELLED, "sec_nadia"),
    (0, 15, 0, 45, "dr_benali", "haddad", "Première consultation", Appointment.Status.SCHEDULED, "sec_nadia"),
    # J+1
    (1, 9, 0, 30, "dr_amrani", "cherif", "Empreinte prothétique", Appointment.Status.SCHEDULED, "sec_nadia"),
    (1, 10, 30, 30, "dr_benali", "belaid", "Contrôle hygiène", Appointment.Status.SCHEDULED, "sec_nadia"),
    (1, 14, 0, 30, "dr_benali", "zerrouki", "Ancien RDV de suivi", Appointment.Status.SCHEDULED, "sec_nadia"),
    # J+2
    (2, 10, 0, 45, "dr_amrani", "khelifi", "Suite plan de soins", Appointment.Status.SCHEDULED, "sec_nadia"),
    (2, 15, 0, 30, "dr_benali", "saadi", "Reprogrammation contrôle", Appointment.Status.SCHEDULED, "sec_nadia"),
    # J+3
    (3, 11, 0, 30, "dr_amrani", "ferhani", "Contrôle composite", Appointment.Status.SCHEDULED, "dr_amrani"),
    (3, 9, 30, 30, "dr_benali", "touati", "Consultation de suivi", Appointment.Status.SCHEDULED, "sec_nadia"),
    # J+5
    (5, 14, 30, 30, "dr_amrani", "haddad", "Détartrage", Appointment.Status.SCHEDULED, "sec_nadia"),
)


class Command(BaseCommand):
    help = "Charge des données de démonstration fictives (uniquement si DEBUG=True)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError(
                "La commande seed_demo est refusée lorsque DEBUG=False."
            )

        existing_users = {
            user.username: user
            for user in User.objects.filter(
                username__in=[spec["username"] for spec in ACCOUNTS_SPEC]
            )
        }
        passwords = self._prompt_missing_passwords(existing_users)

        today = timezone.localdate()
        stats = {
            "users": [0, 0],
            "act_types": [0, 0],
            "patients": [0, 0],
            "acts": [0, 0],
            "payments": [0, 0],
            "appointments": [0, 0],
            "appointments_skipped_overlap": 0,
        }

        with transaction.atomic():
            users = self._seed_users(existing_users, passwords, stats)
            act_types = self._seed_act_types(stats)
            patients_spec = _build_patients_spec(today)
            patients = self._seed_patients(patients_spec, stats)
            self._seed_acts(today, patients, users, act_types, stats)
            self._seed_payments(patients, users, stats)
            self._archive_flagged_patients(patients_spec, patients, users["admin_demo"])
            self._seed_appointments(today, patients, users, stats)

        self._write_summary(stats)

    def _prompt_missing_passwords(self, existing_users: dict[str, User]) -> dict[str, str]:
        passwords: dict[str, str] = {}
        for spec in ACCOUNTS_SPEC:
            username = spec["username"]
            if username in existing_users:
                continue

            label = spec["prompt_label"]
            try:
                password = getpass.getpass(f"Mot de passe pour {label} : ")
                confirm = getpass.getpass(f"Confirmer le mot de passe pour {label} : ")
            except (EOFError, KeyboardInterrupt) as exc:
                raise CommandError("Saisie des mots de passe interrompue.") from exc

            if not password:
                raise CommandError(
                    f"Le mot de passe pour {username} ne peut pas être vide."
                )
            if password != confirm:
                raise CommandError(
                    f"Les mots de passe ne correspondent pas pour {username}."
                )

            candidate = User(
                username=username,
                first_name=spec["first_name"],
                last_name=spec["last_name"],
                email=spec["email"],
                role=spec["role"],
            )
            try:
                validate_password(password, user=candidate)
            except ValidationError as exc:
                raise CommandError(
                    f"Mot de passe invalide pour {username} : {' '.join(exc.messages)}"
                ) from exc

            passwords[username] = password
        return passwords

    def _seed_users(
        self,
        existing_users: dict[str, User],
        passwords: dict[str, str],
        stats: dict,
    ) -> dict[str, User]:
        users: dict[str, User] = {}
        for spec in ACCOUNTS_SPEC:
            username = spec["username"]
            if username in existing_users:
                users[username] = existing_users[username]
                stats["users"][1] += 1
                continue

            if spec["is_superuser"]:
                user = User.objects.create_superuser(
                    username=username,
                    email=spec["email"],
                    password=passwords[username],
                    first_name=spec["first_name"],
                    last_name=spec["last_name"],
                    role=spec["role"],
                )
            else:
                user = User.objects.create_user(
                    username=username,
                    email=spec["email"],
                    password=passwords[username],
                    first_name=spec["first_name"],
                    last_name=spec["last_name"],
                    role=spec["role"],
                    is_staff=spec["is_staff"],
                )
            users[username] = user
            stats["users"][0] += 1
        return users

    def _seed_act_types(self, stats: dict) -> dict[str, ActType]:
        act_types: dict[str, ActType] = {}
        for label, default_price, is_active in ACT_TYPES_SPEC:
            act_type, created = ActType.objects.get_or_create(
                label=label,
                defaults={
                    "default_price": default_price,
                    "is_active": is_active,
                },
            )
            act_types[label] = act_type
            stats["act_types"][0 if created else 1] += 1
        return act_types

    def _seed_patients(
        self,
        patients_spec: tuple[dict, ...],
        stats: dict,
    ) -> dict[str, Patient]:
        patients: dict[str, Patient] = {}
        for spec in patients_spec:
            patient, created = Patient.objects.get_or_create(
                last_name=spec["last_name"],
                first_name=spec["first_name"],
                phone=spec["phone"],
                defaults={
                    "birth_date": spec["birth_date"],
                    "allergies": spec["allergies"],
                    "medical_history": spec["medical_history"],
                    "consent_date": spec["consent_date"],
                },
            )
            patients[spec["key"]] = patient
            stats["patients"][0 if created else 1] += 1
        return patients

    def _seed_acts(
        self,
        today: date,
        patients: dict[str, Patient],
        users: dict[str, User],
        act_types: dict[str, ActType],
        stats: dict,
    ) -> None:
        for spec in _build_acts_spec(today):
            patient = patients[spec["patient"]]
            dentist = users[spec["dentist"]]
            act_type = act_types[spec["act_type"]]
            expected_price = (
                act_type.default_price if spec["price"] is None else spec["price"]
            )

            existing = PerformedAct.objects.filter(
                patient=patient,
                dentist=dentist,
                act_type=act_type,
                tooth=spec["tooth"],
                price=expected_price,
                clinical_note=spec["clinical_note"],
            ).first()

            if existing is not None:
                stats["acts"][1] += 1
                act = existing
            else:
                if patient.is_archived:
                    stats["acts"][1] += 1
                    continue
                act = create_performed_act(
                    patient=patient,
                    dentist=dentist,
                    act_type=act_type,
                    date=spec["date"],
                    tooth=spec["tooth"],
                    price=spec["price"],
                    clinical_note=spec["clinical_note"],
                )
                stats["acts"][0] += 1

            cancel_spec = spec.get("cancel")
            if cancel_spec and not act.is_cancelled and not patient.is_archived:
                cancel_performed_act(
                    act_id=act.pk,
                    user=users[cancel_spec["by"]],
                    reason=cancel_spec["reason"],
                )

    def _seed_payments(
        self,
        patients: dict[str, Patient],
        users: dict[str, User],
        stats: dict,
    ) -> None:
        for spec in PAYMENTS_SPEC:
            patient = patients[spec["patient"]]
            received_by = users[spec["received_by"]]

            existing = Payment.objects.filter(
                patient=patient,
                amount=spec["amount"],
                method=spec["method"],
                received_by=received_by,
            ).first()

            if existing is not None:
                stats["payments"][1] += 1
                payment = existing
            else:
                if patient.is_archived:
                    stats["payments"][1] += 1
                    continue
                payment = create_payment(
                    patient=patient,
                    received_by=received_by,
                    amount=spec["amount"],
                    method=spec["method"],
                )
                stats["payments"][0] += 1

            cancel_spec = spec.get("cancel")
            if cancel_spec and not payment.is_cancelled and not patient.is_archived:
                cancel_payment(
                    payment_id=payment.pk,
                    user=users[cancel_spec["by"]],
                    reason=cancel_spec["reason"],
                )

    def _archive_flagged_patients(
        self,
        patients_spec: tuple[dict, ...],
        patients: dict[str, Patient],
        user: User,
    ) -> None:
        for spec in patients_spec:
            if spec["archive"]:
                patient = patients[spec["key"]]
                if not patient.is_archived:
                    archive_patient(patient, user)

    def _seed_appointments(
        self,
        today: date,
        patients: dict[str, Patient],
        users: dict[str, User],
        stats: dict,
    ) -> None:
        tz = timezone.get_current_timezone()
        for (
            day_offset,
            hour,
            minute,
            duration_minutes,
            dentist_key,
            patient_key,
            reason,
            status,
            created_by_key,
        ) in APPOINTMENTS_SPEC:
            target_date = today + timedelta(days=day_offset)
            start = timezone.make_aware(
                datetime.combine(target_date, time(hour=hour, minute=minute)),
                tz,
            )
            end = start + timedelta(minutes=duration_minutes)
            dentist = users[dentist_key]
            patient = patients[patient_key]

            if Appointment.objects.filter(
                dentist=dentist,
                start=start,
                patient=patient,
            ).exists():
                stats["appointments"][1] += 1
                continue

            if status != Appointment.Status.CANCELLED:
                has_overlap = Appointment.objects.filter(
                    dentist=dentist,
                    start__lt=end,
                    end__gt=start,
                ).exclude(status=Appointment.Status.CANCELLED).exists()
                if has_overlap:
                    stats["appointments_skipped_overlap"] += 1
                    continue

            appointment = Appointment(
                patient=patient,
                dentist=dentist,
                start=start,
                end=end,
                reason=reason,
                status=status,
                created_by=users[created_by_key],
            )
            appointment.full_clean()
            appointment.save()
            stats["appointments"][0] += 1

    def _write_summary(self, stats: dict) -> None:
        labels = (
            ("users", "Comptes"),
            ("act_types", "Types d'actes"),
            ("patients", "Patients"),
            ("acts", "Actes réalisés"),
            ("payments", "Paiements"),
            ("appointments", "Rendez-vous"),
        )
        self.stdout.write(self.style.SUCCESS("Données de démonstration prêtes :"))
        for key, label in labels:
            created, existing = stats[key]
            self.stdout.write(f"- {label} : {created} créé(s), {existing} déjà présent(s)")
        skipped = stats["appointments_skipped_overlap"]
        if skipped:
            self.stdout.write(
                self.style.WARNING(
                    f"- Rendez-vous ignorés (créneau déjà occupé) : {skipped}"
                )
            )
